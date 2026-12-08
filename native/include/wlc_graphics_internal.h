#ifndef CHATWALL_WLC_GRAPHICS_INTERNAL_H
#define CHATWALL_WLC_GRAPHICS_INTERNAL_H

#include "wlc_graphics.h"
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Private bridge used by the JNI adapter; not part of the public engine ABI. */
void wlc_graphics_internal_set_last_error(const char* message);
void wlc_graphics_internal_get_last_error(char* output, size_t capacity);
bool wlc_graphics_internal_session_stats(WlcSessionId session_id, char* output, size_t capacity);
bool wlc_graphics_internal_texture_stats(WlcSessionId session_id, WlcTextureId texture_id, char* output, size_t capacity);

#ifdef __cplusplus
}
#endif
#endif
