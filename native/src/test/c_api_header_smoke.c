#include "wlc_graphics.h"

void wlc_c_api_header_smoke(ANativeWindow* window) {
    const WlcSessionId session_id = wlc_graphics_attach_window(window);
    (void) wlc_graphics_render_clear(session_id, 0.0f, 0.0f, 0.0f, 1.0f);
    (void) wlc_graphics_render_rgba(session_id, (const uint8_t*) 0, 1, 1);
    (void) wlc_graphics_render_test_texture(session_id);
    (void) wlc_graphics_texture_blur(session_id, 1, 8);
    (void) wlc_graphics_detach_surface(session_id);
    (void) wlc_graphics_active_session_count();
}
