#include "wlc_renderer_backend.h"

#include <cstdint>

#define WLC_CHECK(condition) do { if (!(condition)) return __LINE__; } while (false)

namespace {

class FakeRendererBackend final : public WlcRendererBackend {
public:
    bool initialize(const WlcRendererBackendContext&, bool supportsEs3) override {
        initialized = true;
        es3 = supportsEs3;
        return true;
    }
    void shutdown() noexcept override { initialized = false; previewAllocated = false; }
    bool supportsPixelFormat(WlcPixelFormat format) const noexcept override {
        return format == WLC_PIXEL_FORMAT_RGBA8 || format == WLC_PIXEL_FORMAT_RGB8
                || (es3 && (format == WLC_PIXEL_FORMAT_R8
                || format == WLC_PIXEL_FORMAT_RG8));
    }
    bool createTextures(uint32_t count, WlcBackendTextureHandle* output,
                        const WlcTextureSampling&) override {
        if (!initialized || output == nullptr) return false;
        for (uint32_t i = 0; i < count; ++i) output[i] = nextHandle++;
        return true;
    }
    bool destroyTextures(const WlcBackendTextureHandle*, uint32_t) override { return initialized; }
    bool uploadTexture(WlcBackendTextureHandle texture, const uint8_t*, uint32_t,
                       uint32_t, WlcPixelFormat, bool, double*) override {
        return initialized && texture != 0;
    }
    bool setTextureSampling(WlcBackendTextureHandle texture,
                            const WlcTextureSampling&) override {
        return initialized && texture != 0;
    }
    bool drawTexture(WlcBackendTextureHandle texture, const WlcTextureSampling&,
                     int32_t width, int32_t height) override {
        return initialized && texture != 0 && width > 0 && height > 0;
    }
    bool uploadPreviewRgba(const uint8_t* pixels, uint32_t width,
                           uint32_t height, bool reuseStorage) override {
        if (!initialized || pixels == nullptr || width == 0 || height == 0
                || (reuseStorage && !previewAllocated)) return false;
        previewAllocated = true;
        return true;
    }
    bool drawPreview(int32_t width, int32_t height) override {
        return initialized && previewAllocated && width > 0 && height > 0;
    }
    bool createRenderTarget(uint32_t width, uint32_t height,
                            WlcRendererTarget* output) override {
        if (!initialized || !output || !width || !height) return false;
        output->texture = nextHandle++;
        output->framebuffer = nextHandle++;
        return true;
    }
    bool destroyRenderTarget(const WlcRendererTarget&) override { return initialized; }
    bool beginRenderTarget(WlcBackendFramebufferHandle framebuffer, uint32_t width,
                           uint32_t height, float, float, float, float) override {
        return initialized && framebuffer != 0 && width && height;
    }
    bool restoreRenderTarget(WlcBackendFramebufferHandle, int32_t width,
                             int32_t height) override {
        return initialized && width > 0 && height > 0;
    }
    bool clearSurface(int32_t width, int32_t height,
                      float, float, float, float) override {
        return initialized && width > 0 && height > 0;
    }
    bool beginFrame(int32_t width, int32_t height,
                    float, float, float, float) override {
        return initialized && width > 0 && height > 0;
    }
    void preparePresent() noexcept override {}
    void finishPresent() noexcept override {}
    bool prepareBlur() override { return initialized; }
    void releaseBlurResources() noexcept override {}
    bool prepareBlurScratch(uint32_t width, uint32_t height) override {
        return initialized && width > 0 && height > 0;
    }
    bool blurTexture(WlcBackendTextureHandle source, uint32_t width,
                     uint32_t height, int32_t radius, int32_t viewportWidth,
                     int32_t viewportHeight, WlcRendererBlurTimings*) override {
        return initialized && source != 0 && width && height && radius > 0
                && viewportWidth > 0 && viewportHeight > 0;
    }
    bool drawCompositorPacket(const WlcCompositorDrawPacket&,
                              const WlcCompositorDrawResources& resources) override {
        return initialized && resources.source.object != 0;
    }

    bool initialized = false;
    bool es3 = false;
    bool previewAllocated = false;
    WlcBackendTextureHandle nextHandle = 1;
};

}  // namespace

int main() {
    FakeRendererBackend backend;
    WLC_CHECK(backend.initialize(WlcRendererBackendContext{}, true));
    WLC_CHECK(backend.supportsPixelFormat(WLC_PIXEL_FORMAT_RGBA8));
    WLC_CHECK(backend.supportsPixelFormat(WLC_PIXEL_FORMAT_RGB8));
    WLC_CHECK(backend.supportsPixelFormat(WLC_PIXEL_FORMAT_R8));
    WLC_CHECK(!backend.supportsPixelFormat(static_cast<WlcPixelFormat>(99)));

    WlcBackendTextureHandle handles[2]{};
    WLC_CHECK(backend.createTextures(2, handles, WlcTextureSampling{}));
    WLC_CHECK(handles[0] != 0 && handles[1] != 0 && handles[0] != handles[1]);
    WLC_CHECK(backend.drawTexture(handles[0], WlcTextureSampling{}, 1080, 2400));
    const uint8_t previewPixel[4] = {0, 0, 0, 255};
    WLC_CHECK(backend.uploadPreviewRgba(previewPixel, 1, 1, false));
    WLC_CHECK(backend.drawPreview(1080, 2400));
    WLC_CHECK(backend.uploadPreviewRgba(previewPixel, 1, 1, true));
    const uint8_t pixel[4] = {255, 0, 0, 255};
    WLC_CHECK(backend.uploadTexture(handles[0], pixel, 1, 1,
            WLC_PIXEL_FORMAT_RGBA8, false, nullptr));
    WLC_CHECK(backend.setTextureSampling(handles[0], WlcTextureSampling{}));
    WLC_CHECK(backend.clearSurface(1080, 2400, 0, 0, 0, 1));
    WLC_CHECK(backend.beginFrame(1080, 2400, 0, 0, 0, 1));

    WlcRendererTarget target{};
    WLC_CHECK(backend.createRenderTarget(128, 128, &target));
    WLC_CHECK(target.texture != 0 && target.framebuffer != 0);
    WLC_CHECK(target.texture != target.framebuffer);
    WLC_CHECK(backend.beginRenderTarget(target.framebuffer, 128, 128, 0, 0, 0, 0));
    WLC_CHECK(backend.restoreRenderTarget(0, 1080, 2400));

    WlcRendererBlurTimings blurTimings{};
    WLC_CHECK(backend.prepareBlur());
    WLC_CHECK(backend.prepareBlurScratch(128, 128));
    WLC_CHECK(backend.blurTexture(handles[0], 128, 128, 4,
            1080, 2400, &blurTimings));
    WlcCompositorDrawPacket packet{};
    WlcCompositorDrawResources resources{};
    resources.source = {handles[0], WlcTextureSampling{}};
    WLC_CHECK(backend.drawCompositorPacket(packet, resources));
    backend.preparePresent();
    backend.finishPresent();
    backend.releaseBlurResources();
    backend.destroyRenderTarget(target);
    backend.destroyTextures(handles, 2);
    backend.shutdown();
    WLC_CHECK(!backend.initialized);
    return 0;
}
