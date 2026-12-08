#include "wlc_graphics_android.h"

void wlc_android_api_header_smoke(ANativeWindow* window) {
    const WlcSessionId session_id = wlc_graphics_attach_window(window);
    (void) wlc_graphics_render_clear(session_id, 0.0f, 0.0f, 0.0f, 1.0f);
    (void) wlc_graphics_detach_surface(session_id);
}
