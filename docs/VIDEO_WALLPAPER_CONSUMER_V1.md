# Consumer MP4 Wallpaper Integration v1

Status: implementation contract for the additive MediaCodec backend and Consumer fallback.
Base: Consumer typed Runtime migration PR #151.
Target Consumer line: 0.7.x.
Engine baseline: ChatWallEngine Runtime API v1 revision 4 / Native Core 0.37.1.

## Goal

Add MP4 files as global or per-chat wallpapers by consuming the existing ChatWallEngine Video Texture Bridge. The Consumer must submit the Engine-owned output texture as an ordinary layer through typed Runtime `render_scene`.

This stage does not add a second decoder, renderer, SurfaceTexture, EGL/GLES path, or GPU cache to the Consumer.

## Scope

- Import MP4 through Android SAF into the Consumer's private media-source directory.
- Verify the file with Android media metadata APIs; do not trust the provider MIME alone.
- Persist video metadata in the existing source catalog while preserving all existing PNG/JPEG entries and assignments.
- Support global assignment, per-chat override, explicit per-chat OFF and reset-to-global inheritance for both image and video sources.
- Prefer the optional Engine-owned persistent MediaCodec loop backend when capability video.mediacodec_loop_backend is present; fall back to the existing MediaPlayer bridge when the capability is absent or codec setup fails.
- Keep both playback paths muted and looping. The MediaCodec backend uses one persistent extractor/decoder and does not send EOS or flush at loop boundaries.
- Cap the Engine RGBA output texture to a maximum dimension of 2048 px, preserving source aspect ratio and accounting for video rotation metadata.
- Keep the existing static PNG/JPEG Asset Cache path unchanged.
- Stop/release video sessions on replacement, chat pause/destroy, Surface loss and Consumer unload. Recreate a session for a newly attached renderer/Surface.
- Use generation guards so stale prepare/frame callbacks cannot render into a replacement chat or asset.
- Keep all blocking Future waits on Consumer worker threads, never on Android's UI thread.

Initial video format support is MP4 only. GIF and animated WebP remain separate follow-up work.

## Ownership

### Consumer
- SAF picker and content URI copy.
- Source catalog and assignment persistence.
- Per-chat/global playback policy.
- Media metadata inspection and the 2048 px output-size calculation.
- MediaPlayer and MediaCodec callbacks only as notifications into the Engine typed API; Consumer never owns decoder or Surface resources.
- Generation checks, chat lifecycle and UI feedback.

### ChatWallEngine
- Legacy VideoEngine and MediaPlayer ownership for compatibility.
- Separate MediaCodecVideoEngine ownership for the persistent single-decoder loop backend.
- External OES texture, SurfaceTexture and the backend-specific Surface.
- OES-to-RGBA conversion and output texture.
- Renderer executor, EGL/GLES and frame scheduling.
- Video source/session resource cleanup.

### Native Core
- External texture allocation, frame conversion, output target and GPU resource accounting.

The Consumer must not create Android SurfaceTexture or Surface objects for video, issue GLES calls, or embed Engine DEX/native payloads.

## Typed Runtime contract

Require capability `video.texture_bridge` before enabling MP4 playback. When `video.mediacodec_loop_backend` is also present and all corresponding facade methods are available, prefer the additive MediaCodec methods. Otherwise use the legacy MediaPlayer methods.

- `create_video_engine(renderer_id)`
- `create_video_source(renderer_id, width, height)`
- `create_video_session_from_source(video_engine_id, path, source_id, prepared, size_changed, error, frame_available, volume=0.0)`
- `video_on_prepared(video_engine_id, width, height)`
- `video_mark_error(video_engine_id)`
- `video_control(action, video_engine_id)`

MediaCodec capability methods:

- `create_media_codec_video_engine(renderer_id)`
- `create_media_codec_video_session_from_source(video_engine_id, path, source_id, prepared, error, frame_available)`
- `video_media_codec_info(video_engine_id)`
- `video_media_codec_stats(video_engine_id)`
- `video_media_codec_error(video_engine_id)`
- `video_media_codec_control(action, video_engine_id)`

`create_video_source` returns an Engine Future resolving to a Java `long[]` pair `[source_id, output_texture_id]`; await it only on a Consumer worker thread. The source ID is retained only for typed bridge lifecycle calls, and the ordinary RGBA output texture ID is submitted to `render_scene`. No OES handle, SurfaceTexture, Surface, EGL object, native pointer or secondary-DEX implementation object may cross into Consumer state.

The Engine's frame callback is a notification. The Consumer coalesces presentation requests and submits a complete one-layer COVER scene through `render_scene`; it does not draw directly or block the callback/UI thread.

## Media import and catalog compatibility

- Preserve catalog schema-1 PNG/JPEG records and existing global/per-chat assignment keys.
- Extend validation additively to identify `image` versus `video` records. Infer the media kind from MIME for legacy records that do not contain a kind field.
- Accept decoder-confirmed PNG/JPEG and metadata-confirmed MP4 only.
- Store only app-private relative paths; do not persist content URIs or rely on long-lived URI permissions.
- Keep the existing 64 MiB image import limit. Set the MP4 encoded-file limit to 256 MiB and reject oversize files before catalog commit.
- Commit a new source before replacing an assignment; if catalog or assignment commit fails, restore the previous assignment and remove the incomplete file.
- Retain sources still referenced by any global or per-chat slot.

## 2K output sizing

- Maximum output width or height: 2048 px.
- Preserve aspect ratio; do not stretch the video to a square.
- Apply rotation metadata before calculating the output dimensions.
- Never allocate a video output target above the Engine's documented 64 MiB per-source limit.
- The encoded MP4 may exceed 2K; the Consumer caps the Engine output target, not the source file's encoded dimensions.

## Lifecycle

- A video session belongs to one Consumer-owned renderer and therefore one Surface generation.
- On chat pause or destruction, release the video session before destroying its renderer.
- On Surface destruction, invalidate the host generation and release the renderer/session on the worker thread.
- On Surface re-creation, create a new renderer, video source and VideoEngine session from the stored private file path.
- On media replacement, invalidate pending callbacks, release the old session, then prepare the new source.
- On plugin unload, stop diagnostics/workers, release all Consumer-owned video sessions and renderers, clear Consumer-owned Asset Cache assignments and close the Runtime lease. Never unload the shared Engine.
- Video playback remains muted. The initial implementation loops continuously, matching the Engine VideoEngine's existing playback policy.

## Current implementation notes

- Consumer owns one typed video-session adapter that selects MediaCodec when the additive capability is available and otherwise retains the legacy MediaPlayer path.
- The MediaCodec backend keeps one MediaExtractor and one MediaCodec alive across loop boundaries; it does not queue EOS or flush at the boundary. Audio tracks remain unused because chat wallpapers are muted.
- The video source creation Future is awaited on the Consumer worker thread. Frame callbacks are generation-checked and coalesced before an atomic one-layer COVER `render_scene` submission using the Engine-owned output texture.
- Global and per-chat MP4 imports now assign through the existing assignment store. The existing PNG/JPEG path remains separate and unchanged.
- Full-screen Telegram video visibility pauses/resumes the wallpaper session without detaching the chat Surface. Chat/Surface teardown destroys the video session before renderer teardown.

## Validation

### Host and static tests
- Schema-1 image catalog compatibility and schema extension for MP4.
- MIME/content validation and separate image/video byte limits.
- MP4 metadata validation, zero/invalid duration rejection and rotation-aware 2K sizing.
- Typed Runtime capability and required-method guards for both MediaPlayer and MediaCodec paths.
- MediaCodec session creation, info/stats/error snapshots, pause/resume and destroy adapter behavior.
- MediaPlayer fallback when the optional capability is absent or MediaCodec setup fails.
- Video source/session creation, callback retention, callback coalescing and stale-generation rejection.
- Global/per-chat MP4 assignment and rollback on failed catalog/assignment commits.
- Atomic scene submission uses the ordinary output texture ID only.
- Replacement, pause, Surface detach/reattach, chat destroy and unload release paths.
- Existing static PNG/JPEG tests, assignment tests, round-video hierarchy tests and Asset Cache tests remain green.

### CI and packaging
- Consumer host tests, Python compilation, package validation and artifact checksum.
- No Engine/DEX/native build is required unless an Engine API defect is found and separately approved.
- Every test build receives a unique Consumer version and build marker.

### Real-device tests
- Import MP4 from SAF and verify metadata.
- Verify muted continuous playback inside the Engine-rendered wallpaper surface on both backends.
- Verify MediaCodec loop continuity over multiple full clip cycles, pause/resume clock continuity, and fallback on unsupported/failed decoder setup.
- Switch between two chats with different static/video assignments.
- Replace a playing video with another video and with a static image.
- Exercise chat pause/resume, Surface recreation, fullscreen round-video coexistence and chat destruction.
- Verify no stale frames after replacement and no remaining renderer/EGL/video resources after cleanup.
- Test at least one source above 2K and confirm the output target remains at or below 2048 px.
- Report actual playback duration and observed frame behavior; do not infer full-clip stability from a short smoke test.

## Non-goals

- GIF and animated WebP decoding.
- Glass panels, blur, dim/matte effects or UI redesign.
- Native Core C ABI/JNI ABI changes, Shader Lab changes, or changes to the legacy plugin.
- Audio playback and decoder fallback after a runtime failure (setup-time fallback is supported).
