#include "wlc_graphics_android.h"
#include "wlc_graphics_internal.h"
#include "wlc_android_egl_platform.h"
#include "wlc_gles_renderer_factory.h"

#include <android/log.h>

namespace {

void androidLogError(const char* message) {
    __android_log_print(ANDROID_LOG_ERROR, "ChatWallNative", "%s",
                        message == nullptr ? "" : message);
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

    WlcGraphicsPlatform platform{};
    char error[192] = {};
    if (!wlc_android_egl_platform_create(
            window, &platform, error, sizeof(error))) {
        const char* message = error[0] == '\\0'
                ? "Android EGL platform initialization failed" : error;
        androidLogError(message);
        wlc_graphics_internal_set_last_error(message);
        return 0;
    }

    // attach_platform takes ownership of the platform context on every path.
    return wlc_graphics_internal_attach_platform(
            &platform, wlc_gles_renderer_create);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_detach_surface(
        WlcSessionId session_id) {
    return wlc_graphics_internal_detach_platform(session_id);
}
