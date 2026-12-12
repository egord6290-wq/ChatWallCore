#include "wlc_egl_backend.h"
#include "wlc_graphics_internal.h"

#include <cstdio>
#include <cstring>

namespace {

constexpr EGLint kEglEs3Bit = 0x0040;
constexpr EGLint kEglContextMinorVersionKhr = 0x30FB;

bool hasExtension(const char* extensions, const char* name) {
    if (extensions == nullptr || name == nullptr || *name == '\0') return false;
    const size_t length = std::strlen(name);
    const char* current = extensions;
    while ((current = std::strstr(current, name)) != nullptr) {
        const bool left = current == extensions || current[-1] == ' ';
        const bool right = current[length] == '\0' || current[length] == ' ';
        if (left && right) return true;
        current += length;
    }
    return false;
}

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

}  // namespace

bool wlc_egl_backend_initialize(WlcEglBackend* backend,
                                ANativeWindow* window,
                                char* error,
                                uint32_t error_capacity,
                                int32_t requested_gles_version) {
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

    if (requested_gles_version != 0 && requested_gles_version != 2) {
        return fail(backend, error, error_capacity,
                    "Unsupported requested GLES client version");
    }

    EGLConfig config = nullptr;
    EGLint config_count = 0;
    const EGLint es2_context_attributes[] = {
        EGL_CONTEXT_CLIENT_VERSION, 2,
        EGL_NONE
    };

    if (requested_gles_version == 2) {
        // Diagnostic-only path: select an ES2-capable config and create an
        // ES2 context directly. Never silently fall back to ES3 here.
        if (eglChooseConfig(backend->display, es2_attributes, &config, 1,
                            &config_count) != EGL_TRUE || config_count == 0) {
            return fail(backend, error, error_capacity,
                        "No compatible EGL config for forced ES2");
        }
        backend->context = eglCreateContext(
            backend->display, config, EGL_NO_CONTEXT, es2_context_attributes);
        if (backend->context == EGL_NO_CONTEXT) {
            return fail(backend, error, error_capacity,
                        "eglCreateContext failed for forced ES2");
        }
    } else {
        const bool has_es3_config =
            eglChooseConfig(backend->display, es3_attributes, &config, 1,
                            &config_count) == EGL_TRUE && config_count > 0;

        if (has_es3_config) {
            const EGLint es3_context_attributes[] = {
                EGL_CONTEXT_CLIENT_VERSION, 3,
                EGL_NONE
            };
            backend->context = eglCreateContext(
                backend->display, config, EGL_NO_CONTEXT, es3_context_attributes);
        }

        if (backend->context == EGL_NO_CONTEXT) {
            // A failed ES3 probe must not leak its EGL error into the ES2 path.
            while (eglGetError() != EGL_SUCCESS) {
            }
            config = nullptr;
            config_count = 0;
            if (eglChooseConfig(backend->display, es2_attributes, &config, 1,
                                &config_count) != EGL_TRUE || config_count == 0) {
                return fail(backend, error, error_capacity,
                            "No compatible EGL config for ES2/ES3");
            }
            backend->context = eglCreateContext(
                backend->display, config, EGL_NO_CONTEXT, es2_context_attributes);
            if (backend->context == EGL_NO_CONTEXT) {
                return fail(backend, error, error_capacity,
                            "eglCreateContext failed for ES2");
            }
        }
    }

    backend->config = config;
    backend->requested_gles_version = requested_gles_version;
    backend->window_width_before_geometry = ANativeWindow_getWidth(backend->window);
    backend->window_height_before_geometry = ANativeWindow_getHeight(backend->window);
    backend->window_format_before_geometry = ANativeWindow_getFormat(backend->window);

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

    backend->window_width_after_geometry = ANativeWindow_getWidth(backend->window);
    backend->window_height_after_geometry = ANativeWindow_getHeight(backend->window);
    backend->window_format_after_geometry = ANativeWindow_getFormat(backend->window);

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

bool wlc_egl_backend_get_diagnostics(const WlcEglBackend* backend,
                                     char* output, uint32_t capacity) {
    if (backend == nullptr || output == nullptr || capacity == 0
            || backend->display == EGL_NO_DISPLAY
            || backend->context == EGL_NO_CONTEXT || backend->config == nullptr) return false;

    EGLint clientVersion = -1;
    EGLint queryError = EGL_SUCCESS;
    if (eglQueryContext(backend->display, backend->context,
                        EGL_CONTEXT_CLIENT_VERSION, &clientVersion) != EGL_TRUE) {
        queryError = eglGetError();
    }
    EGLint configId = -1, renderableType = -1, nativeVisualId = -1;
    const bool configIdOk = eglGetConfigAttrib(backend->display, backend->config,
            EGL_CONFIG_ID, &configId) == EGL_TRUE;
    const bool renderableOk = eglGetConfigAttrib(backend->display, backend->config,
            EGL_RENDERABLE_TYPE, &renderableType) == EGL_TRUE;
    const bool visualOk = eglGetConfigAttrib(backend->display, backend->config,
            EGL_NATIVE_VISUAL_ID, &nativeVisualId) == EGL_TRUE;
    const char* vendor = eglQueryString(backend->display, EGL_VENDOR);
    const char* eglVersion = eglQueryString(backend->display, EGL_VERSION);
    const char* extensions = eglQueryString(backend->display, EGL_EXTENSIONS);
    EGLint clientMinor = -1;
    if (hasExtension(extensions, "EGL_KHR_create_context")) {
        eglQueryContext(backend->display, backend->context,
                kEglContextMinorVersionKhr, &clientMinor);
        (void)eglGetError();
    }
    const bool currentDisplayMatches = eglGetCurrentDisplay() == backend->display;
    const bool currentContextMatches = eglGetCurrentContext() == backend->context;
    const bool drawSurfaceMatches = eglGetCurrentSurface(EGL_DRAW) == backend->surface;
    const bool readSurfaceMatches = eglGetCurrentSurface(EGL_READ) == backend->surface;
    std::snprintf(output, capacity,
            "EGL_REQUESTED_CLIENT_VERSION=%d; EGL_CONTEXT_CLIENT_VERSION=%d; "
            "EGL_QUERY_ERROR=0x%04x; EGL_CONTEXT_MINOR_VERSION_KHR=%d; "
            "EGL_CURRENT_DISPLAY_MATCH=%s; EGL_CURRENT_CONTEXT_MATCH=%s; "
            "EGL_DRAW_SURFACE_MATCH=%s; EGL_READ_SURFACE_MATCH=%s; "
            "EGL_VENDOR=%s; EGL_VERSION=%s; "
            "EGL_CONFIG_ID=%d(%s); EGL_RENDERABLE_TYPE=0x%x(%s); "
            "EGL_NATIVE_VISUAL_ID=%d(%s); "
            "WINDOW_BEFORE_GEOMETRY=%dx%d format=%d; "
            "WINDOW_AFTER_GEOMETRY=%dx%d format=%d; "
            "EGL_KHR_create_context=%s; EGL_EXTENSIONS=%s",
            backend->requested_gles_version, clientVersion,
            static_cast<unsigned int>(queryError), clientMinor,
            currentDisplayMatches ? "true" : "false",
            currentContextMatches ? "true" : "false",
            drawSurfaceMatches ? "true" : "false",
            readSurfaceMatches ? "true" : "false",
            vendor == nullptr ? "unavailable" : vendor,
            eglVersion == nullptr ? "unavailable" : eglVersion,
            configId, configIdOk ? "ok" : "query_failed",
            static_cast<unsigned int>(renderableType), renderableOk ? "ok" : "query_failed",
            nativeVisualId, visualOk ? "ok" : "query_failed",
            backend->window_width_before_geometry, backend->window_height_before_geometry,
            backend->window_format_before_geometry, backend->window_width_after_geometry,
            backend->window_height_after_geometry, backend->window_format_after_geometry,
            hasExtension(extensions, "EGL_KHR_create_context") ? "present" : "absent",
            extensions == nullptr ? "unavailable" : extensions);
    return true;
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
