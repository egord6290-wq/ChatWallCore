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
EGLDisplay gCurrentDisplay = EGL_NO_DISPLAY;
EGLContext gCurrentContext = EGL_NO_CONTEXT;
EGLSurface gCurrentDrawSurface = EGL_NO_SURFACE;
EGLSurface gCurrentReadSurface = EGL_NO_SURFACE;
struct Trace {
    std::vector<std::string> events;
    bool displayAvailable = true;
    bool initializeSucceeds = true;
    bool es3ConfigAvailable = true;
    bool es2ConfigAvailable = true;
    bool es3ContextSucceeds = true;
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
        if (!g->es3ContextSucceeds) { g->error = EGL_BAD_CONTEXT; return EGL_NO_CONTEXT; }
        return reinterpret_cast<EGLContext>(static_cast<uintptr_t>(3));
    }
    record("create_es2_context"); ++g->es2ContextRequests;
    if (!g->es2ContextSucceeds) { g->error = EGL_BAD_CONTEXT; return EGL_NO_CONTEXT; }
    return reinterpret_cast<EGLContext>(static_cast<uintptr_t>(4));
}
EGLBoolean eglGetConfigAttrib(EGLDisplay, EGLConfig, EGLint attribute, EGLint* value) {
    record("get_config_attribute");
    if (!g->visualSucceeds) { g->error = EGL_BAD_DISPLAY; return EGL_FALSE; }
    if (attribute == EGL_NATIVE_VISUAL_ID) *value = 42;
    else if (attribute == EGL_CONFIG_ID) *value = 7;
    else if (attribute == EGL_RENDERABLE_TYPE) *value = 0x0044;
    else *value = 8;
    return EGL_TRUE;
}
EGLSurface eglCreateWindowSurface(EGLDisplay, EGLConfig, void*, const EGLint*) {
    record("create_window_surface");
    if (!g->surfaceSucceeds) { g->error = EGL_BAD_SURFACE; return EGL_NO_SURFACE; }
    return reinterpret_cast<EGLSurface>(static_cast<uintptr_t>(5));
}
EGLBoolean eglMakeCurrent(EGLDisplay display, EGLSurface draw, EGLSurface read, EGLContext context) {
    record(context == EGL_NO_CONTEXT ? "egl_unbind" : "egl_make_current");
    if (context == EGL_NO_CONTEXT) {
        gCurrentDisplay = EGL_NO_DISPLAY; gCurrentContext = EGL_NO_CONTEXT;
        gCurrentDrawSurface = EGL_NO_SURFACE; gCurrentReadSurface = EGL_NO_SURFACE;
        return EGL_TRUE;
    }
    if (!g->makeCurrentSucceeds) { if (g->error == EGL_SUCCESS) g->error = EGL_BAD_CONTEXT; return EGL_FALSE; }
    gCurrentDisplay = display; gCurrentContext = context;
    gCurrentDrawSurface = draw; gCurrentReadSurface = read;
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
EGLBoolean eglQueryContext(EGLDisplay, EGLContext context, EGLint attribute, EGLint* value) {
    record("egl_query_context");
    if (attribute == 0x30FB /* EGL_CONTEXT_MINOR_VERSION_KHR */) { *value = 0; return EGL_TRUE; }
    if (attribute != EGL_CONTEXT_CLIENT_VERSION) { g->error = EGL_BAD_ATTRIBUTE; return EGL_FALSE; }
    *value = context == reinterpret_cast<EGLContext>(static_cast<uintptr_t>(4)) ? 2 : 3;
    return EGL_TRUE;
}
const char* eglQueryString(EGLDisplay, EGLint name) {
    record("egl_query_string");
    if (name == EGL_VENDOR) return "Mock EGL Vendor";
    if (name == EGL_VERSION) return "1.5 Mock EGL";
    if (name == EGL_EXTENSIONS) return "EGL_KHR_create_context EGL_ANDROID_native_fence_sync";
    return nullptr;
}
EGLDisplay eglGetCurrentDisplay() { return gCurrentDisplay; }
EGLContext eglGetCurrentContext() { return gCurrentContext; }
EGLSurface eglGetCurrentSurface(EGLint which) {
    return which == EGL_DRAW ? gCurrentDrawSurface : gCurrentReadSurface;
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
int32_t ANativeWindow_getFormat(ANativeWindow*) { return 42; }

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
    char diagnostics[3072]{};
    CHECK(wlc_graphics_internal_session_gl_info(session, diagnostics, sizeof(diagnostics)));
    CHECK(std::string(diagnostics).find("EGL_CONTEXT_CLIENT_VERSION=3") != std::string::npos);
    CHECK(std::string(diagnostics).find("EGL_VENDOR=Mock EGL Vendor") != std::string::npos);
    CHECK(std::string(diagnostics).find("EGL_CONFIG_ID=7(ok)") != std::string::npos);
    CHECK(std::string(diagnostics).find("EGL_CONTEXT_MINOR_VERSION_KHR=0") != std::string::npos);
    CHECK(std::string(diagnostics).find("EGL_CURRENT_CONTEXT_MATCH=true") != std::string::npos);
    CHECK(std::string(diagnostics).find("EGL_DRAW_SURFACE_MATCH=true") != std::string::npos);
    CHECK(indexOf("renderer_initialize") < indexOf("egl_query_context"));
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

    // Forced GLES2 diagnostic mode must never probe or silently create ES3.
    Trace forcedEs2;
    g = &forcedEs2;
    ANativeWindow es2Window{480, 320, 1};
    WlcGraphicsPlatform es2Platform{};
    CHECK(wlc_android_egl_platform_create(
            &es2Window, &es2Platform, error, sizeof(error), 2));
    CHECK(forcedEs2.es3ContextRequests == 0
            && forcedEs2.es2ContextRequests == 1);
    CHECK(indexOf("choose_es2_config") < indexOf("create_es2_context"));
    char es2Diagnostics[2048]{};
    CHECK(es2Platform.get_diagnostics(es2Platform.context, es2Diagnostics, sizeof(es2Diagnostics)));
    CHECK(std::string(es2Diagnostics).find("EGL_CONTEXT_CLIENT_VERSION=2") != std::string::npos);
    CHECK(std::string(es2Diagnostics).find("WINDOW_BEFORE_GEOMETRY=480x320 format=42") != std::string::npos);
    es2Platform.destroy(es2Platform.context);
    CHECK(es2Window.references == 1 && forcedEs2.windowReleaseCount == 1);
    CHECK(forcedEs2.contextDestroyCount == 1 && forcedEs2.terminateCount == 1);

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
