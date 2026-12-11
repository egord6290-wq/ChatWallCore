#include "wlc_android_egl_platform.h"
#include "wlc_graphics_internal.h"
#include "wlc_renderer_backend.h"
#include "EGL/egl.h"

#include <algorithm>
#include <cstdint>
#include <new>
#include <string>
#include <vector>

#define CHECK(condition) do { if (!(condition)) return __LINE__; } while (false)

namespace {
struct Trace {
    std::vector<std::string> events;
    bool displayAvailable = true;
    bool initializeSucceeds = true;
    bool es3ConfigAvailable = true;
    bool es2ConfigAvailable = true;
    bool es3ContextSucceeds = true;
    EGLint es3ContextError = EGL_BAD_CONTEXT;
    bool es2ContextSucceeds = true;
    bool visualSucceeds = true;
    bool geometrySucceeds = true;
    bool surfaceSucceeds = true;
    bool makeCurrentSucceeds = true;
    bool swapSucceeds = true;
    EGLint error = EGL_SUCCESS;
    int es3ContextRequests = 0;
    int es2ContextRequests = 0;
    int surfaceDestroyCount = 0;
    int contextDestroyCount = 0;
    int terminateCount = 0;
    int windowAcquireCount = 0;
    int windowReleaseCount = 0;
    int rendererInitializeCount = 0;
    int rendererShutdownCount = 0;
    int rendererDestructorCount = 0;
} *g = nullptr;

void record(const char* event) { if (g) g->events.emplace_back(event); }
void logIgnore(const char*) {}

class FakeRenderer final : public WlcRendererBackend {
public:
    ~FakeRenderer() override { record("renderer_destructor"); ++g->rendererDestructorCount; }
    bool initialize(const WlcRendererBackendContext&) override {
        record("renderer_initialize"); ++g->rendererInitializeCount; return true;
    }
    void shutdown() noexcept override {
        record("renderer_shutdown"); ++g->rendererShutdownCount;
    }
    bool supportsPixelFormat(WlcPixelFormat) const noexcept override { return false; }
    bool createTextures(uint32_t, WlcBackendTextureHandle*, const WlcTextureSampling&) override { return false; }
    bool destroyTextures(const WlcBackendTextureHandle*, uint32_t) override { return false; }
    bool uploadTexture(WlcBackendTextureHandle, const uint8_t*, uint32_t, uint32_t,
                       WlcPixelFormat, bool, double*) override { return false; }
    bool setTextureSampling(WlcBackendTextureHandle, const WlcTextureSampling&) override { return false; }
    bool drawTexture(WlcBackendTextureHandle, const WlcTextureSampling&, int32_t, int32_t) override { return false; }
    bool uploadPreviewRgba(const uint8_t*, uint32_t, uint32_t, bool) override { return false; }
    bool drawPreview(int32_t, int32_t) override { return false; }
    bool createRenderTarget(uint32_t, uint32_t, WlcRendererTarget*) override { return false; }
    bool destroyRenderTarget(const WlcRendererTarget&) override { return false; }
    bool beginRenderTarget(WlcBackendFramebufferHandle, uint32_t, uint32_t,
                           float, float, float, float) override { return false; }
    bool restoreRenderTarget(WlcBackendFramebufferHandle, int32_t, int32_t) override { return false; }
    bool clearSurface(int32_t, int32_t, float, float, float, float) override { return true; }
    bool beginFrame(int32_t, int32_t, float, float, float, float) override { return false; }
    void preparePresent() noexcept override {}
    void finishPresent() noexcept override {}
    bool prepareBlur() override { return false; }
    void releaseBlurResources() noexcept override { record("renderer_blur_release"); }
    bool prepareBlurScratch(uint32_t, uint32_t) override { return false; }
    bool blurTexture(WlcBackendTextureHandle, uint32_t, uint32_t, int32_t,
                     int32_t, int32_t, WlcRendererBlurTimings*) override { return false; }
    bool drawCompositorPacket(const WlcCompositorDrawPacket&,
                              const WlcCompositorDrawResources&) override { return false; }
};

WlcRendererBackend* createRenderer() noexcept {
    record("renderer_factory");
    return new (std::nothrow) FakeRenderer();
}

bool has(const char* name) {
    return std::find(g->events.begin(), g->events.end(), name) != g->events.end();
}
size_t indexOf(const char* name) {
    const auto it = std::find(g->events.begin(), g->events.end(), name);
    return it == g->events.end() ? g->events.size()
                                 : static_cast<size_t>(it - g->events.begin());
}
}

EGLDisplay eglGetDisplay(void*) {
    record("egl_get_display");
    if (!g->displayAvailable) { g->error = EGL_BAD_DISPLAY; return EGL_NO_DISPLAY; }
    return reinterpret_cast<EGLDisplay>(static_cast<uintptr_t>(1));
}
EGLBoolean eglInitialize(EGLDisplay, EGLint* major, EGLint* minor) {
    record("egl_initialize");
    if (!g->initializeSucceeds) { g->error = EGL_BAD_DISPLAY; return EGL_FALSE; }
    *major = 1; *minor = 5; return EGL_TRUE;
}
EGLBoolean eglChooseConfig(EGLDisplay, const EGLint* attrs, EGLConfig* config,
                           EGLint, EGLint* count) {
    const EGLint* p = attrs;
    EGLint renderable = 0;
    while (p && *p != EGL_NONE) {
        if (*p == EGL_RENDERABLE_TYPE) { renderable = p[1]; break; }
        p += 2;
    }
    const bool es3 = renderable == 0x0040;
    record(es3 ? "choose_es3_config" : "choose_es2_config");
    const bool available = es3 ? g->es3ConfigAvailable : g->es2ConfigAvailable;
    *count = available ? 1 : 0;
    if (available) *config = reinterpret_cast<EGLConfig>(static_cast<uintptr_t>(2));
    return EGL_TRUE;
}
EGLContext eglCreateContext(EGLDisplay, EGLConfig, EGLContext, const EGLint* attrs) {
    const EGLint version = attrs[1];
    if (version == 3) {
        record("create_es3_context"); ++g->es3ContextRequests;
        if (!g->es3ContextSucceeds) { g->error = g->es3ContextError; return EGL_NO_CONTEXT; }
        return reinterpret_cast<EGLContext>(static_cast<uintptr_t>(3));
    }
    record("create_es2_context"); ++g->es2ContextRequests;
    if (!g->es2ContextSucceeds) { g->error = EGL_BAD_CONTEXT; return EGL_NO_CONTEXT; }
    return reinterpret_cast<EGLContext>(static_cast<uintptr_t>(4));
}
EGLBoolean eglGetConfigAttrib(EGLDisplay, EGLConfig, EGLint, EGLint* value) {
    record("get_visual");
    if (!g->visualSucceeds) { g->error = EGL_BAD_DISPLAY; return EGL_FALSE; }
    *value = 42; return EGL_TRUE;
}
EGLSurface eglCreateWindowSurface(EGLDisplay, EGLConfig, void*, const EGLint*) {
    record("create_window_surface");
    if (!g->surfaceSucceeds) { g->error = EGL_BAD_SURFACE; return EGL_NO_SURFACE; }
    return reinterpret_cast<EGLSurface>(static_cast<uintptr_t>(5));
}
EGLBoolean eglMakeCurrent(EGLDisplay, EGLSurface, EGLSurface, EGLContext context) {
    record(context == EGL_NO_CONTEXT ? "egl_unbind" : "egl_make_current");
    if (context == EGL_NO_CONTEXT) return EGL_TRUE;
    if (!g->makeCurrentSucceeds) { if (g->error == EGL_SUCCESS) g->error = EGL_BAD_CONTEXT; return EGL_FALSE; }
    return EGL_TRUE;
}
EGLBoolean eglSwapBuffers(EGLDisplay, EGLSurface) {
    record("egl_swap");
    if (!g->swapSucceeds) { g->error = EGL_BAD_SURFACE; return EGL_FALSE; }
    return EGL_TRUE;
}
EGLBoolean eglDestroySurface(EGLDisplay, EGLSurface) {
    record("destroy_surface"); ++g->surfaceDestroyCount; return EGL_TRUE;
}
EGLBoolean eglDestroyContext(EGLDisplay, EGLContext) {
    record("destroy_context"); ++g->contextDestroyCount; return EGL_TRUE;
}
EGLBoolean eglTerminate(EGLDisplay) {
    record("terminate_display"); ++g->terminateCount; return EGL_TRUE;
}
EGLint eglGetError() { const EGLint e = g->error; g->error = EGL_SUCCESS; return e; }

void ANativeWindow_acquire(ANativeWindow* w) {
    ++w->references; ++g->windowAcquireCount; record("window_acquire");
}
void ANativeWindow_release(ANativeWindow* w) {
    --w->references; ++g->windowReleaseCount; record("window_release");
}
int ANativeWindow_setBuffersGeometry(ANativeWindow*, int32_t, int32_t, int32_t) {
    record("set_buffers_geometry"); return g->geometrySucceeds ? 0 : -1;
}
int32_t ANativeWindow_getWidth(ANativeWindow* w) { return w->width; }
int32_t ANativeWindow_getHeight(ANativeWindow* w) { return w->height; }

int main() {
    wlc_graphics_internal_set_logger(logIgnore);

    // Full production Android/EGL platform adapter -> Graphics Core -> renderer lifecycle.
    Trace success;
    g = &success;
    ANativeWindow window{640, 480, 1};
    WlcGraphicsPlatform platform{};
    char error[256]{};
    CHECK(wlc_android_egl_platform_create(&window, &platform, error, sizeof(error)));
    CHECK(window.references == 2 && success.windowAcquireCount == 1);
    CHECK(platform.width(platform.context) == 640 && platform.height(platform.context) == 480);
    CHECK(platform.swap_buffers(platform.context));
    CHECK(has("egl_swap"));
    CHECK(platform.make_current(platform.context));
    CHECK(success.es3ContextRequests == 1 && success.es2ContextRequests == 0);

    const WlcSessionId session = wlc_graphics_internal_attach_platform(&platform, createRenderer);
    CHECK(session != 0 && success.rendererInitializeCount == 1);
    CHECK(indexOf("egl_make_current") < indexOf("renderer_factory"));
    CHECK(indexOf("renderer_factory") < indexOf("renderer_initialize"));
    CHECK(wlc_graphics_internal_detach_platform(session));
    CHECK(wlc_graphics_active_session_count() == 0);
    CHECK(success.rendererShutdownCount == 1 && success.rendererDestructorCount == 1);
    CHECK(indexOf("renderer_shutdown") < indexOf("renderer_destructor"));
    CHECK(indexOf("renderer_destructor") < indexOf("destroy_surface"));
    CHECK(indexOf("destroy_surface") < indexOf("destroy_context"));
    CHECK(indexOf("destroy_context") < indexOf("terminate_display"));
    CHECK(indexOf("terminate_display") < indexOf("window_release"));
    CHECK(window.references == 1 && success.windowReleaseCount == 1);

    // ES3 context failure is drained and falls back to a real ES2 config/context.
    Trace fallback;
    g = &fallback;
    fallback.es3ContextSucceeds = false;
    ANativeWindow fallbackWindow{320, 240, 1};
    WlcGraphicsPlatform fallbackPlatform{};
    CHECK(wlc_android_egl_platform_create(&fallbackWindow, &fallbackPlatform,
                                           error, sizeof(error)));
    CHECK(fallback.es3ContextRequests == 1 && fallback.es2ContextRequests == 1);
    fallbackPlatform.destroy(fallbackPlatform.context);
    CHECK(fallbackWindow.references == 1 && fallback.windowReleaseCount == 1);
    CHECK(fallback.contextDestroyCount == 1 && fallback.terminateCount == 1);

    // EGL_CONTEXT_LOST during the ES3 probe is terminal: do not drain it and
    // silently continue with ES2; release the acquired display/window instead.
    Trace es3ContextLost;
    g = &es3ContextLost;
    es3ContextLost.es3ContextSucceeds = false;
    es3ContextLost.es3ContextError = EGL_CONTEXT_LOST;
    ANativeWindow contextLostWindow{320, 240, 1};
    WlcGraphicsPlatform contextLostPlatform{};
    CHECK(!wlc_android_egl_platform_create(&contextLostWindow, &contextLostPlatform,
                                            error, sizeof(error)));
    CHECK(es3ContextLost.es3ContextRequests == 1
            && es3ContextLost.es2ContextRequests == 0);
    CHECK(std::string(error).find("0x300e") != std::string::npos);
    CHECK(contextLostPlatform.context == nullptr && contextLostPlatform.destroy == nullptr);
    CHECK(contextLostWindow.references == 1
            && es3ContextLost.windowAcquireCount == 1
            && es3ContextLost.windowReleaseCount == 1);
    CHECK(es3ContextLost.contextDestroyCount == 0
            && es3ContextLost.terminateCount == 1);

    // A window-surface creation failure rolls back the acquired context/display/window.
    Trace failure;
    g = &failure;
    failure.surfaceSucceeds = false;
    ANativeWindow failedWindow{100, 100, 1};
    WlcGraphicsPlatform failedPlatform{};
    failedPlatform.context = reinterpret_cast<void*>(static_cast<uintptr_t>(99));
    CHECK(!wlc_android_egl_platform_create(&failedWindow, &failedPlatform,
                                            error, sizeof(error)));
    CHECK(failedPlatform.context == nullptr && failedPlatform.destroy == nullptr);
    CHECK(failedWindow.references == 1 && failure.windowAcquireCount == 1
            && failure.windowReleaseCount == 1);
    CHECK(failure.contextDestroyCount == 1 && failure.terminateCount == 1);
    CHECK(failure.surfaceDestroyCount == 0);

    // EGL_CONTEXT_LOST is terminal: no subsequent renderer operation is admitted,
    // and teardown skips GPU calls while still releasing EGL/window ownership.
    Trace lost;
    g = &lost;
    ANativeWindow lostWindow{640, 480, 1};
    WlcGraphicsPlatform lostPlatform{};
    CHECK(wlc_android_egl_platform_create(&lostWindow, &lostPlatform, error, sizeof(error)));
    const WlcSessionId lostSession = wlc_graphics_internal_attach_platform(&lostPlatform, createRenderer);
    CHECK(lostSession != 0);
    lost.makeCurrentSucceeds = false;
    lost.error = EGL_CONTEXT_LOST;
    CHECK(!wlc_graphics_render_clear(lostSession, 0.0f, 0.0f, 0.0f, 1.0f));
    CHECK(wlc_graphics_internal_session_state(lostSession) == WLC_GRAPHICS_SESSION_CONTEXT_LOST);
    CHECK(!wlc_graphics_render_clear(lostSession, 0.0f, 0.0f, 0.0f, 1.0f));
    CHECK(wlc_graphics_internal_detach_platform(lostSession));
    CHECK(lost.rendererShutdownCount == 0 && lost.rendererDestructorCount == 1);
    CHECK(lost.surfaceDestroyCount == 1 && lost.contextDestroyCount == 1);
    CHECK(lostWindow.references == 1 && lost.windowReleaseCount == 1);

    // Controlled host recovery cycle: inject EGL_CONTEXT_LOST through the test-only
    // EGL stub, detach the terminal session, then attach a fresh session to the same
    // still-valid Android window and verify that rendering resumes.
    Trace recovery;
    g = &recovery;
    ANativeWindow recoveryWindow{640, 480, 1};
    WlcGraphicsPlatform recoveryPlatform{};
    CHECK(wlc_android_egl_platform_create(&recoveryWindow, &recoveryPlatform,
                                           error, sizeof(error)));
    const WlcSessionId preLossSession =
            wlc_graphics_internal_attach_platform(&recoveryPlatform, createRenderer);
    CHECK(preLossSession != 0);
    CHECK(wlc_graphics_internal_session_state(preLossSession)
            == WLC_GRAPHICS_SESSION_READY);
    recovery.makeCurrentSucceeds = false;
    recovery.error = EGL_CONTEXT_LOST;
    CHECK(!wlc_graphics_render_clear(preLossSession, 0.1f, 0.2f, 0.3f, 1.0f));
    CHECK(wlc_graphics_internal_session_state(preLossSession)
            == WLC_GRAPHICS_SESSION_CONTEXT_LOST);
    CHECK(!wlc_graphics_render_clear(preLossSession, 0.1f, 0.2f, 0.3f, 1.0f));
    CHECK(wlc_graphics_internal_detach_platform(preLossSession));
    CHECK(recovery.rendererShutdownCount == 0
            && recovery.rendererDestructorCount == 1);
    CHECK(recoveryWindow.references == 1 && recovery.windowReleaseCount == 1);

    // Re-enable the fake platform only for the newly created EGL session.
    recovery.makeCurrentSucceeds = true;
    WlcGraphicsPlatform recoveredPlatform{};
    CHECK(wlc_android_egl_platform_create(&recoveryWindow, &recoveredPlatform,
                                           error, sizeof(error)));
    const WlcSessionId recoveredSession =
            wlc_graphics_internal_attach_platform(&recoveredPlatform, createRenderer);
    CHECK(recoveredSession != 0 && recoveredSession != preLossSession);
    CHECK(wlc_graphics_internal_session_state(recoveredSession)
            == WLC_GRAPHICS_SESSION_READY);
    CHECK(wlc_graphics_render_clear(recoveredSession, 0.1f, 0.2f, 0.3f, 1.0f));
    CHECK(recovery.rendererInitializeCount == 2);
    CHECK(recovery.rendererShutdownCount == 0
            && recovery.rendererDestructorCount == 1);
    CHECK(recoveryWindow.references == 2);
    CHECK(wlc_graphics_internal_detach_platform(recoveredSession));
    CHECK(wlc_graphics_active_session_count() == 0);
    CHECK(recovery.rendererShutdownCount == 1
            && recovery.rendererDestructorCount == 2);
    CHECK(recovery.surfaceDestroyCount == 2
            && recovery.contextDestroyCount == 2
            && recovery.terminateCount == 2);
    CHECK(recovery.windowAcquireCount == 2
            && recovery.windowReleaseCount == 2
            && recoveryWindow.references == 1);

    // EGL_BAD_SURFACE is classified separately and is also terminal.
    Trace surfaceLost;
    g = &surfaceLost;
    ANativeWindow surfaceLostWindow{640, 480, 1};
    WlcGraphicsPlatform surfaceLostPlatform{};
    CHECK(wlc_android_egl_platform_create(&surfaceLostWindow, &surfaceLostPlatform, error, sizeof(error)));
    const WlcSessionId surfaceLostSession = wlc_graphics_internal_attach_platform(&surfaceLostPlatform, createRenderer);
    CHECK(surfaceLostSession != 0);
    surfaceLost.swapSucceeds = false;
    surfaceLost.error = EGL_BAD_SURFACE;
    CHECK(!wlc_graphics_render_clear(surfaceLostSession, 0.0f, 0.0f, 0.0f, 1.0f));
    CHECK(wlc_graphics_internal_session_state(surfaceLostSession) == WLC_GRAPHICS_SESSION_SURFACE_LOST);
    CHECK(wlc_graphics_internal_detach_platform(surfaceLostSession));
    CHECK(surfaceLost.rendererShutdownCount == 0 && surfaceLost.rendererDestructorCount == 1);
    CHECK(surfaceLost.surfaceDestroyCount == 1 && surfaceLost.contextDestroyCount == 1);
    CHECK(surfaceLostWindow.references == 1 && surfaceLost.windowReleaseCount == 1);

    g = nullptr;
    return 0;
}
