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

namespace {
WlcSessionId attachWindowWithGlesVersion(ANativeWindow* window,
                                         int32_t requestedGlesVersion) {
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
            window, &platform, error, sizeof(error), requestedGlesVersion)) {
        const char* message = error[0] == '\\0'
                ? "Android EGL platform initialization failed" : error;
        androidLogError(message);
        wlc_graphics_internal_set_last_error(message);
        return 0;
    }
    return wlc_graphics_internal_attach_platform(
            &platform, wlc_gles_renderer_create);
}
}  // namespace

extern "C" WLC_GRAPHICS_API WlcSessionId wlc_graphics_attach_window(
        ANativeWindow* window) {
    return attachWindowWithGlesVersion(window, 0);
}

// Private JNI diagnostic entry point. Production attach remains automatic.
extern "C" WlcSessionId wlc_graphics_attach_window_gles2_diagnostic(
        ANativeWindow* window) {
    return attachWindowWithGlesVersion(window, 2);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_detach_surface(
        WlcSessionId session_id) {
    return wlc_graphics_internal_detach_platform(session_id);
}
