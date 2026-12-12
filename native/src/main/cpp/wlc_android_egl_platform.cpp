#include "wlc_android_egl_platform.h"

#include "wlc_egl_backend.h"

#include <cstdio>
#include <new>

namespace {

bool makeCurrent(void* context) {
    return wlc_egl_backend_make_current(static_cast<WlcEglBackend*>(context));
}

bool swapBuffers(void* context) {
    return wlc_egl_backend_swap_buffers(static_cast<WlcEglBackend*>(context));
}

int32_t surfaceWidth(void* context) {
    return wlc_egl_backend_width(static_cast<WlcEglBackend*>(context));
}

int32_t surfaceHeight(void* context) {
    return wlc_egl_backend_height(static_cast<WlcEglBackend*>(context));
}

uint32_t takePlatformError(void* context, uint32_t* failureKind) {
    return static_cast<uint32_t>(wlc_egl_backend_take_error(
            static_cast<WlcEglBackend*>(context), failureKind));
}

bool getPlatformDiagnostics(void* context, char* output, uint32_t capacity) {
    return wlc_egl_backend_get_diagnostics(static_cast<WlcEglBackend*>(context), output, capacity);
}

void destroyPlatform(void* context) {
    auto* backend = static_cast<WlcEglBackend*>(context);
    if (backend == nullptr) return;
    wlc_egl_backend_destroy(backend);
    delete backend;
}

void writeError(char* output, uint32_t capacity, const char* message) {
    if (output != nullptr && capacity > 0) {
        std::snprintf(output, capacity, "%s", message);
    }
}

}  // namespace

bool wlc_android_egl_platform_create(ANativeWindow* window,
                                     WlcGraphicsPlatform* output,
                                     char* error,
                                     uint32_t error_capacity,
                                     int32_t requested_gles_version) {
    if (output == nullptr) {
        writeError(error, error_capacity, "Android EGL platform output is null");
        return false;
    }
    *output = {};
    if (window == nullptr) {
        writeError(error, error_capacity, "Android EGL platform received a null window");
        return false;
    }

    auto* backend = new (std::nothrow) WlcEglBackend();
    if (backend == nullptr) {
        writeError(error, error_capacity, "Unable to allocate EGL platform backend");
        return false;
    }

    if (!wlc_egl_backend_initialize(backend, window, error, error_capacity,
                                       requested_gles_version)) {
        delete backend;
        return false;
    }

    *output = {
        backend,
        makeCurrent,
        swapBuffers,
        surfaceWidth,
        surfaceHeight,
        takePlatformError,
        destroyPlatform,
        getPlatformDiagnostics
    };
    return true;
}
