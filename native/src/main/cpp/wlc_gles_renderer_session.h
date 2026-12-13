#pragma once

#include "wlc_renderer_backend.h"
#include "wlc_effects_executor.h"
#include "wlc_gles_blur_adapter.h"
#include "wlc_gles_compositor_adapter.h"
#include "wlc_gles_frame_adapter.h"
#include "wlc_gles_render_target_adapter.h"
#include "wlc_gles_texture_draw_adapter.h"
#include "wlc_gles_texture_pipeline_adapter.h"
#include "wlc_gles_external_texture_adapter.h"
#include "wlc_gles_texture_resource_adapter.h"
#include "wlc_gles_shader_manager.h"
#include "wlc_custom_shader_registry.h"
#include "wlc_custom_shader_backend.h"

#include <cstdint>

// Concrete GLES renderer for one graphics session. It owns renderer-specific
// pipeline and blur state and translates neutral backend handles at this edge.
class WlcGlesRendererSession final : public WlcRendererBackend, public WlcCustomShaderBackend {
public:
    WlcGlesRendererSession() noexcept;
    bool initialize(const WlcRendererBackendContext& context) override;
    void shutdown() noexcept override;
    bool supportsPixelFormat(WlcPixelFormat format) const noexcept override;
    bool getContextDiagnostics(char* output, uint32_t capacity) const noexcept override;
    void* queryCapability(uint32_t capability) noexcept override;
    bool registerCustomShader(const WlcCustomShaderDescriptor& descriptor,
                              WlcCustomShaderId* output) override;
    bool unregisterCustomShader(WlcCustomShaderId id) override;
    const WlcCustomShaderDescriptor* findCustomShader(
            WlcCustomShaderId id) const noexcept override;

    bool createTextures(uint32_t count, WlcBackendTextureHandle* output,
                        const WlcTextureSampling& sampling) override;
    bool destroyTextures(const WlcBackendTextureHandle* handles,
                         uint32_t count) override;
    bool uploadTexture(WlcBackendTextureHandle texture, const uint8_t* pixels,
                       uint32_t width, uint32_t height, WlcPixelFormat format,
                       bool reuseStorage, double* uploadMs) override;
    bool setTextureSampling(WlcBackendTextureHandle texture,
                            const WlcTextureSampling& sampling) override;
    bool drawTexture(WlcBackendTextureHandle texture,
                     const WlcTextureSampling& sampling,
                     int32_t viewportWidth, int32_t viewportHeight) override;
    bool drawRenderTargetTexture(WlcBackendTextureHandle texture,
                                 const WlcTextureSampling& sampling,
                                 int32_t viewportWidth, int32_t viewportHeight) override;
    bool createExternalTexture(WlcBackendTextureHandle* output) override;
    bool destroyExternalTexture(WlcBackendTextureHandle texture) override;
    bool copyExternalTextureToRenderTarget(
            WlcBackendTextureHandle externalTexture,
            WlcBackendFramebufferHandle framebuffer,
            uint32_t width, uint32_t height,
            int32_t parentWidth, int32_t parentHeight,
            const float transform[16]) override;

    bool uploadPreviewRgba(const uint8_t* pixels, uint32_t width,
                           uint32_t height, bool reuseStorage) override;
    bool drawPreview(int32_t viewportWidth, int32_t viewportHeight) override;

    bool createRenderTarget(uint32_t width, uint32_t height,
                            WlcRendererTarget* output) override;
    bool destroyRenderTarget(const WlcRendererTarget& target) override;
    bool beginRenderTarget(WlcBackendFramebufferHandle framebuffer,
                           uint32_t width, uint32_t height,
                           float red, float green, float blue, float alpha) override;
    bool restoreRenderTarget(WlcBackendFramebufferHandle framebuffer,
                             int32_t width, int32_t height) override;

    bool clearSurface(int32_t width, int32_t height,
                      float red, float green, float blue, float alpha) override;
    bool beginFrame(int32_t width, int32_t height,
                    float red, float green, float blue, float alpha) override;
    void preparePresent() noexcept override;
    void finishPresent() noexcept override;

    bool prepareBlur() override;
    void releaseBlurResources() noexcept override;
    bool prepareBlurScratch(uint32_t width, uint32_t height) override;
    bool blurTexture(WlcBackendTextureHandle source, uint32_t width,
                     uint32_t height, int32_t radius, int32_t viewportWidth,
                     int32_t viewportHeight,
                     WlcRendererBlurTimings* timings) override;
    bool drawCompositorPacket(const WlcCompositorDrawPacket& packet,
                              const WlcCompositorDrawResources& resources) override;

    WlcEffectsExecutionResult executeEffects(
            uint64_t sourceTexture, uint32_t width, uint32_t height,
            bool sourceIsRenderTarget, const WlcEffectsPass* passes, uint32_t passCount,
            void* targetUserData,
            bool (*acquireTarget)(void*, uint32_t, uint32_t, WlcEffectsTarget*),
            void (*releaseTarget)(void*, const WlcEffectsTarget&),
            const WlcRendererTarget& output,
            WlcBackendFramebufferHandle parentFramebuffer,
            int32_t parentViewportWidth, int32_t parentViewportHeight) override;

    bool ensureTexturePipeline(const WlcGlesTexturePipelineContext& context);
    bool drawFullscreen(const WlcGlesTextureDrawContext& context,
                        GLuint texture, int32_t viewportWidth,
                        int32_t viewportHeight, const char* drawError);
    void populateCompositorContext(WlcGlesCompositorContext* context) const noexcept;

    // Internal renderer-side access for shader-backed pipeline adapters.
    WlcGlesShaderManager& shaderManager() noexcept { return shaderManager_; }
    WlcCustomShaderRegistry& customShaderRegistry() noexcept { return customShaderRegistry_; }
    const WlcGlesShaderManager& shaderManager() const noexcept { return shaderManager_; }

private:
    static void setErrorCallback(void* userData, const char* message);
    static void logMessageCallback(void* userData, const char* message);
    static void markContextLostCallback(void* userData);
    static bool isContextLostCallback(void* userData);
    static bool checkErrorCallback(void* userData, const char* operation);
    static bool clearErrorsCallback(void* userData);
    static bool compositorPrepareCallback(void* userData,
                                          WlcGlesCompositorContext* context);

    WlcGlesTextureResourceContext textureResourceContext() noexcept;
    WlcGlesTexturePipelineContext texturePipelineContext() noexcept;
    WlcGlesExternalTextureContext externalTextureContext() noexcept;
    WlcGlesTextureDrawContext textureDrawContext() noexcept;
    WlcGlesRenderTargetContext renderTargetContext() noexcept;
    WlcGlesFrameContext frameContext() noexcept;
    WlcGlesBlurContext blurContext() noexcept;

    WlcRendererBackendContext context_{};
    bool initialized_ = false;
    bool supportsEs3_ = false;
    bool contextLost_ = false;
    char glVersion_[128] = "unavailable";
    char glslVersion_[128] = "unavailable";
    WlcGlesShaderManager shaderManager_;
    WlcCustomShaderRegistry customShaderRegistry_;
    WlcGlesTexturePipeline texturePipeline_{};
    WlcGlesExternalTexturePipeline externalTexturePipeline_{};
    WlcGlesBlurState blur_{};
};
