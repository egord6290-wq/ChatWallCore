#ifndef CHATWALL_WLC_GRAPHICS_H
#define CHATWALL_WLC_GRAPHICS_H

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
typedef uint64_t WlcTextureId;
typedef uint64_t WlcVideoSourceId;

typedef bool (*WlcVideoFrameUpdateCallback)(void* user_data, float transform_matrix[16]);

/** Creates an independently owned GPU texture (max 16 handles, 128 MiB/session). */
typedef enum WlcPixelFormat {
    WLC_PIXEL_FORMAT_RGBA8 = 0,
    WLC_PIXEL_FORMAT_RGB8 = 1,
    WLC_PIXEL_FORMAT_R8 = 2,
    WLC_PIXEL_FORMAT_RG8 = 3
} WlcPixelFormat;
/** Creates multiple independently owned GPU textures with one context activation. */
WLC_GRAPHICS_API bool wlc_graphics_texture_create_batch(WlcSessionId session_id, uint32_t count, WlcTextureId* texture_ids);
WLC_GRAPHICS_API WlcTextureId wlc_graphics_texture_create(WlcSessionId session_id);
WLC_GRAPHICS_API bool wlc_graphics_texture_upload_format(WlcSessionId session_id, WlcTextureId texture_id, const uint8_t* pixels, uint32_t width, uint32_t height, WlcPixelFormat format);
WLC_GRAPHICS_API bool wlc_graphics_texture_upload(WlcSessionId session_id, WlcTextureId texture_id, const uint8_t* pixels, uint32_t width, uint32_t height);
/** Applies a 13-tap separable GPU Gaussian blur in-place; wide radii use two convolution iterations. Radius is 1..24 pixels. */
WLC_GRAPHICS_API bool wlc_graphics_texture_blur(WlcSessionId session_id, WlcTextureId texture_id, int32_t radius);
/** Creates an RGBA8 framebuffer-backed texture; returned handle is also sampleable. */
WLC_GRAPHICS_API WlcTextureId wlc_graphics_render_target_create(WlcSessionId session_id, uint32_t width, uint32_t height);
/** Creates an Engine-owned video source. The OES texture name is only for constructing Android SurfaceTexture. */
WLC_GRAPHICS_API WlcVideoSourceId wlc_graphics_video_source_create(
        WlcSessionId session_id, uint32_t width, uint32_t height,
        uint32_t* external_texture_name, WlcTextureId* output_texture_id);
/** Calls the supplied SurfaceTexture update callback with the owning EGL context current, then blits into the source RGBA target. */
WLC_GRAPHICS_API bool wlc_graphics_video_source_update(
        WlcSessionId session_id, WlcVideoSourceId source_id,
        WlcVideoFrameUpdateCallback update_callback, void* user_data);
/** Deletes the private OES source and returns its ordinary RGBA output texture for caller-side release. */
WLC_GRAPHICS_API bool wlc_graphics_video_source_delete(
        WlcSessionId session_id, WlcVideoSourceId source_id,
        WlcTextureId* output_texture_id);
/** Render targets are pooled on deletion (up to 4 entries / 32 MiB per session); exact-size targets are reused. Pool memory counts toward the 128 MiB session budget. */
/** Begins drawing into a render target inside an active frame; nesting is limited to four levels. */
WLC_GRAPHICS_API bool wlc_graphics_render_target_begin(WlcSessionId session_id, WlcTextureId target_id, float red, float green, float blue, float alpha);
/** Ends the current target and restores its parent target or the window framebuffer. */
WLC_GRAPHICS_API bool wlc_graphics_render_target_end(WlcSessionId session_id);
/** min/mag filter: 0 nearest, 1 linear. wrap S/T: 0 clamp, 1 repeat, 2 mirrored repeat. */
WLC_GRAPHICS_API bool wlc_graphics_texture_set_sampling(WlcSessionId session_id, WlcTextureId texture_id, int32_t min_filter, int32_t mag_filter, int32_t wrap_s, int32_t wrap_t);
WLC_GRAPHICS_API bool wlc_graphics_texture_draw(WlcSessionId session_id, WlcTextureId texture_id);
/** Starts a composited frame and clears its target. Coordinates for layer draws are normalized top-left viewport coordinates. */
WLC_GRAPHICS_API bool wlc_graphics_frame_begin(WlcSessionId session_id, float red, float green, float blue, float alpha);
/** Draws one texture into a normalized rectangle, rotated around its center; rotation is radians, opacity is [0,1]. Does not present. */
WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region(WlcSessionId session_id, WlcTextureId texture_id, float x, float y, float width, float height, float rotation_radians, float opacity);
/** Draws a texture atlas sub-rectangle; UVs are normalized top-left coordinates in [0,1]. */
WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_uv(WlcSessionId session_id, WlcTextureId texture_id, float x, float y, float width, float height, float rotation_radians, float opacity, float u0, float v0, float u1, float v1);
/** Draws a texture layer with GPU-side RGBA modulation; tint channels are [0,1]. */
WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_tint(WlcSessionId session_id, WlcTextureId texture_id, float x, float y, float width, float height, float rotation_radians, float opacity, float red, float green, float blue, float tint_alpha);
/** Draws a texture rotated around a normalized pivot inside its bounds (0,0 top-left; 0.5,0.5 center). */
WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_pivot(WlcSessionId session_id, WlcTextureId texture_id, float x, float y, float width, float height, float rotation_radians, float opacity, float pivot_x, float pivot_y);
/** Draws a layer with explicit sampled-channel interpretation and mask-channel selection.
 * channel_mode: 0 native RGBA, 1 R as grayscale, 2 R as alpha, 3 R as grayscale + G as alpha.
 * mask_channel: 0 alpha, 1 luminance, 2 red, 3 green. */
/** Draws through two independent masks. combineMode: 0 multiply, 1 minimum, 2 maximum, 3 clamped add. */
WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_multi_mask(WlcSessionId session_id, WlcTextureId texture_id, WlcTextureId mask1_id, WlcTextureId mask2_id, int32_t mask1_channel, int32_t mask2_channel, int32_t combine_mode, int32_t channel_mode, float x, float y, float width, float height, float rotation_radians, float opacity, float u0, float v0, float u1, float v1);
/** Draws a compositor layer using blend mode: 0 normal, 1 additive, 2 multiply, 3 screen. */
WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_blend(WlcSessionId session_id, WlcTextureId texture_id, int32_t blend_mode, float x, float y, float width, float height, float rotation_radians, float opacity);
WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_channels(WlcSessionId session_id,
        WlcTextureId texture_id, WlcTextureId mask_texture_id, int32_t channel_mode,
        int32_t mask_channel, float x, float y, float width, float height,
        float rotation_radians, float opacity, float u0, float v0, float u1, float v1);
/** Draws through a second GPU texture: mode 0 uses mask alpha, mode 1 uses Rec.601 luminance. */
WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_mask(WlcSessionId session_id, WlcTextureId texture_id, WlcTextureId mask_texture_id, float x, float y, float width, float height, float rotation_radians, float opacity, float u0, float v0, float u1, float v1, int mask_mode);
/** Draws into a destination rectangle: 0 stretch, 1 contain, 2 cover. */
WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_fit(WlcSessionId session_id, WlcTextureId texture_id, float x, float y, float width, float height, float rotation_radians, float opacity, int32_t fit_mode);
/** Presents the composed frame with eglSwapBuffers. */
WLC_GRAPHICS_API bool wlc_graphics_frame_end(WlcSessionId session_id);
WLC_GRAPHICS_API bool wlc_graphics_texture_delete(WlcSessionId session_id, WlcTextureId texture_id);
WLC_GRAPHICS_API uint32_t wlc_graphics_texture_count(WlcSessionId session_id);
/** Returns independent GPU texture handles alive across all EGL sessions. */
WLC_GRAPHICS_API uint64_t wlc_graphics_live_texture_count(void);
WLC_GRAPHICS_API bool wlc_graphics_texture_get_stats(WlcSessionId session_id, WlcTextureId texture_id, uint32_t* width, uint32_t* height, uint64_t* allocations, uint64_t* updates);


/**
 * Returns the native graphics library version string.
 */
WLC_GRAPHICS_API const char* wlc_graphics_version(void);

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

/** Returns the number of currently registered EGL sessions. */
WLC_GRAPHICS_API uint32_t wlc_graphics_active_session_count(void);

#ifdef __cplusplus
}  // extern "C"
#endif

#endif  // CHATWALL_WLC_GRAPHICS_H
