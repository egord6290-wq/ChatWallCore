#include "wlc_graphics.h"

/* This translation unit intentionally has no Android header dependency. */
void wlc_c_api_header_smoke(WlcSessionId session_id, WlcTextureId texture_id) {
    (void) wlc_graphics_render_clear(session_id, 0.0f, 0.0f, 0.0f, 1.0f);
    (void) wlc_graphics_render_rgba(session_id, (const uint8_t*) 0, 1, 1);
    (void) wlc_graphics_render_test_texture(session_id);
    (void) wlc_graphics_texture_blur(session_id, texture_id, 8);
    (void) wlc_graphics_active_session_count();
}
