#ifndef CHATWALL_WLC_GRAPHICS_H
#define CHATWALL_WLC_GRAPHICS_H

#include <android/native_window.h>

#include <stdbool.h>
#include <stdint.h>

#if defined(__GNUC__)
#define WLC_GRAPHICS_API __attribute__((visibility("default")))
#else
#define WLC_GRAPHICS_API
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef uint64_t WlcSessionId;

/**
 * Returns the native graphics library version string.
 */
WLC_GRAPHICS_API const char* wlc_graphics_version(void);

/**
 * Creates an EGL session for a borrowed Android window.
 *
 * The function acquires its own ANativeWindow reference. The caller retains
 * ownership of the supplied reference and may release it after this call.
 * Returns zero on failure. The calling thread owns the resulting EGL session.
 */
WLC_GRAPHICS_API WlcSessionId wlc_graphics_attach_window(
        ANativeWindow* window);

/**
 * Clears and presents a solid-color diagnostic frame.
 * All channels must be finite values in the inclusive range [0, 1].
 * Must be called from the thread that attached the window.
 */
WLC_GRAPHICS_API bool wlc_graphics_render_clear(
        WlcSessionId session_id, float red, float green, float blue, float alpha);

/**
 * Uploads an RGBA8 image to the session texture and draws it over the full
 * window. The GPU allocation is reused with glTexSubImage2D when dimensions
 * match the previous upload; a dimension change reallocates the storage.
 * The pixel buffer is borrowed for the duration of this call.
 * Must be called from the thread that attached the window.
 */
WLC_GRAPHICS_API bool wlc_graphics_render_rgba(
        WlcSessionId session_id, const uint8_t* pixels,
        uint32_t width, uint32_t height);

/** Renders a generated checkerboard through the texture/shader pipeline. */
WLC_GRAPHICS_API bool wlc_graphics_render_test_texture(WlcSessionId session_id);

/**
 * Destroys an EGL session and releases its acquired native window reference.
 * Must be called from the thread that attached the window.
 */
WLC_GRAPHICS_API bool wlc_graphics_detach_surface(WlcSessionId session_id);

/** Returns the number of currently registered EGL sessions. */
WLC_GRAPHICS_API uint32_t wlc_graphics_active_session_count(void);

#ifdef __cplusplus
}  // extern "C"
#endif

#endif  // CHATWALL_WLC_GRAPHICS_H
