#include "wlc_gles_renderer_session.h"

#include "wlc_gles_texture_format_adapter.h"
#include "wlc_compositor_command_executor.h"

#include <algorithm>
#include <limits>
#include <new>

bool WlcGlesRendererSession::initialize(
        const WlcRendererBackendContext& context, bool platformSupportsEs3) {
    if (initialized_ || context.setError == nullptr || context.checkError == nullptr
            || context.logMessage == nullptr || context.clearErrors == nullptr) {
        return false;
    }
    context_ = context;
    supportsEs3_ = platformSupportsEs3;
    initialized_ = true;
    return true;
}

void WlcGlesRendererSession::shutdown() noexcept {
    destroyBlur();
    destroyTexturePipeline();
    context_ = {};
    supportsEs3_ = false;
    initialized_ = false;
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
    return self != nullptr && self->context_.checkError != nullptr
            && self->context_.checkError(self->context_.userData, operation);
}

void WlcGlesRendererSession::clearErrorsCallback(void* userData) {
    auto* self = static_cast<WlcGlesRendererSession*>(userData);
    if (self != nullptr && self->context_.clearErrors != nullptr) {
        self->context_.clearErrors(self->context_.userData);
    }
}

WlcGlesTextureResourceContext WlcGlesRendererSession::textureResourceContext() noexcept {
    return {this, setErrorCallback, checkErrorCallback};
}

WlcGlesTexturePipelineContext WlcGlesRendererSession::texturePipelineContext() noexcept {
    return {this, setErrorCallback, logMessageCallback, checkErrorCallback};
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
    return {this, setErrorCallback, checkErrorCallback, logMessageCallback};
}

bool WlcGlesRendererSession::createTextures(
        uint32_t count, WlcBackendTextureHandle* output,
        const WlcTextureSampling& sampling) {
    if (output == nullptr || count == 0) {
        setErrorCallback(this, "Invalid GLES texture batch output");
        return false;
    }
    std::fill(output, output + count, 0);
    if (!initialized_ || count > std::numeric_limits<size_t>::max() / sizeof(GLuint)) {
        setErrorCallback(this, "GLES renderer is not initialized or texture batch is too large");
        return false;
    }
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

void WlcGlesRendererSession::destroyBlur() noexcept {
    wlc_gles_blur_destroy(&blur_);
}

void WlcGlesRendererSession::destroyTexturePipeline() noexcept {
    wlc_gles_texture_pipeline_destroy(&texturePipeline_);
}

GLuint WlcGlesRendererSession::defaultTexture() const noexcept {
    return texturePipeline_.defaultTexture;
}

bool WlcGlesRendererSession::drawFullscreen(
        const WlcGlesTextureDrawContext& context, GLuint texture,
        int32_t viewportWidth, int32_t viewportHeight, const char* drawError) {
    return wlc_gles_texture_draw_fullscreen(context, texturePipeline_, texture,
            viewportWidth, viewportHeight, drawError);
}

uint32_t WlcGlesRendererSession::blurWidth() const noexcept {
    return blur_.width;
}

uint32_t WlcGlesRendererSession::blurHeight() const noexcept {
    return blur_.height;
}

void WlcGlesRendererSession::destroyBlurScratch() noexcept {
    wlc_gles_blur_scratch_destroy(&blur_);
}

bool WlcGlesRendererSession::createBlurScratch(
        const WlcGlesBlurContext& context, uint32_t width, uint32_t height) {
    return wlc_gles_blur_scratch_create(context, &blur_, width, height);
}

bool WlcGlesRendererSession::executeBlur(
        const WlcGlesBlurContext& context, GLuint sourceTexture,
        uint32_t width, uint32_t height, int32_t radius,
        int32_t viewportWidth, int32_t viewportHeight,
        WlcGlesBlurTimings* timings) {
    if (texturePipeline_.vertexBuffer == 0) return false;
    return wlc_gles_blur_execute(context, &blur_, sourceTexture,
            texturePipeline_.vertexBuffer, width, height, radius,
            viewportWidth, viewportHeight, timings);
}

void WlcGlesRendererSession::populateCompositorContext(
        WlcGlesCompositorContext* context) const noexcept {
    if (context == nullptr) return;
    context->shaderProgram = texturePipeline_.shaderProgram;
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
