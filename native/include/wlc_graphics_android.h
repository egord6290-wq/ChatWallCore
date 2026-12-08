#ifndef CHATWALL_WLC_GRAPHICS_ANDROID_H
#define CHATWALL_WLC_GRAPHICS_ANDROID_H

#include "wlc_graphics.h"

#include <android/native_window.h>

#ifdef __cplusplus
extern "C" {
#endif

/**
 * Android EGL window adapter.
 *
 * The function acquires its own ANativeWindow reference. The caller retains
 * ownership of the supplied reference and may release it after this call.
 * Returns zero on failure. The calling thread owns the resulting EGL session.
 */
WLC_GRAPHICS_API WlcSessionId wlc_graphics_attach_window(ANativeWindow* window);

/**
 * Destroys an EGL session created by wlc_graphics_attach_window and releases
 * its acquired ANativeWindow reference. Must run on the attaching thread.
 */
WLC_GRAPHICS_API bool wlc_graphics_detach_surface(WlcSessionId session_id);

#ifdef __cplusplus
}  // extern "C"
#endif

#endif  // CHATWALL_WLC_GRAPHICS_ANDROID_H
