#include "wlc_egl_backend.h"
#include "wlc_graphics_internal.h"

#include <cstdio>
#include <cstring>

namespace {

constexpr EGLint kEglEs3Bit = 0x0040;

uint32_t classifyEglFailure(EGLint error) {
    if (error == 0x300E /* EGL_CONTEXT_LOST */ || error == EGL_BAD_CONTEXT) {
        return WLC_GRAPHICS_PLATFORM_FAILURE_CONTEXT_LOST;
    }
    if (error == EGL_BAD_SURFACE || error == 0x300B /* EGL_BAD_NATIVE_WINDOW */) {
        return WLC_GRAPHICS_PLATFORM_FAILURE_SURFACE_LOST;
    }
    return error == EGL_SUCCESS ? WLC_GRAPHICS_PLATFORM_FAILURE_NONE
                                : WLC_GRAPHICS_PLATFORM_FAILURE_OTHER;
}

void writeError(WlcEglBackend* backend, char* output, uint32_t capacity,
                const char* operation) {
    const EGLint error = eglGetError();
    if (backend != nullptr) {
        backend->last_error = static_cast<uint32_t>(error);
        backend->failure_kind = classifyEglFailure(error);
    }
    if (output == nullptr || capacity == 0) return;
    std::snprintf(output, capacity, "%s (EGL error 0x%04x)",
                  operation == nullptr ? "EGL operation failed" : operation,
                  static_cast<unsigned int>(error));
}

bool fail(WlcEglBackend* backend, char* error, uint32_t capacity,
          const char* operation) {
    writeError(backend, error, capacity, operation);
    wlc_egl_backend_destroy(backend);
    return false;
}

bool failWithRecordedError(WlcEglBackend* backend, char* output, uint32_t capacity,
                           const char* operation, EGLint error) {
    if (backend != nullptr) {
        backend->last_error = static_cast<uint32_t>(error);
        backend->failure_kind = classifyEglFailure(error);
    }
    if (output != nullptr && capacity > 0) {
        std::snprintf(output, capacity, "%s (EGL error 0x%04x)",
                      operation == nullptr ? "EGL operation failed" : operation,
                      static_cast<unsigned int>(error));
    }
    wlc_egl_backend_destroy(backend);
    return false;
}

bool isTerminalEglFailure(EGLint error) {
    const uint32_t failure = classifyEglFailure(error);
    return failure == WLC_GRAPHICS_PLATFORM_FAILURE_CONTEXT_LOST
            || failure == WLC_GRAPHICS_PLATFORM_FAILURE_SURFACE_LOST;
}

}  // namespace

bool wlc_egl_backend_initialize(WlcEglBackend* backend,
                                ANativeWindow* window,
                                char* error,
                                uint32_t error_capacity) {
    if (backend == nullptr || window == nullptr) {
        if (error != nullptr && error_capacity > 0) {
            std::snprintf(error, error_capacity, "EGL backend received a null window");
        }
        return false;
    }

    *backend = WlcEglBackend{};
    ANativeWindow_acquire(window);
    backend->window = window;
    backend->display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (backend->display == EGL_NO_DISPLAY) {
        return fail(backend, error, error_capacity, "eglGetDisplay failed");
    }

    EGLint major = 0;
    EGLint minor = 0;
    if (eglInitialize(backend->display, &major, &minor) != EGL_TRUE) {
        return fail(backend, error, error_capacity, "eglInitialize failed");
    }
    backend->initialized = true;

    const EGLint es3_attributes[] = {
        EGL_SURFACE_TYPE, EGL_WINDOW_BIT,
        EGL_RENDERABLE_TYPE, kEglEs3Bit,
        EGL_RED_SIZE, 8,
        EGL_GREEN_SIZE, 8,
        EGL_BLUE_SIZE, 8,
        EGL_ALPHA_SIZE, 8,
        EGL_NONE
    };
    const EGLint es2_attributes[] = {
        EGL_SURFACE_TYPE, EGL_WINDOW_BIT,
        EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
        EGL_RED_SIZE, 8,
        EGL_GREEN_SIZE, 8,
        EGL_BLUE_SIZE, 8,
        EGL_ALPHA_SIZE, 8,
        EGL_NONE
    };

    EGLConfig config = nullptr;
    EGLint config_count = 0;
    const EGLBoolean es3_choose_succeeded =
        eglChooseConfig(backend->display, es3_attributes, &config, 1,
                        &config_count);
    const bool has_es3_config = es3_choose_succeeded == EGL_TRUE && config_count > 0;
    if (es3_choose_succeeded != EGL_TRUE) {
        const EGLint probe_error = eglGetError();
        if (isTerminalEglFailure(probe_error)) {
            return failWithRecordedError(backend, error, error_capacity,
                    "ES3 EGL config probe reported terminal failure", probe_error);
        }
    }

    if (has_es3_config) {
        const EGLint es3_context_attributes[] = {
            EGL_CONTEXT_CLIENT_VERSION, 3,
            EGL_NONE
        };
        backend->context = eglCreateContext(
            backend->display, config, EGL_NO_CONTEXT, es3_context_attributes);
    }

    if (backend->context == EGL_NO_CONTEXT) {
        // Read the failed ES3 probe once. Context/Surface loss is terminal and
        // must never be converted into an ES2 fallback attempt.
        const EGLint probe_error = eglGetError();
        if (isTerminalEglFailure(probe_error)) {
            return failWithRecordedError(backend, error, error_capacity,
                    "ES3 EGL context probe reported terminal failure", probe_error);
        }
        config = nullptr;
        config_count = 0;
        if (eglChooseConfig(backend->display, es2_attributes, &config, 1,
                            &config_count) != EGL_TRUE || config_count == 0) {
            return fail(backend, error, error_capacity,
                        "No compatible EGL config for ES2/ES3");
        }

        const EGLint es2_context_attributes[] = {
            EGL_CONTEXT_CLIENT_VERSION, 2,
            EGL_NONE
        };
        backend->context = eglCreateContext(
            backend->display, config, EGL_NO_CONTEXT, es2_context_attributes);
        if (backend->context == EGL_NO_CONTEXT) {
            return fail(backend, error, error_capacity,
                        "eglCreateContext failed for ES2");
        }
    }

    EGLint native_visual_id = 0;
    if (eglGetConfigAttrib(backend->display, config, EGL_NATIVE_VISUAL_ID,
                           &native_visual_id) != EGL_TRUE) {
        return fail(backend, error, error_capacity,
                    "eglGetConfigAttrib(EGL_NATIVE_VISUAL_ID) failed");
    }

    if (ANativeWindow_setBuffersGeometry(backend->window, 0, 0,
                                         native_visual_id) != 0) {
        if (error != nullptr && error_capacity > 0) {
            std::snprintf(error, error_capacity,
                          "ANativeWindow_setBuffersGeometry failed");
        }
        wlc_egl_backend_destroy(backend);
        return false;
    }

    backend->surface = eglCreateWindowSurface(
        backend->display, config, backend->window, nullptr);
    if (backend->surface == EGL_NO_SURFACE) {
        return fail(backend, error, error_capacity,
                    "eglCreateWindowSurface failed");
    }

    if (!wlc_egl_backend_make_current(backend)) {
        return fail(backend, error, error_capacity, "eglMakeCurrent failed");
    }
    return true;
}

void wlc_egl_backend_destroy(WlcEglBackend* backend) {
    if (backend == nullptr) return;

    if (backend->display != EGL_NO_DISPLAY && backend->initialized) {
        const bool contextUsable =
                backend->failure_kind != WLC_GRAPHICS_PLATFORM_FAILURE_CONTEXT_LOST
                && backend->failure_kind != WLC_GRAPHICS_PLATFORM_FAILURE_SURFACE_LOST;
        if (contextUsable && backend->context != EGL_NO_CONTEXT
                && backend->surface != EGL_NO_SURFACE) {
            eglMakeCurrent(backend->display, backend->surface,
                           backend->surface, backend->context);
        }
        // Unbind is an EGL lifecycle operation and remains necessary even after
        // context loss; only rebinding the lost context and issuing GL cleanup are skipped.
        eglMakeCurrent(backend->display, EGL_NO_SURFACE, EGL_NO_SURFACE,
                       EGL_NO_CONTEXT);

        if (backend->surface != EGL_NO_SURFACE) {
            eglDestroySurface(backend->display, backend->surface);
        }
        if (backend->context != EGL_NO_CONTEXT) {
            eglDestroyContext(backend->display, backend->context);
        }
        eglTerminate(backend->display);
    }

    if (backend->window != nullptr) {
        ANativeWindow_release(backend->window);
    }
    *backend = WlcEglBackend{};
}

bool wlc_egl_backend_make_current(WlcEglBackend* backend) {
    return backend != nullptr && backend->display != EGL_NO_DISPLAY
            && backend->surface != EGL_NO_SURFACE
            && backend->context != EGL_NO_CONTEXT
            && eglMakeCurrent(backend->display, backend->surface,
                              backend->surface, backend->context) == EGL_TRUE;
}

bool wlc_egl_backend_swap_buffers(WlcEglBackend* backend) {
    return backend != nullptr && backend->display != EGL_NO_DISPLAY
            && backend->surface != EGL_NO_SURFACE
            && eglSwapBuffers(backend->display, backend->surface) == EGL_TRUE;
}

int32_t wlc_egl_backend_width(const WlcEglBackend* backend) {
    return backend == nullptr || backend->window == nullptr
            ? 0 : ANativeWindow_getWidth(backend->window);
}

int32_t wlc_egl_backend_height(const WlcEglBackend* backend) {
    return backend == nullptr || backend->window == nullptr
            ? 0 : ANativeWindow_getHeight(backend->window);
}

EGLint wlc_egl_backend_take_error(WlcEglBackend* backend,
                                  uint32_t* failure_kind) {
    const EGLint error = eglGetError();
    if (backend != nullptr) {
        backend->last_error = static_cast<uint32_t>(error);
        backend->failure_kind = classifyEglFailure(error);
    }
    if (failure_kind != nullptr) {
        *failure_kind = backend == nullptr
                ? classifyEglFailure(error) : backend->failure_kind;
    }
    return error;
}
