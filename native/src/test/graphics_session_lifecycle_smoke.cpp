#include "wlc_graphics_internal.h"
#include "wlc_renderer_backend.h"

#include <algorithm>
#include <cstdint>
#include <new>
#include <string>
#include <thread>
#include <vector>

#define WLC_CHECK(condition) do { if (!(condition)) return __LINE__; } while (false)

namespace {

struct Trace {
    std::vector<std::string> events;
    bool makeCurrentSucceeds = true;
    bool rendererInitializeSucceeds = true;
    bool factoryReturnsNull = false;
    uint32_t makeCurrentCalls = 0;
    uint32_t failMakeCurrentOnCall = 0;
    uint32_t failureKind = WLC_GRAPHICS_PLATFORM_FAILURE_NONE;
    uint32_t platformDestroyCount = 0;
    uint32_t rendererShutdownCount = 0;
    uint32_t rendererDestructorCount = 0;
};

Trace* gTrace = nullptr;

void record(const char* event) {
    if (gTrace != nullptr) gTrace->events.emplace_back(event);
}

bool platformMakeCurrent(void*) {
    record("make_current");
    if (gTrace == nullptr || !gTrace->makeCurrentSucceeds) return false;
    ++gTrace->makeCurrentCalls;
    return gTrace->failMakeCurrentOnCall == 0
            || gTrace->makeCurrentCalls != gTrace->failMakeCurrentOnCall;
}

bool platformSwapBuffers(void*) { return true; }
int32_t platformWidth(void*) { return 320; }
int32_t platformHeight(void*) { return 240; }
uint32_t platformTakeError(void*, uint32_t* failureKind) {
    if (failureKind != nullptr && gTrace != nullptr) *failureKind = gTrace->failureKind;
    return 0x1234;
}

void platformDestroy(void*) {
    record("platform_destroy");
    if (gTrace != nullptr) ++gTrace->platformDestroyCount;
}

void ignoreLog(const char*) {}

class FakeRendererBackend final : public WlcRendererBackend {
public:
    explicit FakeRendererBackend(Trace* trace) : trace_(trace) {}
    ~FakeRendererBackend() override {
        record("backend_destructor");
        if (trace_ != nullptr) ++trace_->rendererDestructorCount;
    }

    bool initialize(const WlcRendererBackendContext&) override {
        record("renderer_initialize");
        return trace_ != nullptr && trace_->rendererInitializeSucceeds;
    }
    void shutdown() noexcept override {
        record("renderer_shutdown");
        if (trace_ != nullptr) ++trace_->rendererShutdownCount;
    }
    bool supportsPixelFormat(WlcPixelFormat) const noexcept override { return false; }
    bool createTextures(uint32_t, WlcBackendTextureHandle*,
                        const WlcTextureSampling&) override { return false; }
    bool destroyTextures(const WlcBackendTextureHandle*, uint32_t) override { return false; }
    bool uploadTexture(WlcBackendTextureHandle, const uint8_t*, uint32_t, uint32_t,
                       WlcPixelFormat, bool, double*) override { return false; }
    bool setTextureSampling(WlcBackendTextureHandle,
                            const WlcTextureSampling&) override { return false; }
    bool drawTexture(WlcBackendTextureHandle, const WlcTextureSampling&,
                     int32_t, int32_t) override { return false; }
    bool uploadPreviewRgba(const uint8_t*, uint32_t, uint32_t, bool) override { return false; }
    bool drawPreview(int32_t, int32_t) override { return false; }
    bool createRenderTarget(uint32_t, uint32_t, WlcRendererTarget*) override { return false; }
    bool destroyRenderTarget(const WlcRendererTarget&) override { return false; }
    bool beginRenderTarget(WlcBackendFramebufferHandle, uint32_t, uint32_t,
                           float, float, float, float) override { return false; }
    bool restoreRenderTarget(WlcBackendFramebufferHandle, int32_t, int32_t) override {
        return false;
    }
    bool clearSurface(int32_t, int32_t, float, float, float, float) override {
        return false;
    }
    bool beginFrame(int32_t, int32_t, float, float, float, float) override {
        return false;
    }
    void preparePresent() noexcept override {}
    void finishPresent() noexcept override {}
    bool prepareBlur() override { return false; }
    void releaseBlurResources() noexcept override { record("blur_release"); }
    bool prepareBlurScratch(uint32_t, uint32_t) override { return false; }
    bool blurTexture(WlcBackendTextureHandle, uint32_t, uint32_t, int32_t,
                     int32_t, int32_t, WlcRendererBlurTimings*) override {
        return false;
    }
    bool drawCompositorPacket(const WlcCompositorDrawPacket&,
                              const WlcCompositorDrawResources&) override {
        return false;
    }

private:
    Trace* trace_;
};

WlcRendererBackend* rendererFactory() noexcept {
    record("renderer_factory");
    if (gTrace == nullptr || gTrace->factoryReturnsNull) return nullptr;
    return new (std::nothrow) FakeRendererBackend(gTrace);
}

WlcGraphicsPlatform makePlatform(Trace* trace) {
    return {
        trace,
        platformMakeCurrent,
        platformSwapBuffers,
        platformWidth,
        platformHeight,
        platformTakeError,
        platformDestroy,
        nullptr
    };
}

bool hasEvent(const Trace& trace, const char* event) {
    return std::find(trace.events.begin(), trace.events.end(), event)
            != trace.events.end();
}

}  // namespace

int main() {
    wlc_graphics_internal_set_logger(ignoreLog);

    // Successful attach/detach, thread affinity and strict teardown ordering.
    Trace success;
    gTrace = &success;
    WlcGraphicsPlatform platform = makePlatform(&success);
    const WlcSessionId session = wlc_graphics_internal_attach_platform(
            &platform, rendererFactory);
    WLC_CHECK(session != 0);
    WLC_CHECK(wlc_graphics_active_session_count() == 1);
    WLC_CHECK(success.events.size() == 3);
    WLC_CHECK(success.events[0] == "make_current");
    WLC_CHECK(success.events[1] == "renderer_factory");
    WLC_CHECK(success.events[2] == "renderer_initialize");

    bool wrongThreadDetach = true;
    std::thread wrongThread([&]() {
        wrongThreadDetach = wlc_graphics_internal_detach_platform(session);
    });
    wrongThread.join();
    WLC_CHECK(!wrongThreadDetach);
    WLC_CHECK(wlc_graphics_active_session_count() == 1);
    WLC_CHECK(success.platformDestroyCount == 0);

    WLC_CHECK(wlc_graphics_internal_detach_platform(session));
    WLC_CHECK(wlc_graphics_active_session_count() == 0);
    WLC_CHECK(success.platformDestroyCount == 1);
    WLC_CHECK(success.rendererShutdownCount == 1);
    WLC_CHECK(success.rendererDestructorCount == 1);
    WLC_CHECK(success.events.size() == 8);
    WLC_CHECK(success.events[3] == "make_current");
    WLC_CHECK(success.events[4] == "blur_release");
    WLC_CHECK(success.events[5] == "renderer_shutdown");
    WLC_CHECK(success.events[6] == "backend_destructor");
    WLC_CHECK(success.events[7] == "platform_destroy");

    // If the context is lost before detach, no graphics cleanup is attempted;
    // the backend destructor remains safe and the platform is still destroyed.
    Trace contextLost;
    contextLost.failMakeCurrentOnCall = 2;
    contextLost.failureKind = WLC_GRAPHICS_PLATFORM_FAILURE_CONTEXT_LOST;
    gTrace = &contextLost;
    platform = makePlatform(&contextLost);
    const WlcSessionId contextLostSession = wlc_graphics_internal_attach_platform(
            &platform, rendererFactory);
    WLC_CHECK(contextLostSession != 0);
    WLC_CHECK(wlc_graphics_internal_detach_platform(contextLostSession));
    WLC_CHECK(contextLost.rendererShutdownCount == 0);
    WLC_CHECK(contextLost.rendererDestructorCount == 1);
    WLC_CHECK(contextLost.platformDestroyCount == 1);
    WLC_CHECK(contextLost.events.size() == 6);
    WLC_CHECK(contextLost.events[3] == "make_current");
    WLC_CHECK(contextLost.events[4] == "backend_destructor");
    WLC_CHECK(contextLost.events[5] == "platform_destroy");

    // An incomplete platform is rejected before the renderer factory is called.
    Trace incomplete;
    gTrace = &incomplete;
    platform = makePlatform(&incomplete);
    platform.swap_buffers = nullptr;
    WLC_CHECK(wlc_graphics_internal_attach_platform(&platform, rendererFactory) == 0);
    WLC_CHECK(!hasEvent(incomplete, "renderer_factory"));
    WLC_CHECK(incomplete.platformDestroyCount == 1);
    WLC_CHECK(incomplete.rendererDestructorCount == 0);

    // A platform that cannot make its context current never creates a renderer.
    Trace noCurrent;
    noCurrent.makeCurrentSucceeds = false;
    gTrace = &noCurrent;
    platform = makePlatform(&noCurrent);
    WLC_CHECK(wlc_graphics_internal_attach_platform(&platform, rendererFactory) == 0);
    WLC_CHECK(!hasEvent(noCurrent, "renderer_factory"));
    WLC_CHECK(noCurrent.platformDestroyCount == 1);

    // Renderer factory failure still returns platform ownership exactly once.
    Trace noRenderer;
    noRenderer.factoryReturnsNull = true;
    gTrace = &noRenderer;
    platform = makePlatform(&noRenderer);
    WLC_CHECK(wlc_graphics_internal_attach_platform(&platform, rendererFactory) == 0);
    WLC_CHECK(noRenderer.platformDestroyCount == 1);
    WLC_CHECK(noRenderer.rendererShutdownCount == 0);

    // Failed renderer initialization is cleaned up while the context is current.
    Trace initFailure;
    initFailure.rendererInitializeSucceeds = false;
    gTrace = &initFailure;
    platform = makePlatform(&initFailure);
    WLC_CHECK(wlc_graphics_internal_attach_platform(&platform, rendererFactory) == 0);
    WLC_CHECK(initFailure.platformDestroyCount == 1);
    WLC_CHECK(initFailure.rendererShutdownCount == 1);
    WLC_CHECK(initFailure.rendererDestructorCount == 1);
    WLC_CHECK(initFailure.events.size() == 8);
    WLC_CHECK(initFailure.events[0] == "make_current");
    WLC_CHECK(initFailure.events[1] == "renderer_factory");
    WLC_CHECK(initFailure.events[2] == "renderer_initialize");
    WLC_CHECK(initFailure.events[3] == "make_current");
    WLC_CHECK(initFailure.events[4] == "blur_release");
    WLC_CHECK(initFailure.events[5] == "renderer_shutdown");
    WLC_CHECK(initFailure.events[6] == "backend_destructor");
    WLC_CHECK(initFailure.events[7] == "platform_destroy");

    WLC_CHECK(wlc_graphics_active_session_count() == 0);
    gTrace = nullptr;
    return 0;
}
