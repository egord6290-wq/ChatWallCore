#ifndef CHATWALL_WLC_GRAPHICS_INTERNAL_H
#define CHATWALL_WLC_GRAPHICS_INTERNAL_H

#include "wlc_graphics.h"
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
class WlcRendererBackend;
typedef WlcRendererBackend* (*WlcRendererBackendFactory)() noexcept;
extern "C" {
#endif

/*
 * Private platform boundary. The graphics core owns the supplied context
 * after attach_platform is called and invokes destroy on every exit path.
 * No EGL, Android, or window-system types cross this interface.
 */
typedef void (*WlcGraphicsLogCallback)(const char* message);
void wlc_graphics_internal_set_logger(WlcGraphicsLogCallback callback);

typedef struct WlcGraphicsPlatform {
    void* context;
    bool (*make_current)(void* context);
    bool (*swap_buffers)(void* context);
    int32_t (*width)(void* context);
    int32_t (*height)(void* context);
    uint32_t (*last_error)(void* context);
    void (*destroy)(void* context);
} WlcGraphicsPlatform;

/* C++-only composition-root bridge: the renderer factory is a C++ interface. */
#ifdef __cplusplus
WlcSessionId wlc_graphics_internal_attach_platform(
        const WlcGraphicsPlatform* platform,
        WlcRendererBackendFactory renderer_factory);
#endif
bool wlc_graphics_internal_detach_platform(WlcSessionId session_id);

/* Private bridge used by the JNI adapter; not part of the public engine ABI. */
void wlc_graphics_internal_set_last_error(const char* message);
void wlc_graphics_internal_get_last_error(char* output, size_t capacity);
bool wlc_graphics_internal_session_stats(WlcSessionId session_id, char* output, size_t capacity);
bool wlc_graphics_internal_texture_stats(WlcSessionId session_id, WlcTextureId texture_id, char* output, size_t capacity);

#ifdef __cplusplus
}
#endif
#endif
