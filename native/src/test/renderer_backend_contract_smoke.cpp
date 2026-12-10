#include "wlc_renderer_backend.h"

#include <cassert>
#include <cstdint>

namespace {

class FakeRendererBackend final : public WlcRendererBackend {
public:
    bool initialize(const WlcRendererBackendContext&, bool supportsEs3) override {
        initialized = true;
        es3 = supportsEs3;
        return true;
    }
    void shutdown() noexcept override { initialized = false; }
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
    WlcBackendTextureHandle nextHandle = 1;
};

}  // namespace

int main() {
    FakeRendererBackend backend;
    assert(backend.initialize(WlcRendererBackendContext{}, true));
    assert(backend.supportsPixelFormat(WLC_PIXEL_FORMAT_RGBA8));
    assert(backend.supportsPixelFormat(WLC_PIXEL_FORMAT_RGB8));
    assert(backend.supportsPixelFormat(WLC_PIXEL_FORMAT_R8));
    assert(!backend.supportsPixelFormat(static_cast<WlcPixelFormat>(99)));

    WlcBackendTextureHandle handles[2]{};
    assert(backend.createTextures(2, handles, WlcTextureSampling{}));
    assert(handles[0] != 0 && handles[1] != 0 && handles[0] != handles[1]);
    assert(backend.drawTexture(handles[0], WlcTextureSampling{}, 1080, 2400));
    const uint8_t pixel[4] = {255, 0, 0, 255};
    assert(backend.uploadTexture(handles[0], pixel, 1, 1,
            WLC_PIXEL_FORMAT_RGBA8, false, nullptr));
    assert(backend.setTextureSampling(handles[0], WlcTextureSampling{}));
    assert(backend.clearSurface(1080, 2400, 0, 0, 0, 1));
    assert(backend.beginFrame(1080, 2400, 0, 0, 0, 1));

    WlcRendererTarget target{};
    assert(backend.createRenderTarget(128, 128, &target));
    assert(target.texture != 0 && target.framebuffer != 0);
    assert(target.texture != target.framebuffer);
    assert(backend.beginRenderTarget(target.framebuffer, 128, 128, 0, 0, 0, 0));
    assert(backend.restoreRenderTarget(0, 1080, 2400));

    WlcRendererBlurTimings blurTimings{};
    assert(backend.prepareBlurScratch(128, 128));
    assert(backend.blurTexture(handles[0], 128, 128, 4,
            1080, 2400, &blurTimings));
    WlcCompositorDrawPacket packet{};
    WlcCompositorDrawResources resources{};
    resources.source = {handles[0], WlcTextureSampling{}};
    assert(backend.drawCompositorPacket(packet, resources));
    backend.preparePresent();
    backend.finishPresent();
    backend.releaseBlurResources();
    backend.destroyRenderTarget(target);
    backend.destroyTextures(handles, 2);
    backend.shutdown();
    assert(!backend.initialized);
    return 0;
}
