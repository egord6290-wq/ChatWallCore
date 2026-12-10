#pragma once

#include "wlc_renderer_backend.h"
#include "wlc_gles_blur_adapter.h"
#include "wlc_gles_compositor_adapter.h"
#include "wlc_gles_frame_adapter.h"
#include "wlc_gles_render_target_adapter.h"
#include "wlc_gles_texture_draw_adapter.h"
#include "wlc_gles_texture_pipeline_adapter.h"
#include "wlc_gles_texture_resource_adapter.h"

#include <cstdint>

// Concrete GLES renderer for one graphics session. It owns renderer-specific
// pipeline and blur state and translates neutral backend handles at this edge.
class WlcGlesRendererSession final : public WlcRendererBackend {
public:
    bool initialize(const WlcRendererBackendContext& context,
                    bool platformSupportsEs3) override;
    void shutdown() noexcept override;
    bool supportsPixelFormat(WlcPixelFormat format) const noexcept override;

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

    bool prepareBlurScratch(uint32_t width, uint32_t height) override;
    bool blurTexture(WlcBackendTextureHandle source, uint32_t width,
                     uint32_t height, int32_t radius, int32_t viewportWidth,
                     int32_t viewportHeight,
                     WlcRendererBlurTimings* timings) override;
    bool drawCompositorPacket(const WlcCompositorDrawPacket& packet,
                              const WlcCompositorDrawResources& resources) override;

    // Legacy preview uses the backend-owned default texture; its public upload
    // path is migrated separately from independent ResourceManager textures.
    bool ensureTexturePipeline(const WlcGlesTexturePipelineContext& context);
    void destroyBlur() noexcept;
    void destroyTexturePipeline() noexcept;
    GLuint defaultTexture() const noexcept;
    bool drawFullscreen(const WlcGlesTextureDrawContext& context,
                        GLuint texture, int32_t viewportWidth,
                        int32_t viewportHeight, const char* drawError);
    uint32_t blurWidth() const noexcept;
    uint32_t blurHeight() const noexcept;
    void destroyBlurScratch() noexcept;
    bool createBlurScratch(const WlcGlesBlurContext& context,
                           uint32_t width, uint32_t height);
    bool executeBlur(const WlcGlesBlurContext& context, GLuint sourceTexture,
                     uint32_t width, uint32_t height, int32_t radius,
                     int32_t viewportWidth, int32_t viewportHeight,
                     WlcGlesBlurTimings* timings);
    void populateCompositorContext(WlcGlesCompositorContext* context) const noexcept;

private:
    static void setErrorCallback(void* userData, const char* message);
    static void logMessageCallback(void* userData, const char* message);
    static bool checkErrorCallback(void* userData, const char* operation);
    static void clearErrorsCallback(void* userData);
    static bool compositorPrepareCallback(void* userData,
                                          WlcGlesCompositorContext* context);

    WlcGlesTextureResourceContext textureResourceContext() noexcept;
    WlcGlesTexturePipelineContext texturePipelineContext() noexcept;
    WlcGlesTextureDrawContext textureDrawContext() noexcept;
    WlcGlesRenderTargetContext renderTargetContext() noexcept;
    WlcGlesFrameContext frameContext() noexcept;
    WlcGlesBlurContext blurContext() noexcept;

    WlcRendererBackendContext context_{};
    bool initialized_ = false;
    bool supportsEs3_ = false;
    WlcGlesTexturePipeline texturePipeline_{};
    WlcGlesBlurState blur_{};
};
