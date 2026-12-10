#include "wlc_graphics_android.h"
#include "wlc_graphics_internal.h"
#include "wlc_egl_backend.h"
#include "wlc_gles_renderer_factory.h"

#include <GLES2/gl2.h>
#include <android/log.h>

#include <new>
#include <string>

namespace {

void androidLogError(const char* message) {
    __android_log_print(ANDROID_LOG_ERROR, "ChatWallNative", "%s",
                        message == nullptr ? "" : message);
}

bool makeCurrent(void* context) {
    return wlc_egl_backend_make_current(
            static_cast<WlcEglBackend*>(context));
}

bool swapBuffers(void* context) {
    return wlc_egl_backend_swap_buffers(
            static_cast<WlcEglBackend*>(context));
}

int32_t surfaceWidth(void* context) {
    return wlc_egl_backend_width(static_cast<WlcEglBackend*>(context));
}

int32_t surfaceHeight(void* context) {
    return wlc_egl_backend_height(static_cast<WlcEglBackend*>(context));
}

uint32_t lastPlatformError(void*) {
    return static_cast<uint32_t>(wlc_egl_backend_last_error());
}

void destroyPlatform(void* context) {
    WlcEglBackend* backend = static_cast<WlcEglBackend*>(context);
    if (backend == nullptr) return;
    wlc_egl_backend_destroy(backend);
    delete backend;
}

}  // namespace

extern "C" WLC_GRAPHICS_API WlcSessionId wlc_graphics_attach_window(
        ANativeWindow* window) {
    wlc_graphics_internal_set_logger(androidLogError);
    if (window == nullptr) {
        androidLogError("attach_window received null ANativeWindow");
        wlc_graphics_internal_set_last_error(
                "attach_window received null ANativeWindow");
        return 0;
    }

    WlcEglBackend* backend = new (std::nothrow) WlcEglBackend();
    if (backend == nullptr) {
        androidLogError("Unable to allocate EGL platform backend");
        wlc_graphics_internal_set_last_error(
                "Unable to allocate EGL platform backend");
        return 0;
    }

    char error[192] = {};
    if (!wlc_egl_backend_initialize(backend, window, error, sizeof(error))) {
        const char* message = error[0] == '\0'
                ? "EGL backend initialization failed" : error;
        androidLogError(message);
        wlc_graphics_internal_set_last_error(message);
        delete backend;
        return 0;
    }

    const char* glVersion = reinterpret_cast<const char*>(glGetString(GL_VERSION));
    const bool supportsEs3 = glVersion != nullptr
            && std::string(glVersion).find("OpenGL ES 3") != std::string::npos;

    const WlcGraphicsPlatform platform = {
        backend,
        makeCurrent,
        swapBuffers,
        surfaceWidth,
        surfaceHeight,
        lastPlatformError,
        destroyPlatform
    };
    return wlc_graphics_internal_attach_platform(
            &platform, supportsEs3, wlc_gles_renderer_create);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_detach_surface(
        WlcSessionId session_id) {
    return wlc_graphics_internal_detach_platform(session_id);
}
