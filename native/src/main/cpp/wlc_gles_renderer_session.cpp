#include "wlc_gles_renderer_session.h"

#include "wlc_gles_texture_format_adapter.h"
#include "wlc_gles_effects_adapter.h"
#include "wlc_gles_error_adapter.h"
#include "wlc_compositor_command_executor.h"
#include "wlc_gles_version.h"

#include <algorithm>
#include <atomic>
#include <cstdio>
#include <GLES2/gl2.h>
#include <limits>
#include <new>

namespace {
constexpr GLenum kGlShadingLanguageVersion = 0x8B8C;
std::atomic<uint64_t> gNextShaderContextGeneration{1};
}

WlcGlesRendererSession::WlcGlesRendererSession() noexcept
    : shaderManager_(WlcGlesShaderManagerContext{
        this, setErrorCallback, checkErrorCallback, isContextLostCallback
    }) {}

bool WlcGlesRendererSession::initialize(
        const WlcRendererBackendContext& context) {
    if (initialized_ || context.setError == nullptr || context.logMessage == nullptr
            || context.markContextLost == nullptr) {
        return false;
    }
    context_ = context;
    const GLubyte* version = glGetString(GL_VERSION);
    const GLubyte* shadingLanguage = glGetString(kGlShadingLanguageVersion);
    std::snprintf(glVersion_, sizeof(glVersion_), "%s",
            version == nullptr ? "unavailable" : reinterpret_cast<const char*>(version));
    std::snprintf(glslVersion_, sizeof(glslVersion_), "%s",
            shadingLanguage == nullptr ? "unavailable"
                    : reinterpret_cast<const char*>(shadingLanguage));
    supportsEs3_ = wlc_gles_version_supports_es3(
            reinterpret_cast<const char*>(version));
    contextLost_ = false;
    const uint64_t generation = gNextShaderContextGeneration.fetch_add(1);
    if (generation == 0) {
        context_ = {};
        supportsEs3_ = false;
        setErrorCallback(this, "Shader context generation space exhausted");
        return false;
    }
    if (!shaderManager_.initialize(
            supportsEs3_ ? WlcGlesShaderProfile::GLES3 : WlcGlesShaderProfile::GLES2,
            generation)) {
        context_ = {};
        supportsEs3_ = false;
        return false;
    }
    initialized_ = true;
    return true;
}

void WlcGlesRendererSession::shutdown() noexcept {
    if (contextLost_) {
        shaderManager_.shutdown(false);
        blur_ = {};
        texturePipeline_ = {};
        externalTexturePipeline_ = {};
    } else {
        releaseBlurResources();
        wlc_gles_texture_pipeline_destroy(&texturePipeline_);
        wlc_gles_external_texture_pipeline_destroy(&externalTexturePipeline_);
        shaderManager_.shutdown(true);
    }
    // CPU shader descriptors remain available across context loss, but a
    // destroyed renderer session releases its complete descriptor registry.
    customShaderRegistry_.clear();
    context_ = {};
    supportsEs3_ = false;
    contextLost_ = false;
    initialized_ = false;
}

bool WlcGlesRendererSession::getContextDiagnostics(
        char* output, uint32_t capacity) const noexcept {
    if (output == nullptr || capacity == 0) return false;
    std::snprintf(output, capacity,
            "GL_VERSION=%s; GL_SHADING_LANGUAGE_VERSION=%s; shader_profile=%s",
            glVersion_, glslVersion_, supportsEs3_ ? "GLES3" : "GLES2");
    return true;
}

bool WlcGlesRendererSession::supportsPixelFormat(WlcPixelFormat format) const noexcept {
    switch (format) {
        case WLC_PIXEL_FORMAT_RGBA8:
        case WLC_PIXEL_FORMAT_RGB8:
            return initialized_;
        case WLC_PIXEL_FORMAT_R8:
        case WLC_PIXEL_FORMAT_RG8:
            return initialized_ && supportsEs3_;
        default:
            return false;
    }
}

void* WlcGlesRendererSession::queryCapability(uint32_t capability) noexcept {
    return capability == WLC_RENDERER_CAPABILITY_CUSTOM_SHADER
            ? static_cast<WlcCustomShaderBackend*>(this) : nullptr;
}

bool WlcGlesRendererSession::registerCustomShader(
        const WlcCustomShaderDescriptor& descriptor, WlcCustomShaderId* output) {
    if (!initialized_ || output == nullptr) {
        if (output != nullptr) *output = 0;
        return false;
    }
    return customShaderRegistry_.registerDescriptor(descriptor, output);
}

bool WlcGlesRendererSession::unregisterCustomShader(WlcCustomShaderId id) {
    const WlcCustomShaderDescriptor* descriptor = customShaderRegistry_.find(id);
    if (!initialized_ || descriptor == nullptr) return false;
    if (!shaderManager_.releaseDescriptor(descriptor->id.c_str(), descriptor->revision)) {
        return false;
    }
    return customShaderRegistry_.unregisterDescriptor(id);
}

const WlcCustomShaderDescriptor* WlcGlesRendererSession::findCustomShader(
        WlcCustomShaderId id) const noexcept {
    return initialized_ ? customShaderRegistry_.find(id) : nullptr;
}

void WlcGlesRendererSession::setErrorCallback(void* userData, const char* message) {
    auto* self = static_cast<WlcGlesRendererSession*>(userData);
    if (self != nullptr && self->context_.setError != nullptr) {
        self->context_.setError(self->context_.userData, message);
    }
}

void WlcGlesRendererSession::logMessageCallback(void* userData, const char* message) {
    auto* self = static_cast<WlcGlesRendererSession*>(userData);
    if (self != nullptr && self->context_.logMessage != nullptr) {
        self->context_.logMessage(self->context_.userData, message);
    }
}

bool WlcGlesRendererSession::checkErrorCallback(void* userData, const char* operation) {
    auto* self = static_cast<WlcGlesRendererSession*>(userData);
    if (self == nullptr || self->context_.setError == nullptr
            || self->context_.logMessage == nullptr) return false;
    const WlcGlesErrorContext context{
        self, setErrorCallback, logMessageCallback, markContextLostCallback
    };
    return wlc_gles_error_check(context, operation);
}

void WlcGlesRendererSession::markContextLostCallback(void* userData) {
    auto* self = static_cast<WlcGlesRendererSession*>(userData);
    if (self != nullptr) {
        self->contextLost_ = true;
        // Drop all session-local shader handles immediately, without touching GLES.
        self->shaderManager_.invalidateContext(0);
        if (self->context_.markContextLost != nullptr) {
            self->context_.markContextLost(self->context_.userData);
        }
    }
}

bool WlcGlesRendererSession::isContextLostCallback(void* userData) {
    auto* self = static_cast<WlcGlesRendererSession*>(userData);
    return self == nullptr || self->contextLost_;
}

bool WlcGlesRendererSession::clearErrorsCallback(void* userData) {
    auto* self = static_cast<WlcGlesRendererSession*>(userData);
    if (self == nullptr) return false;
    const WlcGlesErrorContext context{
        self, setErrorCallback, logMessageCallback, markContextLostCallback
    };
    return wlc_gles_error_clear(context);
}

WlcGlesTextureResourceContext WlcGlesRendererSession::textureResourceContext() noexcept {
    return {this, setErrorCallback, checkErrorCallback};
}

WlcGlesTexturePipelineContext WlcGlesRendererSession::texturePipelineContext() noexcept {
    return {this, setErrorCallback, logMessageCallback, checkErrorCallback, &shaderManager_};
}

WlcGlesExternalTextureContext WlcGlesRendererSession::externalTextureContext() noexcept {
    return {this, setErrorCallback, checkErrorCallback, supportsEs3_};
}

WlcGlesTextureDrawContext WlcGlesRendererSession::textureDrawContext() noexcept {
    return {this, setErrorCallback, checkErrorCallback};
}

WlcGlesRenderTargetContext WlcGlesRendererSession::renderTargetContext() noexcept {
    return {this, setErrorCallback, checkErrorCallback};
}

WlcGlesFrameContext WlcGlesRendererSession::frameContext() noexcept {
    return {this, setErrorCallback, checkErrorCallback, clearErrorsCallback};
}

WlcGlesBlurContext WlcGlesRendererSession::blurContext() noexcept {
    return {this, setErrorCallback, checkErrorCallback, &shaderManager_, logMessageCallback};
}

bool WlcGlesRendererSession::createTextures(
        uint32_t count, WlcBackendTextureHandle* output,
        const WlcTextureSampling& sampling) {
    if (output == nullptr || count == 0) {
        setErrorCallback(this, "Invalid GLES texture batch output");
        return false;
    }
    std::fill(output, output + count, 0);
    if (!initialized_) {
        setErrorCallback(this, "GLES renderer is not initialized");
        return false;
    }
#if SIZE_MAX <= UINT32_MAX
    if (count > static_cast<uint32_t>(SIZE_MAX / sizeof(GLuint))) {
        setErrorCallback(this, "GLES texture batch is too large for this ABI");
        return false;
    }
#endif
    GLuint* nativeHandles = new (std::nothrow) GLuint[count]();
    if (nativeHandles == nullptr) {
        setErrorCallback(this, "Unable to allocate GLES texture batch handles");
        return false;
    }
    const bool created = wlc_gles_texture_resource_create_batch(
            textureResourceContext(), count, nativeHandles, sampling,
            "Independent texture batch initialization failed");
    if (created) {
        for (uint32_t i = 0; i < count; ++i) {
            output[i] = static_cast<WlcBackendTextureHandle>(nativeHandles[i]);
        }
    }
    delete[] nativeHandles;
    return created;
}

bool WlcGlesRendererSession::destroyTextures(
        const WlcBackendTextureHandle* handles, uint32_t count) {
    if (!initialized_ || (handles == nullptr && count != 0)) return false;
    for (uint32_t i = 0; i < count; ++i) {
        if (handles[i] > static_cast<WlcBackendTextureHandle>(
                std::numeric_limits<GLuint>::max())) {
            setErrorCallback(this, "Opaque texture handle is invalid for GLES");
            return false;
        }
    }
    for (uint32_t i = 0; i < count; ++i) {
        if (handles[i] != 0) {
            wlc_gles_texture_resource_delete(static_cast<GLuint>(handles[i]));
        }
    }
    return count == 0 || checkErrorCallback(this, "Independent texture deletion failed");
}

bool WlcGlesRendererSession::uploadTexture(
        WlcBackendTextureHandle texture, const uint8_t* pixels,
        uint32_t width, uint32_t height, WlcPixelFormat format,
        bool reuseStorage, double* uploadMs) {
    if (uploadMs != nullptr) *uploadMs = 0.0;
    if (!initialized_ || texture == 0
            || texture > static_cast<WlcBackendTextureHandle>(
                    std::numeric_limits<GLuint>::max())
            || !pixels || width == 0 || height == 0
            || !supportsPixelFormat(format)
            || width > static_cast<uint32_t>(std::numeric_limits<GLsizei>::max())
            || height > static_cast<uint32_t>(std::numeric_limits<GLsizei>::max())) {
        setErrorCallback(this, "Invalid GLES renderer texture upload arguments or format");
        return false;
    }
    WlcGlesTextureFormat resolved{};
    if (!wlc_gles_texture_format_resolve(static_cast<int32_t>(format), &resolved)) {
        setErrorCallback(this, "GLES backend does not recognize the requested pixel format");
        return false;
    }
    return wlc_gles_texture_resource_upload(textureResourceContext(),
            static_cast<GLuint>(texture), static_cast<GLsizei>(width),
            static_cast<GLsizei>(height), resolved.internalFormat,
            resolved.externalFormat, resolved.type, pixels, reuseStorage,
            reuseStorage ? "Independent texture update failed"
                         : "Independent texture allocation failed",
            "Independent texture allocation failed", uploadMs);
}

bool WlcGlesRendererSession::setTextureSampling(
        WlcBackendTextureHandle texture, const WlcTextureSampling& sampling) {
    if (!initialized_ || texture == 0
            || texture > static_cast<WlcBackendTextureHandle>(
                    std::numeric_limits<GLuint>::max())) return false;
    return wlc_gles_texture_resource_apply_sampling(textureResourceContext(),
            static_cast<GLuint>(texture), sampling,
            "Invalid texture sampling descriptor",
            "Independent texture sampling setup failed");
}

bool WlcGlesRendererSession::drawTexture(
        WlcBackendTextureHandle texture, const WlcTextureSampling& sampling,
        int32_t viewportWidth, int32_t viewportHeight) {
    if (!initialized_ || texture == 0
            || texture > static_cast<WlcBackendTextureHandle>(
                    std::numeric_limits<GLuint>::max())) return false;
    if (!ensureTexturePipeline(texturePipelineContext())) return false;
    if (!setTextureSampling(texture, sampling)) return false;
    return drawFullscreen(textureDrawContext(), static_cast<GLuint>(texture),
            viewportWidth, viewportHeight, "Independent texture draw failed");
}

bool WlcGlesRendererSession::drawRenderTargetTexture(
        WlcBackendTextureHandle texture, const WlcTextureSampling& sampling,
        int32_t viewportWidth, int32_t viewportHeight) {
    if (!initialized_ || texture == 0
            || texture > static_cast<WlcBackendTextureHandle>(
                    std::numeric_limits<GLuint>::max())) return false;
    if (!ensureTexturePipeline(texturePipelineContext())) return false;
    if (!setTextureSampling(texture, sampling)) return false;
    return wlc_gles_texture_draw_fullscreen(textureDrawContext(), texturePipeline_,
            static_cast<GLuint>(texture), viewportWidth, viewportHeight,
            "Render-target texture draw failed", true);
}


bool WlcGlesRendererSession::createExternalTexture(WlcBackendTextureHandle* output) {
    if (output == nullptr) return false;
    *output = 0;
    if (!initialized_ || !wlc_gles_external_texture_ensure(
            externalTextureContext(), &externalTexturePipeline_)) return false;
    const GLuint texture = wlc_gles_external_texture_create(externalTextureContext());
    if (texture == 0) return false;
    *output = static_cast<WlcBackendTextureHandle>(texture);
    return true;
}

bool WlcGlesRendererSession::destroyExternalTexture(WlcBackendTextureHandle texture) {
    if (!initialized_ || texture == 0
            || texture > static_cast<WlcBackendTextureHandle>(
                    std::numeric_limits<GLuint>::max())) return false;
    wlc_gles_external_texture_delete(static_cast<GLuint>(texture));
    return checkErrorCallback(this, "External OES texture deletion failed");
}

bool WlcGlesRendererSession::copyExternalTextureToRenderTarget(
        WlcBackendTextureHandle externalTexture,
        WlcBackendFramebufferHandle framebuffer,
        uint32_t width, uint32_t height,
        int32_t parentWidth, int32_t parentHeight,
        const float transform[16]) {
    if (!initialized_ || externalTexture == 0 || framebuffer == 0
            || externalTexture > static_cast<WlcBackendTextureHandle>(
                    std::numeric_limits<GLuint>::max())
            || framebuffer > static_cast<WlcBackendFramebufferHandle>(
                    std::numeric_limits<GLuint>::max())) return false;
    if (!wlc_gles_external_texture_ensure(
            externalTextureContext(), &externalTexturePipeline_)) return false;
    return wlc_gles_external_texture_copy(
            externalTextureContext(), externalTexturePipeline_,
            static_cast<GLuint>(externalTexture),
            static_cast<GLuint>(framebuffer), width, height,
            parentWidth, parentHeight, transform);
}

bool WlcGlesRendererSession::uploadPreviewRgba(
        const uint8_t* pixels, uint32_t width, uint32_t height, bool reuseStorage) {
    if (!initialized_ || pixels == nullptr || width == 0 || height == 0
            || width > static_cast<uint32_t>(std::numeric_limits<GLsizei>::max())
            || height > static_cast<uint32_t>(std::numeric_limits<GLsizei>::max())
            || !ensureTexturePipeline(texturePipelineContext())) return false;
    const GLuint texture = texturePipeline_.defaultTexture;
    if (texture == 0) return false;
    return wlc_gles_texture_resource_upload(textureResourceContext(), texture,
            static_cast<GLsizei>(width), static_cast<GLsizei>(height),
            GL_RGBA, GL_RGBA, GL_UNSIGNED_BYTE, pixels, reuseStorage,
            "RGBA texture update failed", "RGBA texture allocation failed", nullptr);
}

bool WlcGlesRendererSession::drawPreview(
        int32_t viewportWidth, int32_t viewportHeight) {
    if (!initialized_ || viewportWidth <= 0 || viewportHeight <= 0
            || !ensureTexturePipeline(texturePipelineContext())) return false;
    const GLuint texture = texturePipeline_.defaultTexture;
    return texture != 0 && drawFullscreen(textureDrawContext(), texture,
            viewportWidth, viewportHeight, "Textured quad draw failed");
}

bool WlcGlesRendererSession::createRenderTarget(
        uint32_t width, uint32_t height, WlcRendererTarget* output) {
    if (output == nullptr) return false;
    *output = {};
    if (!initialized_) return false;
    WlcGlesRenderTargetObjects objects{};
    if (!wlc_gles_render_target_create(renderTargetContext(), width, height, &objects)) {
        return false;
    }
    output->texture = objects.textureId;
    output->framebuffer = objects.framebufferId;
    return true;
}

bool WlcGlesRendererSession::destroyRenderTarget(const WlcRendererTarget& target) {
    if (!initialized_
            || target.texture > static_cast<WlcBackendTextureHandle>(
                    std::numeric_limits<GLuint>::max())
            || target.framebuffer > static_cast<WlcBackendFramebufferHandle>(
                    std::numeric_limits<GLuint>::max())) return false;
    wlc_gles_render_target_destroy({static_cast<GLuint>(target.texture),
            static_cast<GLuint>(target.framebuffer)});
    return checkErrorCallback(this, "Render-target destruction failed");
}

bool WlcGlesRendererSession::beginRenderTarget(
        WlcBackendFramebufferHandle framebuffer, uint32_t width, uint32_t height,
        float red, float green, float blue, float alpha) {
    if (!initialized_ || framebuffer == 0
            || framebuffer > static_cast<WlcBackendFramebufferHandle>(
                    std::numeric_limits<GLuint>::max())) return false;
    return wlc_gles_render_target_begin(renderTargetContext(),
            static_cast<GLuint>(framebuffer), width, height,
            red, green, blue, alpha);
}

bool WlcGlesRendererSession::restoreRenderTarget(
        WlcBackendFramebufferHandle framebuffer, int32_t width, int32_t height) {
    if (!initialized_ || framebuffer > static_cast<WlcBackendFramebufferHandle>(
            std::numeric_limits<GLuint>::max())) return false;
    return wlc_gles_render_target_restore(renderTargetContext(),
            static_cast<GLuint>(framebuffer), width, height);
}

bool WlcGlesRendererSession::clearSurface(
        int32_t width, int32_t height, float red, float green, float blue, float alpha) {
    return initialized_ && wlc_gles_frame_clear_surface(
            frameContext(), width, height, red, green, blue, alpha);
}

bool WlcGlesRendererSession::beginFrame(
        int32_t width, int32_t height, float red, float green, float blue, float alpha) {
    return initialized_ && wlc_gles_frame_begin(
            frameContext(), width, height, red, green, blue, alpha);
}

void WlcGlesRendererSession::preparePresent() noexcept {
    if (initialized_) wlc_gles_frame_prepare_present();
}

void WlcGlesRendererSession::finishPresent() noexcept {
    if (initialized_) wlc_gles_frame_finish_present();
}

bool WlcGlesRendererSession::prepareBlurScratch(uint32_t width, uint32_t height) {
    if (!initialized_) return false;
    if (blur_.width == width && blur_.height == height && blur_.texture != 0) return true;
    wlc_gles_blur_scratch_destroy(&blur_);
    return wlc_gles_blur_scratch_create(blurContext(), &blur_, width, height);
}

bool WlcGlesRendererSession::blurTexture(
        WlcBackendTextureHandle source, uint32_t width, uint32_t height,
        int32_t radius, int32_t viewportWidth, int32_t viewportHeight,
        WlcRendererBlurTimings* timings) {
    if (!initialized_ || source == 0
            || source > static_cast<WlcBackendTextureHandle>(
                    std::numeric_limits<GLuint>::max())
            || texturePipeline_.vertexBuffer == 0) return false;
    WlcGlesBlurTimings nativeTimings{};
    const bool ok = wlc_gles_blur_execute(blurContext(), &blur_,
            static_cast<GLuint>(source), texturePipeline_.vertexBuffer,
            width, height, radius, viewportWidth, viewportHeight, &nativeTimings);
    if (timings != nullptr) {
        timings->programMs = nativeTimings.programMs;
        timings->passesMs = nativeTimings.passesMs;
        timings->iterations = nativeTimings.iterations;
    }
    return ok;
}

WlcEffectsExecutionResult WlcGlesRendererSession::executeEffects(
        uint64_t sourceTexture, uint32_t width, uint32_t height,
        bool sourceIsRenderTarget, const WlcEffectsPass* passes, uint32_t passCount,
        void* targetUserData,
        bool (*acquireTarget)(void*, uint32_t, uint32_t, WlcEffectsTarget*),
        void (*releaseTarget)(void*, const WlcEffectsTarget&),
        const WlcRendererTarget& output,
        WlcBackendFramebufferHandle parentFramebuffer,
        int32_t parentViewportWidth, int32_t parentViewportHeight) {
    WlcEffectsExecutionResult invalid{};
    invalid.status = WlcEffectsResult::InvalidArguments;
    if (!initialized_ || contextLost_ || sourceTexture == 0
            || output.texture == 0 || output.framebuffer == 0) {
        setErrorCallback(this, "Effects execution requires a healthy renderer session and output target");
        return invalid;
    }
    if (!ensureTexturePipeline(texturePipelineContext())) return invalid;

    WlcEffectsExecution execution{};
    execution.sourceTexture = sourceTexture;
    execution.sourceIsRenderTarget = sourceIsRenderTarget;
    execution.width = width;
    execution.height = height;
    execution.passes = passes;
    execution.passCount = passCount;
    execution.output = {output.texture, output.framebuffer, width, height};
    execution.parentFramebuffer = parentFramebuffer;
    execution.parentViewportWidth = parentViewportWidth;
    execution.parentViewportHeight = parentViewportHeight;

    const WlcGlesEffectsContext effectsContext{
        this, setErrorCallback, checkErrorCallback, &shaderManager_, &texturePipeline_,
        &blur_, targetUserData, acquireTarget, releaseTarget, &customShaderRegistry_
    };
    return wlc_gles_effects_execute(effectsContext, execution);
}

bool WlcGlesRendererSession::compositorPrepareCallback(
        void* userData, WlcGlesCompositorContext* context) {
    auto* self = static_cast<WlcGlesRendererSession*>(userData);
    if (self == nullptr || context == nullptr || !self->initialized_
            || !self->ensureTexturePipeline(self->texturePipelineContext())) return false;
    self->populateCompositorContext(context);
    return true;
}

bool WlcGlesRendererSession::drawCompositorPacket(
        const WlcCompositorDrawPacket& packet,
        const WlcCompositorDrawResources& resources) {
    if (!initialized_) return false;
    WlcGlesCompositorContext context{};
    context.userData = this;
    context.prepare = compositorPrepareCallback;
    context.setError = setErrorCallback;
    context.checkError = checkErrorCallback;
    WlcGlesCompositorAdapter adapter(context);
    return wlc_compositor_execute_draw_packet(packet, resources, adapter);
}

bool WlcGlesRendererSession::ensureTexturePipeline(
        const WlcGlesTexturePipelineContext& context) {
    return wlc_gles_texture_pipeline_ensure(context, &texturePipeline_);
}

bool WlcGlesRendererSession::prepareBlur() {
    return initialized_ && ensureTexturePipeline(texturePipelineContext());
}

void WlcGlesRendererSession::releaseBlurResources() noexcept {
    wlc_gles_blur_destroy(blurContext(), &blur_);
}

bool WlcGlesRendererSession::drawFullscreen(
        const WlcGlesTextureDrawContext& context, GLuint texture,
        int32_t viewportWidth, int32_t viewportHeight, const char* drawError) {
    return wlc_gles_texture_draw_fullscreen(context, texturePipeline_, texture,
            viewportWidth, viewportHeight, drawError);
}

void WlcGlesRendererSession::populateCompositorContext(
        WlcGlesCompositorContext* context) const noexcept {
    if (context == nullptr) return;
    context->shaderProgram = texturePipeline_.shaderProgram;
    context->shaderManager = texturePipeline_.shaderManager;
    context->shaderHandle = texturePipeline_.shaderHandle;
    context->vertexBuffer = texturePipeline_.vertexBuffer;
    context->positionAttribute = texturePipeline_.positionAttribute;
    context->texCoordAttribute = texturePipeline_.texCoordAttribute;
    context->samplerUniform = texturePipeline_.samplerUniform;
    context->alphaUniform = texturePipeline_.alphaUniform;
    context->tintUniform = texturePipeline_.tintUniform;
    context->maskSamplerUniform = texturePipeline_.maskSamplerUniform;
    context->maskEnabledUniform = texturePipeline_.maskEnabledUniform;
    context->maskModeUniform = texturePipeline_.maskModeUniform;
    context->mask2SamplerUniform = texturePipeline_.mask2SamplerUniform;
    context->mask2EnabledUniform = texturePipeline_.mask2EnabledUniform;
    context->mask2ModeUniform = texturePipeline_.mask2ModeUniform;
    context->maskCombineUniform = texturePipeline_.maskCombineUniform;
    context->channelModeUniform = texturePipeline_.channelModeUniform;
    context->blendModeUniform = texturePipeline_.blendModeUniform;
}
