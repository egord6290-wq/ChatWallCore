#include "wlc_graphics.h"
#include "wlc_graphics_internal.h"
#include "wlc_renderer_backend.h"

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <new>
#include <vector>

#define WLC_CHECK(condition) do { if (!(condition)) return __LINE__; } while (0)

namespace {

struct Trace {
    bool failCreateTextures = false;
    bool failUpload = false;
    bool failDestroyTextures = false;
    bool failCreateRenderTarget = false;
    uint64_t nextBackendHandle = 1;
    uint32_t createTextureCalls = 0;
    uint32_t destroyTextureCalls = 0;
    uint32_t uploadCalls = 0;
    uint32_t renderTargetCreateCalls = 0;
    uint32_t renderTargetDestroyCalls = 0;
    uint32_t beginRenderTargetCalls = 0;
    uint32_t restoreRenderTargetCalls = 0;
    uint32_t shutdownCalls = 0;
    uint32_t platformDestroyCalls = 0;
    bool lastUploadReusedStorage = false;
    WlcBackendFramebufferHandle lastCreatedTargetFramebuffer = 0;
    WlcBackendFramebufferHandle lastBeginFramebuffer = 0;
    WlcBackendFramebufferHandle lastRestoreFramebuffer = 0;
    std::vector<bool> uploadReuseHistory;
};

Trace* gTrace = nullptr;

bool platformMakeCurrent(void*) { return true; }
bool platformSwapBuffers(void*) { return true; }
int32_t platformWidth(void*) { return 640; }
int32_t platformHeight(void*) { return 480; }
uint32_t platformTakeError(void*, uint32_t* failureKind) {
    if (failureKind != nullptr) *failureKind = WLC_GRAPHICS_PLATFORM_FAILURE_NONE;
    return 0;
}
void platformDestroy(void*) {
    if (gTrace != nullptr) ++gTrace->platformDestroyCalls;
}
void ignoreLog(const char*) {}

class FakeRendererBackend final : public WlcRendererBackend {
public:
    explicit FakeRendererBackend(Trace* trace) : trace_(trace) {}

    bool initialize(const WlcRendererBackendContext&) override { return true; }
    void shutdown() noexcept override {
        if (trace_ != nullptr) ++trace_->shutdownCalls;
    }
    bool supportsPixelFormat(WlcPixelFormat) const noexcept override { return true; }

    bool createTextures(uint32_t count, WlcBackendTextureHandle* output,
                        const WlcTextureSampling&) override {
        if (trace_ == nullptr || output == nullptr) return false;
        ++trace_->createTextureCalls;
        std::fill(output, output + count, 0);
        if (trace_->failCreateTextures) return false;
        for (uint32_t i = 0; i < count; ++i) output[i] = trace_->nextBackendHandle++;
        return true;
    }

    bool destroyTextures(const WlcBackendTextureHandle*, uint32_t count) override {
        if (trace_ == nullptr) return false;
        ++trace_->destroyTextureCalls;
        return !trace_->failDestroyTextures && count != 0;
    }

    bool uploadTexture(WlcBackendTextureHandle, const uint8_t* pixels,
                       uint32_t, uint32_t, WlcPixelFormat, bool reuseStorage,
                       double* uploadMs) override {
        if (trace_ == nullptr || pixels == nullptr) return false;
        ++trace_->uploadCalls;
        trace_->lastUploadReusedStorage = reuseStorage;
        trace_->uploadReuseHistory.push_back(reuseStorage);
        if (uploadMs != nullptr) *uploadMs = 0.0;
        return !trace_->failUpload;
    }

    bool setTextureSampling(WlcBackendTextureHandle,
                            const WlcTextureSampling&) override { return true; }
    bool drawTexture(WlcBackendTextureHandle, const WlcTextureSampling&,
                     int32_t, int32_t) override { return true; }
    bool uploadPreviewRgba(const uint8_t*, uint32_t, uint32_t, bool) override { return true; }
    bool drawPreview(int32_t, int32_t) override { return true; }

    bool createRenderTarget(uint32_t, uint32_t, WlcRendererTarget* output) override {
        if (trace_ == nullptr || output == nullptr) return false;
        ++trace_->renderTargetCreateCalls;
        if (trace_->failCreateRenderTarget) return false;
        output->texture = trace_->nextBackendHandle++;
        output->framebuffer = trace_->nextBackendHandle++;
        trace_->lastCreatedTargetFramebuffer = output->framebuffer;
        return true;
    }

    bool destroyRenderTarget(const WlcRendererTarget&) override {
        if (trace_ == nullptr) return false;
        ++trace_->renderTargetDestroyCalls;
        return true;
    }

    bool beginRenderTarget(WlcBackendFramebufferHandle framebuffer,
                           uint32_t, uint32_t, float, float, float, float) override {
        if (trace_ == nullptr) return false;
        ++trace_->beginRenderTargetCalls;
        trace_->lastBeginFramebuffer = framebuffer;
        return true;
    }

    bool restoreRenderTarget(WlcBackendFramebufferHandle framebuffer,
                             int32_t, int32_t) override {
        if (trace_ == nullptr) return false;
        ++trace_->restoreRenderTargetCalls;
        trace_->lastRestoreFramebuffer = framebuffer;
        return true;
    }

    bool clearSurface(int32_t, int32_t, float, float, float, float) override { return true; }
    bool beginFrame(int32_t, int32_t, float, float, float, float) override { return true; }
    void preparePresent() noexcept override {}
    void finishPresent() noexcept override {}
    bool prepareBlur() override { return true; }
    void releaseBlurResources() noexcept override {}
    bool prepareBlurScratch(uint32_t, uint32_t) override { return true; }
    bool blurTexture(WlcBackendTextureHandle, uint32_t, uint32_t, int32_t,
                     int32_t, int32_t, WlcRendererBlurTimings*) override { return true; }
    bool drawCompositorPacket(const WlcCompositorDrawPacket&,
                              const WlcCompositorDrawResources&) override { return true; }

private:
    Trace* trace_;
};

WlcRendererBackend* rendererFactory() noexcept {
    return gTrace == nullptr ? nullptr : new (std::nothrow) FakeRendererBackend(gTrace);
}

WlcGraphicsPlatform makePlatform(Trace* trace) {
    return {trace, platformMakeCurrent, platformSwapBuffers, platformWidth,
            platformHeight, platformTakeError, platformDestroy, nullptr};
}

WlcSessionId attach(Trace* trace) {
    gTrace = trace;
    WlcGraphicsPlatform platform = makePlatform(trace);
    return wlc_graphics_internal_attach_platform(&platform, rendererFactory);
}

bool uploadRgba(WlcSessionId session, WlcTextureId texture,
                uint32_t width, uint32_t height) {
    static const uint8_t pixel[4] = {0, 64, 128, 255};
    return wlc_graphics_texture_upload(session, texture, pixel, width, height);
}

}  // namespace

int main() {
    wlc_graphics_internal_set_logger(ignoreLog);
    const uint64_t initialLiveTextures = wlc_graphics_live_texture_count();

    // Independent texture lifecycle, storage reuse/reallocation and failure rollback.
    Trace textureTrace;
    const WlcSessionId textureSession = attach(&textureTrace);
    WLC_CHECK(textureSession != 0);
    WlcTextureId batch[2] = {};
    textureTrace.failCreateTextures = true;
    WLC_CHECK(!wlc_graphics_texture_create_batch(textureSession, 2, batch));
    WLC_CHECK(batch[0] == 0 && batch[1] == 0);
    WLC_CHECK(wlc_graphics_texture_count(textureSession) == 0);
    WLC_CHECK(wlc_graphics_live_texture_count() == initialLiveTextures);
    textureTrace.failCreateTextures = false;

    WLC_CHECK(wlc_graphics_texture_create_batch(textureSession, 2, batch));
    WLC_CHECK(batch[0] != 0 && batch[1] != 0 && batch[0] != batch[1]);
    WLC_CHECK(wlc_graphics_texture_count(textureSession) == 2);
    WLC_CHECK(wlc_graphics_live_texture_count() == initialLiveTextures + 2);

    textureTrace.failUpload = true;
    WLC_CHECK(!uploadRgba(textureSession, batch[0], 8, 8));
    uint32_t width = 99, height = 99;
    uint64_t allocations = 99, updates = 99;
    WLC_CHECK(wlc_graphics_texture_get_stats(textureSession, batch[0],
            &width, &height, &allocations, &updates));
    WLC_CHECK(width == 0 && height == 0 && allocations == 0 && updates == 0);
    textureTrace.failUpload = false;

    WLC_CHECK(uploadRgba(textureSession, batch[0], 8, 8));
    WLC_CHECK(!textureTrace.lastUploadReusedStorage);
    WLC_CHECK(uploadRgba(textureSession, batch[0], 8, 8));
    WLC_CHECK(textureTrace.lastUploadReusedStorage);
    WLC_CHECK(uploadRgba(textureSession, batch[0], 16, 8));
    WLC_CHECK(!textureTrace.lastUploadReusedStorage);

    static const uint8_t smallPixels[16 * 8] = {};
    WLC_CHECK(wlc_graphics_texture_upload_format(textureSession, batch[0],
            smallPixels, 16, 8, WLC_PIXEL_FORMAT_R8));
    WLC_CHECK(!textureTrace.lastUploadReusedStorage);
    WLC_CHECK(wlc_graphics_texture_get_stats(textureSession, batch[0],
            &width, &height, &allocations, &updates));
    WLC_CHECK(width == 16 && height == 8 && allocations == 3 && updates == 1);
    WLC_CHECK(textureTrace.uploadReuseHistory.size() == 5);
    WLC_CHECK(!textureTrace.uploadReuseHistory[0]
            && !textureTrace.uploadReuseHistory[1]
            && textureTrace.uploadReuseHistory[2]
            && !textureTrace.uploadReuseHistory[3]
            && !textureTrace.uploadReuseHistory[4]);

    WLC_CHECK(wlc_graphics_texture_set_sampling(textureSession, batch[0], 0, 1, 2, 1));
    textureTrace.failDestroyTextures = true;
    WLC_CHECK(!wlc_graphics_texture_delete(textureSession, batch[0]));
    WLC_CHECK(wlc_graphics_texture_count(textureSession) == 2);
    WLC_CHECK(wlc_graphics_live_texture_count() == initialLiveTextures + 2);
    WLC_CHECK(wlc_graphics_texture_get_stats(textureSession, batch[0],
            &width, &height, &allocations, &updates));
    WLC_CHECK(width == 16 && height == 8 && allocations == 3 && updates == 1);
    textureTrace.failDestroyTextures = false;
    WLC_CHECK(wlc_graphics_texture_delete(textureSession, batch[0]));
    WLC_CHECK(!wlc_graphics_texture_delete(textureSession, batch[0]));
    WLC_CHECK(wlc_graphics_texture_count(textureSession) == 1);

    // The 128 MiB session budget is enforced before the backend sees an upload.
    WlcTextureId budgetTextures[3] = {};
    WLC_CHECK(wlc_graphics_texture_create_batch(textureSession, 3, budgetTextures));
    WLC_CHECK(uploadRgba(textureSession, budgetTextures[0], 4096, 4096));
    WLC_CHECK(uploadRgba(textureSession, budgetTextures[1], 4096, 4096));
    const uint32_t uploadCallsAtLimit = textureTrace.uploadCalls;
    WLC_CHECK(!uploadRgba(textureSession, budgetTextures[2], 1, 1));
    WLC_CHECK(textureTrace.uploadCalls == uploadCallsAtLimit);
    WLC_CHECK(wlc_graphics_texture_delete(textureSession, budgetTextures[0]));
    WLC_CHECK(uploadRgba(textureSession, budgetTextures[2], 4096, 4096));
    WLC_CHECK(wlc_graphics_texture_delete(textureSession, budgetTextures[1]));
    WLC_CHECK(wlc_graphics_texture_delete(textureSession, budgetTextures[2]));
    WLC_CHECK(wlc_graphics_texture_delete(textureSession, batch[1]));

    // The per-session registry accepts exactly 16 live handles.
    WlcTextureId maxHandles[16] = {};
    WLC_CHECK(wlc_graphics_texture_create_batch(textureSession, 16, maxHandles));
    WLC_CHECK(wlc_graphics_texture_count(textureSession) == 16);
    WLC_CHECK(wlc_graphics_texture_create(textureSession) == 0);
    for (WlcTextureId id : maxHandles) WLC_CHECK(wlc_graphics_texture_delete(textureSession, id));
    WLC_CHECK(wlc_graphics_texture_count(textureSession) == 0);

    // Exact-size render-target pool reuse must not allocate a second backend target.
    WlcTextureId target = wlc_graphics_render_target_create(textureSession, 64, 64);
    WLC_CHECK(target != 0);
    const uint32_t targetCreatesBeforeReuse = textureTrace.renderTargetCreateCalls;
    WLC_CHECK(wlc_graphics_texture_delete(textureSession, target));
    WLC_CHECK(textureTrace.renderTargetDestroyCalls == 0);
    const WlcTextureId reusedTarget =
            wlc_graphics_render_target_create(textureSession, 64, 64);
    WLC_CHECK(reusedTarget != 0 && reusedTarget != target);
    WLC_CHECK(textureTrace.renderTargetCreateCalls == targetCreatesBeforeReuse);
    char resourceStats[768] = {};
    WLC_CHECK(wlc_graphics_internal_session_stats(textureSession, resourceStats, sizeof(resourceStats)));
    WLC_CHECK(std::strstr(resourceStats, "rt_allocations=1") != nullptr);
    WLC_CHECK(std::strstr(resourceStats, "rt_reuses=1") != nullptr);
    WLC_CHECK(std::strstr(resourceStats, "rt_pool_misses=1") != nullptr);
    WLC_CHECK(std::strstr(resourceStats, "rt_pool_rejections=0") != nullptr);
    WLC_CHECK(std::strstr(resourceStats, "rt_active_count=1") != nullptr);
    WLC_CHECK(std::strstr(resourceStats, "rt_active_render_target_bytes=16384") != nullptr);
    WLC_CHECK(std::strstr(resourceStats, "gpu_committed_bytes=16384") != nullptr);
    WLC_CHECK(std::strstr(resourceStats, "resource_scope=independent_handles_and_render_targets") != nullptr);
    WLC_CHECK(wlc_graphics_frame_begin(textureSession, 0, 0, 0, 0));
    WLC_CHECK(wlc_graphics_render_target_begin(textureSession, reusedTarget, 0, 0, 0, 0));
    WLC_CHECK(textureTrace.lastBeginFramebuffer != 0);
    WLC_CHECK(textureTrace.lastBeginFramebuffer == textureTrace.lastCreatedTargetFramebuffer);
    WLC_CHECK(wlc_graphics_render_target_end(textureSession));
    WLC_CHECK(textureTrace.lastRestoreFramebuffer == 0);
    WLC_CHECK(wlc_graphics_frame_end(textureSession));
    WLC_CHECK(wlc_graphics_texture_delete(textureSession, reusedTarget));

    // The pool is bounded to four entries; excess targets are destroyed immediately.
    WlcTextureId poolTargets[5] = {};
    for (uint32_t i = 0; i < 5; ++i) {
        poolTargets[i] = wlc_graphics_render_target_create(
                textureSession, 100 + i, 100);
        WLC_CHECK(poolTargets[i] != 0);
    }
    const uint32_t destroysBeforePoolCap = textureTrace.renderTargetDestroyCalls;
    for (WlcTextureId id : poolTargets) WLC_CHECK(wlc_graphics_texture_delete(textureSession, id));
    WLC_CHECK(textureTrace.renderTargetDestroyCalls == destroysBeforePoolCap + 2);
    std::memset(resourceStats, 0, sizeof(resourceStats));
    WLC_CHECK(wlc_graphics_internal_session_stats(textureSession, resourceStats, sizeof(resourceStats)));
    WLC_CHECK(std::strstr(resourceStats, "rt_pool_count=4") != nullptr);
    WLC_CHECK(std::strstr(resourceStats, "rt_pool_rejections=2") != nullptr);
    WLC_CHECK(std::strstr(resourceStats, "rt_pool_entry_limit=4") != nullptr);
    WLC_CHECK(std::strstr(resourceStats, "rt_pool_budget_bytes=33554432") != nullptr);
    const uint32_t createsBeforePoolMiss = textureTrace.renderTargetCreateCalls;
    const WlcTextureId poolMiss =
            wlc_graphics_render_target_create(textureSession, 104, 100);
    WLC_CHECK(poolMiss != 0);
    WLC_CHECK(textureTrace.renderTargetCreateCalls == createsBeforePoolMiss + 1);
    WLC_CHECK(wlc_graphics_texture_delete(textureSession, poolMiss));

    // Leave one ordinary texture and one active render target for session teardown.
    const WlcTextureId activeTexture = wlc_graphics_texture_create(textureSession);
    WLC_CHECK(activeTexture != 0 && uploadRgba(textureSession, activeTexture, 4, 4));
    const WlcTextureId activeTarget =
            wlc_graphics_render_target_create(textureSession, 32, 32);
    WLC_CHECK(activeTarget != 0);
    WLC_CHECK(wlc_graphics_texture_count(textureSession) == 2);
    const uint32_t destroysBeforeDetach = textureTrace.destroyTextureCalls;
    WLC_CHECK(wlc_graphics_live_texture_count() == initialLiveTextures + 2);
    WLC_CHECK(wlc_graphics_internal_detach_platform(textureSession));
    WLC_CHECK(textureTrace.destroyTextureCalls == destroysBeforeDetach + 2);
    WLC_CHECK(textureTrace.shutdownCalls == 1);
    WLC_CHECK(textureTrace.platformDestroyCalls == 1);
    WLC_CHECK(wlc_graphics_live_texture_count() == initialLiveTextures);
    WLC_CHECK(wlc_graphics_active_session_count() == 0);

    // Pooled render-target bytes participate in the same 128 MiB session budget.
    Trace budgetTrace;
    const WlcSessionId budgetSession = attach(&budgetTrace);
    WLC_CHECK(budgetSession != 0);
    budgetTrace.failCreateRenderTarget = true;
    WLC_CHECK(wlc_graphics_render_target_create(budgetSession, 64, 64) == 0);
    WLC_CHECK(wlc_graphics_texture_count(budgetSession) == 0);
    budgetTrace.failCreateRenderTarget = false;

    WlcTextureId pooledA = wlc_graphics_render_target_create(budgetSession, 2048, 2048);
    WlcTextureId pooledB = wlc_graphics_render_target_create(budgetSession, 2048, 2048);
    WLC_CHECK(pooledA != 0 && pooledB != 0);
    WLC_CHECK(wlc_graphics_texture_delete(budgetSession, pooledA));
    WLC_CHECK(wlc_graphics_texture_delete(budgetSession, pooledB));
    WLC_CHECK(budgetTrace.renderTargetDestroyCalls == 0);

    // The pool byte cap is 32 MiB even when the four-entry cap is not reached.
    WlcTextureId overPoolBudget = wlc_graphics_render_target_create(
            budgetSession, 1024, 4096);
    WLC_CHECK(overPoolBudget != 0);
    const uint32_t createsBeforePoolByteCap = budgetTrace.renderTargetCreateCalls;
    WLC_CHECK(wlc_graphics_texture_delete(budgetSession, overPoolBudget));
    WLC_CHECK(budgetTrace.renderTargetDestroyCalls == 1);
    WlcTextureId sameSizeAfterPoolByteCap = wlc_graphics_render_target_create(
            budgetSession, 1024, 4096);
    WLC_CHECK(sameSizeAfterPoolByteCap != 0);
    WLC_CHECK(budgetTrace.renderTargetCreateCalls == createsBeforePoolByteCap + 1);
    WLC_CHECK(wlc_graphics_texture_delete(budgetSession, sameSizeAfterPoolByteCap));
    WLC_CHECK(budgetTrace.renderTargetDestroyCalls == 2);

    WlcTextureId active64 = wlc_graphics_render_target_create(budgetSession, 4096, 4096);
    WLC_CHECK(active64 != 0);
    WlcTextureId active32 = wlc_graphics_render_target_create(budgetSession, 2048, 4096);
    WLC_CHECK(active32 != 0);
    const uint32_t createsAtBudgetLimit = budgetTrace.renderTargetCreateCalls;
    WLC_CHECK(wlc_graphics_render_target_create(budgetSession, 1, 1) == 0);
    WLC_CHECK(budgetTrace.renderTargetCreateCalls == createsAtBudgetLimit);

    WLC_CHECK(wlc_graphics_texture_delete(budgetSession, active64));
    WLC_CHECK(wlc_graphics_texture_delete(budgetSession, active32));
    WLC_CHECK(wlc_graphics_texture_count(budgetSession) == 0);
    WLC_CHECK(wlc_graphics_live_texture_count() == initialLiveTextures);
    WLC_CHECK(wlc_graphics_internal_detach_platform(budgetSession));
    WLC_CHECK(budgetTrace.shutdownCalls == 1);
    WLC_CHECK(budgetTrace.platformDestroyCalls == 1);
    WLC_CHECK(wlc_graphics_active_session_count() == 0);

    gTrace = nullptr;
    return 0;
}
