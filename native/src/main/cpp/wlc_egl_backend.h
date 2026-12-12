#ifndef CHATWALL_WLC_EGL_BACKEND_H
#define CHATWALL_WLC_EGL_BACKEND_H

#include <EGL/egl.h>
#include <android/native_window.h>

#include <cstdint>

struct WlcEglBackend {
    ANativeWindow* window = nullptr;
    EGLDisplay display = EGL_NO_DISPLAY;
    EGLContext context = EGL_NO_CONTEXT;
    EGLSurface surface = EGL_NO_SURFACE;
    bool initialized = false;
    uint32_t last_error = 0;
    uint32_t failure_kind = 0;
    EGLConfig config = nullptr;
    int32_t requested_gles_version = 0;
    int32_t window_width_before_geometry = 0;
    int32_t window_height_before_geometry = 0;
    int32_t window_format_before_geometry = 0;
    int32_t window_width_after_geometry = 0;
    int32_t window_height_after_geometry = 0;
    int32_t window_format_after_geometry = 0;
};

// requested_gles_version: 0=automatic (ES3 then ES2 fallback), 2=force ES2.
bool wlc_egl_backend_initialize(WlcEglBackend* backend,
                                ANativeWindow* window,
                                char* error,
                                uint32_t error_capacity,
                                int32_t requested_gles_version = 0);
void wlc_egl_backend_destroy(WlcEglBackend* backend);
bool wlc_egl_backend_make_current(WlcEglBackend* backend);
bool wlc_egl_backend_swap_buffers(WlcEglBackend* backend);
int32_t wlc_egl_backend_width(const WlcEglBackend* backend);
int32_t wlc_egl_backend_height(const WlcEglBackend* backend);
bool wlc_egl_backend_get_diagnostics(const WlcEglBackend* backend,
                                     char* output, uint32_t capacity);
EGLint wlc_egl_backend_take_error(WlcEglBackend* backend,
                                  uint32_t* failure_kind);

#endif  // CHATWALL_WLC_EGL_BACKEND_H
