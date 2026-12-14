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

typedef enum WlcGraphicsPlatformFailure {
    WLC_GRAPHICS_PLATFORM_FAILURE_NONE = 0,
    WLC_GRAPHICS_PLATFORM_FAILURE_OTHER = 1,
    WLC_GRAPHICS_PLATFORM_FAILURE_SURFACE_LOST = 2,
    WLC_GRAPHICS_PLATFORM_FAILURE_CONTEXT_LOST = 3
} WlcGraphicsPlatformFailure;

typedef enum WlcGraphicsSessionState {
    WLC_GRAPHICS_SESSION_READY = 0,
    WLC_GRAPHICS_SESSION_SURFACE_LOST = 1,
    WLC_GRAPHICS_SESSION_CONTEXT_LOST = 2,
    WLC_GRAPHICS_SESSION_UNKNOWN = 3
} WlcGraphicsSessionState;

typedef struct WlcGraphicsPlatform {
    void* context;
    bool (*make_current)(void* context);
    bool (*swap_buffers)(void* context);
    int32_t (*width)(void* context);
    int32_t (*height)(void* context);
    uint32_t (*take_error)(void* context, uint32_t* failure_kind);
    void (*destroy)(void* context);
    bool (*get_diagnostics)(void* context, char* output, uint32_t capacity);
} WlcGraphicsPlatform;

/* C++-only composition-root bridge: the renderer factory is a C++ interface. */
#ifdef __cplusplus
WlcSessionId wlc_graphics_internal_attach_platform(
        const WlcGraphicsPlatform* platform,
        WlcRendererBackendFactory renderer_factory);
#endif
bool wlc_graphics_internal_detach_platform(WlcSessionId session_id);
uint32_t wlc_graphics_internal_session_state(WlcSessionId session_id);

/* Private bridge used by the JNI adapter; not part of the public engine ABI. */
void wlc_graphics_internal_set_last_error(const char* message);
void wlc_graphics_internal_get_last_error(char* output, size_t capacity);
bool wlc_graphics_internal_session_stats(WlcSessionId session_id, char* output, size_t capacity);
bool wlc_graphics_internal_session_gl_info(WlcSessionId session_id, char* output, size_t capacity);
bool wlc_graphics_internal_texture_stats(WlcSessionId session_id, WlcTextureId texture_id, char* output, size_t capacity);

/* Private JNI bridge: pass types 0=normal, 1=tint, 2=gaussian_blur.
 * Parameters are four floats per pass; only the documented leading values
 * for each pass type are consumed. */
bool wlc_graphics_internal_execute_effects(WlcSessionId session_id,
        WlcTextureId source_texture_id, WlcTextureId output_target_id,
        const int32_t* pass_types, const float* pass_parameters,
        uint32_t pass_count);

#ifdef __cplusplus
}
#include "wlc_custom_shader_registry.h"

// Private JNI-only frame update bridge. A positive timestamp is compared after
// updateTexImage(); an unchanged timestamp skips the OES-to-RGBA conversion.
typedef bool (*WlcVideoFrameUpdateTimestampCallback)(
        void* user_data, int64_t previous_timestamp_ns,
        float transform_matrix[16], int64_t* frame_timestamp_ns);
#if defined(__GNUC__)
__attribute__((visibility("hidden")))
#endif
bool wlc_graphics_internal_video_source_update_if_changed(
        WlcSessionId session_id, WlcVideoSourceId source_id,
        WlcVideoFrameUpdateTimestampCallback update_callback,
        void* user_data, bool* frame_converted);

// C++-only trusted-consumer bridge. Inputs are copied into the session-owned
// descriptor registry or a render-thread-local immutable parameter snapshot.
bool wlc_graphics_internal_register_custom_shader(
        WlcSessionId session_id, const WlcCustomShaderDescriptor& descriptor,
        WlcCustomShaderId* output);
bool wlc_graphics_internal_has_custom_shader(
        WlcSessionId session_id, WlcCustomShaderId shader_id, uint32_t revision);
bool wlc_graphics_internal_unregister_custom_shader(
        WlcSessionId session_id, WlcCustomShaderId shader_id);
bool wlc_graphics_internal_execute_custom_shader(
        WlcSessionId session_id, WlcTextureId source_texture_id,
        WlcTextureId output_target_id, WlcCustomShaderId shader_id,
        uint32_t revision, bool has_snapshot,
        const WlcCustomShaderParameterValue* values, uint32_t value_count);
#endif
#endif
