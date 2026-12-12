#include "wlc_graphics.h"
#include "wlc_graphics_internal.h"
#include "wlc_renderer_backend.h"

#include <cstdint>
#include <new>

#define WLC_CHECK(condition) do { if (!(condition)) return __LINE__; } while (0)

namespace {

struct Trace {
    bool failMakeCurrent = false;
    bool failPrepareBlur = false;
    bool failPrepareScratch = false;
    bool failBlurTexture = false;
    uint64_t nextHandle = 1;
    uint32_t uploadCalls = 0;
    uint32_t prepareBlurCalls = 0;
    uint32_t prepareScratchCalls = 0;
    uint32_t blurCalls = 0;
    uint32_t releaseBlurCalls = 0;
    uint32_t shutdownCalls = 0;
    uint32_t platformDestroyCalls = 0;
    uint32_t lastScratchWidth = 0;
    uint32_t lastScratchHeight = 0;
    uint32_t lastBlurWidth = 0;
    uint32_t lastBlurHeight = 0;
    int32_t lastRadius = 0;
    int32_t lastViewportWidth = 0;
    int32_t lastViewportHeight = 0;
    WlcBackendTextureHandle lastBlurSource = 0;
    bool lastUploadReusedStorage = false;
};

bool platformMakeCurrent(void* context) {
    return context != nullptr && !static_cast<Trace*>(context)->failMakeCurrent;
}
bool platformSwapBuffers(void*) { return true; }
int32_t platformWidth(void*) { return 800; }
int32_t platformHeight(void*) { return 600; }
uint32_t platformTakeError(void*, uint32_t* failureKind) {
    if (failureKind != nullptr) *failureKind = WLC_GRAPHICS_PLATFORM_FAILURE_NONE;
    return 0;
}
void platformDestroy(void* context) {
    if (context != nullptr) ++static_cast<Trace*>(context)->platformDestroyCalls;
}
void ignoreLog(const char*) {}

class FakeRendererBackend final : public WlcRendererBackend {
public:
    explicit FakeRendererBackend(Trace* trace) : trace_(trace) {}

    bool initialize(const WlcRendererBackendContext&) override { return trace_ != nullptr; }
    void shutdown() noexcept override { if (trace_) ++trace_->shutdownCalls; }
    bool supportsPixelFormat(WlcPixelFormat) const noexcept override { return true; }

    bool createTextures(uint32_t count, WlcBackendTextureHandle* output,
                        const WlcTextureSampling&) override {
        if (!trace_ || !output || count == 0) return false;
        for (uint32_t i = 0; i < count; ++i) output[i] = trace_->nextHandle++;
        return true;
    }
    bool destroyTextures(const WlcBackendTextureHandle*, uint32_t count) override {
        return trace_ != nullptr && count != 0;
    }
    bool uploadTexture(WlcBackendTextureHandle, const uint8_t* pixels,
                       uint32_t, uint32_t, WlcPixelFormat, bool reuseStorage,
                       double* uploadMs) override {
        if (!trace_ || !pixels) return false;
        ++trace_->uploadCalls;
        trace_->lastUploadReusedStorage = reuseStorage;
        if (uploadMs) *uploadMs = 0.0;
        return true;
    }
    bool setTextureSampling(WlcBackendTextureHandle,
                            const WlcTextureSampling&) override { return true; }
    bool drawTexture(WlcBackendTextureHandle, const WlcTextureSampling&,
                     int32_t, int32_t) override { return true; }
    bool uploadPreviewRgba(const uint8_t*, uint32_t, uint32_t, bool) override { return true; }
    bool drawPreview(int32_t, int32_t) override { return true; }

    bool createRenderTarget(uint32_t, uint32_t, WlcRendererTarget* output) override {
        if (!trace_ || !output) return false;
        output->texture = trace_->nextHandle++;
        output->framebuffer = trace_->nextHandle++;
        return true;
    }
    bool destroyRenderTarget(const WlcRendererTarget&) override { return trace_ != nullptr; }
    bool beginRenderTarget(WlcBackendFramebufferHandle, uint32_t, uint32_t,
                           float, float, float, float) override { return true; }
    bool restoreRenderTarget(WlcBackendFramebufferHandle, int32_t, int32_t) override { return true; }

    bool clearSurface(int32_t, int32_t, float, float, float, float) override { return true; }
    bool beginFrame(int32_t, int32_t, float, float, float, float) override { return true; }
    void preparePresent() noexcept override {}
    void finishPresent() noexcept override {}

    bool prepareBlur() override {
        if (!trace_) return false;
        ++trace_->prepareBlurCalls;
        return !trace_->failPrepareBlur;
    }
    void releaseBlurResources() noexcept override {
        if (trace_) ++trace_->releaseBlurCalls;
    }
    bool prepareBlurScratch(uint32_t width, uint32_t height) override {
        if (!trace_) return false;
        ++trace_->prepareScratchCalls;
        trace_->lastScratchWidth = width;
        trace_->lastScratchHeight = height;
        return !trace_->failPrepareScratch;
    }
    bool blurTexture(WlcBackendTextureHandle source, uint32_t width, uint32_t height,
                     int32_t radius, int32_t viewportWidth, int32_t viewportHeight,
                     WlcRendererBlurTimings* timings) override {
        if (!trace_) return false;
        ++trace_->blurCalls;
        trace_->lastBlurSource = source;
        trace_->lastBlurWidth = width;
        trace_->lastBlurHeight = height;
        trace_->lastRadius = radius;
        trace_->lastViewportWidth = viewportWidth;
        trace_->lastViewportHeight = viewportHeight;
        if (timings) {
            timings->programMs = 1.25;
            timings->passesMs = 2.5;
            timings->iterations = radius > 8 ? 2 : 1;
        }
        return !trace_->failBlurTexture;
    }
    bool drawCompositorPacket(const WlcCompositorDrawPacket&,
                              const WlcCompositorDrawResources&) override { return true; }

private:
    Trace* trace_;
};

Trace* gTrace = nullptr;

WlcRendererBackend* rendererFactory() noexcept {
    return gTrace == nullptr ? nullptr : new (std::nothrow) FakeRendererBackend(gTrace);
}

WlcSessionId attach(Trace* trace) {
    gTrace = trace;
    WlcGraphicsPlatform platform{trace, platformMakeCurrent, platformSwapBuffers,
            platformWidth, platformHeight, platformTakeError, platformDestroy, nullptr};
    return wlc_graphics_internal_attach_platform(&platform, rendererFactory);
}

bool upload(WlcSessionId session, WlcTextureId texture,
            uint32_t width, uint32_t height, WlcPixelFormat format = WLC_PIXEL_FORMAT_RGBA8) {
    static const uint8_t pixel[4] = {0, 64, 128, 255};
    return wlc_graphics_texture_upload_format(session, texture, pixel, width, height, format);
}

bool stats(WlcSessionId session, WlcTextureId texture,
           uint32_t expectedWidth, uint32_t expectedHeight,
           uint64_t expectedAllocations, uint64_t expectedUpdates) {
    uint32_t width = 0, height = 0;
    uint64_t allocations = 0, updates = 0;
    return wlc_graphics_texture_get_stats(session, texture, &width, &height,
            &allocations, &updates)
            && width == expectedWidth && height == expectedHeight
            && allocations == expectedAllocations && updates == expectedUpdates;
}

}  // namespace

int main() {
    wlc_graphics_internal_set_logger(ignoreLog);

    // API validation and unsupported source types must not reach the backend.
    Trace trace;
    const WlcSessionId session = attach(&trace);
    WLC_CHECK(session != 0);
    const WlcTextureId source = wlc_graphics_texture_create(session);
    WLC_CHECK(source != 0);
    WLC_CHECK(!wlc_graphics_texture_blur(session, source, 0));
    WLC_CHECK(!wlc_graphics_texture_blur(session, source, 25));
    WLC_CHECK(!wlc_graphics_texture_blur(session, source, 1));
    WLC_CHECK(trace.prepareBlurCalls == 0);

    WLC_CHECK(upload(session, source, 8, 8));
    WLC_CHECK(stats(session, source, 8, 8, 1, 0));

    const WlcTextureId rgb = wlc_graphics_texture_create(session);
    WLC_CHECK(rgb != 0 && upload(session, rgb, 8, 8, WLC_PIXEL_FORMAT_RGB8));
    const WlcTextureId target = wlc_graphics_render_target_create(session, 8, 8);
    WLC_CHECK(target != 0);
    WLC_CHECK(!wlc_graphics_texture_blur(session, rgb, 1));
    WLC_CHECK(!wlc_graphics_texture_blur(session, target, 1));
    WLC_CHECK(trace.prepareBlurCalls == 0);

    WLC_CHECK(wlc_graphics_frame_begin(session, 0, 0, 0, 1));
    WLC_CHECK(!wlc_graphics_texture_blur(session, source, 1));
    WLC_CHECK(wlc_graphics_frame_end(session));
    WLC_CHECK(trace.prepareBlurCalls == 0);

    trace.failMakeCurrent = true;
    WLC_CHECK(!wlc_graphics_texture_blur(session, source, 1));
    WLC_CHECK(trace.prepareBlurCalls == 0);
    trace.failMakeCurrent = false;

    trace.failPrepareBlur = true;
    WLC_CHECK(!wlc_graphics_texture_blur(session, source, 1));
    WLC_CHECK(trace.prepareBlurCalls == 1 && trace.prepareScratchCalls == 0);
    trace.failPrepareBlur = false;

    trace.failPrepareScratch = true;
    WLC_CHECK(!wlc_graphics_texture_blur(session, source, 1));
    WLC_CHECK(trace.prepareScratchCalls == 1);
    WLC_CHECK(stats(session, source, 8, 8, 1, 0));
    trace.failPrepareScratch = false;

    trace.failBlurTexture = true;
    WLC_CHECK(!wlc_graphics_texture_blur(session, source, 8));
    WLC_CHECK(trace.prepareScratchCalls == 2 && trace.blurCalls == 1);
    WLC_CHECK(stats(session, source, 8, 8, 1, 0));
    trace.failBlurTexture = false;

    // Successful blur updates the existing texture; same-size calls reuse scratch.
    WLC_CHECK(wlc_graphics_texture_blur(session, source, 8));
    WLC_CHECK(trace.blurCalls == 2 && trace.prepareScratchCalls == 2);
    WLC_CHECK(trace.lastBlurSource != 0 && trace.lastBlurWidth == 8
            && trace.lastBlurHeight == 8 && trace.lastRadius == 8);
    WLC_CHECK(trace.lastViewportWidth == 800 && trace.lastViewportHeight == 600);
    WLC_CHECK(stats(session, source, 8, 8, 1, 1));

    WLC_CHECK(wlc_graphics_texture_blur(session, source, 9));
    WLC_CHECK(trace.blurCalls == 3 && trace.prepareScratchCalls == 2);
    WLC_CHECK(trace.lastRadius == 9);
    WLC_CHECK(stats(session, source, 8, 8, 1, 2));

    // A dimension change replaces the scratch target and preserves texture allocation stats.
    WLC_CHECK(upload(session, source, 16, 8));
    WLC_CHECK(wlc_graphics_texture_blur(session, source, 24));
    WLC_CHECK(trace.prepareScratchCalls == 3);
    WLC_CHECK(trace.lastScratchWidth == 16 && trace.lastScratchHeight == 8);
    WLC_CHECK(trace.lastRadius == 24);
    WLC_CHECK(stats(session, source, 16, 8, 2, 3));

    WLC_CHECK(wlc_graphics_texture_delete(session, target));
    WLC_CHECK(wlc_graphics_texture_delete(session, rgb));
    WLC_CHECK(wlc_graphics_texture_delete(session, source));
    WLC_CHECK(wlc_graphics_texture_count(session) == 0);
    WLC_CHECK(wlc_graphics_internal_detach_platform(session));
    WLC_CHECK(trace.releaseBlurCalls == 1 && trace.shutdownCalls == 1);
    WLC_CHECK(trace.platformDestroyCalls == 1);
    WLC_CHECK(wlc_graphics_active_session_count() == 0);

    // Scratch bytes share the 128 MiB session budget with independent textures.
    Trace budgetTrace;
    const WlcSessionId budgetSession = attach(&budgetTrace);
    WLC_CHECK(budgetSession != 0);
    WlcTextureId large[3] = {};
    WLC_CHECK(wlc_graphics_texture_create_batch(budgetSession, 3, large));
    WLC_CHECK(upload(budgetSession, large[0], 4096, 4096));
    WLC_CHECK(upload(budgetSession, large[1], 4096, 4096));
    const uint32_t scratchCallsAtLimit = budgetTrace.prepareScratchCalls;
    WLC_CHECK(!wlc_graphics_texture_blur(budgetSession, large[0], 8));
    WLC_CHECK(budgetTrace.prepareBlurCalls == 1);
    WLC_CHECK(budgetTrace.prepareScratchCalls == scratchCallsAtLimit);
    const uint32_t uploadsAtLimit = budgetTrace.uploadCalls;
    WLC_CHECK(!upload(budgetSession, large[2], 1, 1));
    WLC_CHECK(budgetTrace.uploadCalls == uploadsAtLimit);

    WLC_CHECK(wlc_graphics_texture_delete(budgetSession, large[1]));
    WLC_CHECK(wlc_graphics_texture_blur(budgetSession, large[0], 8));
    WLC_CHECK(budgetTrace.prepareScratchCalls == scratchCallsAtLimit + 1);
    const uint32_t uploadsWithScratch = budgetTrace.uploadCalls;
    WLC_CHECK(!upload(budgetSession, large[2], 1, 1));
    WLC_CHECK(budgetTrace.uploadCalls == uploadsWithScratch);
    WLC_CHECK(wlc_graphics_texture_delete(budgetSession, large[0]));
    WLC_CHECK(wlc_graphics_texture_delete(budgetSession, large[2]));
    WLC_CHECK(wlc_graphics_internal_detach_platform(budgetSession));
    WLC_CHECK(budgetTrace.releaseBlurCalls == 1 && budgetTrace.shutdownCalls == 1);
    WLC_CHECK(budgetTrace.platformDestroyCalls == 1);
    WLC_CHECK(wlc_graphics_active_session_count() == 0);

    gTrace = nullptr;
    return 0;
}
