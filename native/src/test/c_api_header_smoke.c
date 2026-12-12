#include "wlc_graphics.h"

/* This translation unit intentionally has no Android header dependency. */
void wlc_c_api_header_smoke(WlcSessionId session_id, WlcTextureId texture_id) {
    (void) wlc_graphics_render_clear(session_id, 0.0f, 0.0f, 0.0f, 1.0f);
    (void) wlc_graphics_render_rgba(session_id, (const uint8_t*) 0, 1, 1);
    (void) wlc_graphics_render_test_texture(session_id);
    (void) wlc_graphics_texture_blur(session_id, texture_id, 8);
    (void) wlc_graphics_active_session_count();
}

static bool wlc_video_frame_update_smoke(void* user_data, float transform[16]) {
    (void) user_data;
    for (int i = 0; i < 16; ++i) transform[i] = 0.0f;
    transform[0] = transform[5] = transform[10] = transform[15] = 1.0f;
    return true;
}

void wlc_c_api_video_source_header_smoke(WlcSessionId session_id) {
    uint32_t external_texture_name = 0;
    WlcTextureId output_texture_id = 0;
    WlcVideoSourceId source_id = wlc_graphics_video_source_create(
            session_id, 64, 64, &external_texture_name, &output_texture_id);
    (void) wlc_graphics_video_source_update(
            session_id, source_id, wlc_video_frame_update_smoke, 0);
    (void) wlc_graphics_video_source_delete(session_id, source_id, &output_texture_id);
}
