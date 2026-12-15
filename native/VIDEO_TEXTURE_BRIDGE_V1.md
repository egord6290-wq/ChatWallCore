# Video Texture Bridge v1

## Status

Implemented additive Engine capability on `engine/video-texture-bridge-v1`. Native/DEX builds are being validated; real-device playback and compositor integration remain unverified.

## Goal

Feed decoded Android video frames into the existing ChatWallEngine compositor as ordinary Engine-owned RGBA textures. Video must not be presented as a separate Android view or as an independent overlay above the Engine surface.

## Ownership

- ChatWallEngine owns the external GPU texture, SurfaceTexture, Surface, frame handoff, conversion target, and all EGL/GLES work.
- VideoEngine owns MediaPlayer configuration and playback state. It writes decoded frames only to the Engine-provided Surface.
- Consumer owns media assignment, chat identity, user settings, and chat lifecycle signals. It never creates SurfaceTexture/Surface or accesses EGL/GLES. It may submit the ordinary Engine output texture through `native_api` as part of its complete scene.
- Native Core owns external-texture allocation, frame conversion, resource accounting, and publication of the resulting ordinary texture.
- The OES texture is private to the video-source implementation. It is not exposed as a regular WlcTextureId and cannot be passed to ordinary sampler2D draw operations.

## Frame pipeline

1. The Engine render session allocates a GL_TEXTURE_EXTERNAL_OES texture while its EGL context is current.
2. Engine creates the matching SurfaceTexture on the renderer's serialized render thread and binds a MediaPlayer Surface to it.
3. MediaPlayer decodes into that Surface. Frame-available notifications remain low-latency hints, while a continuous Engine frame pump independently samples the SurfaceTexture on the same renderer executor; playback does not depend on SurfaceTexture callback delivery. Decoder callbacks never issue GLES calls.
4. A single render-thread transaction makes the owning EGL context current, calls SurfaceTexture.updateTexImage(), reads its 4x4 transform matrix, and blits the external image into an Engine-owned RGBA8 texture.
5. The RGBA8 texture is registered as a normal Engine render-target texture and returned to the Consumer as an ordinary output texture handle. It can be passed to the existing `native_api` texture-draw operations and composed with other Consumer-submitted scene layers.
6. Each successful update that advances the SurfaceTexture timestamp updates the RGBA target and posts the optional frame `Runnable` to the main looper. The Consumer responds by submitting its complete scene through Runtime API; Engine still owns all EGL/GLES execution.


## Runtime API v1 additions

The Engine adds these methods without removing the existing VideoEngine compatibility methods:

- `video_api.createForRenderer(rendererId)` creates a VideoEngine bound to the selected Engine renderer.
- `video_api.createSource(rendererId, width, height)` asynchronously creates an opaque source and returns `[sourceId, outputTextureId]`. The OES name and SurfaceTexture remain private to Engine.
- `video_api.createSessionFromSource(videoEngineId, path, sourceId, preparedListener, sizeListener, errorListener, frameListener, volume)` binds MediaPlayer to the Engine-owned SurfaceTexture. The optional frame listener is a Java `Runnable` posted to the main looper after the newest frame is copied into the ordinary RGBA output texture.
- `video_api.updateSource(rendererId, sourceId)` manually samples the newest frame into the output texture.
- `video_api.deleteSource(rendererId, sourceId)` releases a source that has not been transferred to a VideoEngine session.
- The existing VideoEngine start/pause/resume/release/destroy controls remain available. A source-backed session installs an Engine-owned frame-available listener; callbacks are coalesced and submitted to the renderer executor.
- The video bridge diagnostic can re-register the same listener on a dedicated Android HandlerThread after a detected stall. This is a diagnostic isolation experiment only; the Consumer frame-dispatch Handler remains unchanged, and normal playback continues to use the existing callback Handler unless a separately reviewed runtime change is made.

The source-backed playback path does not draw directly to the Surface or add a separate Android overlay. The Consumer receives only the ordinary RGBA output texture handle and frame notifications; it never receives a SurfaceTexture, Surface, EGL object, external OES name, or native pointer.

## Standalone Engine device diagnostic

The Engine plugin exposes a separate **Engine Video Texture Bridge** diagnostic. It does not modify Consumer or wallpaper assignments.

1. The tester selects an MP4 through Android's document picker. The diagnostic copies the content URI into the Engine app cache (maximum 128 MiB) and reads the encoded dimensions with Android MediaMetadataRetriever.
2. It creates an Engine-owned video source with a bounded RGBA output target (maximum dimension 1280 px for this diagnostic).
3. It creates a renderer-bound VideoEngine and sends MediaPlayer output to the Engine-owned Surface.
4. Engine frame callbacks schedule SurfaceTexture.updateTexImage and OES-to-RGBA conversion on the renderer executor. The diagnostic draws the returned ordinary RGBA texture through the Engine frame API.
5. The diagnostic verifies prepare/start, at least 12 successful presentations, at least 12 distinct SurfaceTexture frame timestamps, timestamp progression after pause/resume, and source deletion. It reports source-frame timestamp span and measured source FPS as a decoder-flow metric (not a pixel-difference or display-refresh measurement). It removes its temporary MP4 from app cache.
6. Renderer teardown remains the final cleanup guard for EGL and any session-owned resources.

The diagnostic requires a device-supported MP4 video codec. Its successful log result is `VIDEO_TEXTURE_BRIDGE PASS`; a real-device run is still required and is not inferred from CI or the static contract test. The diagnostic's direct texture draw is test-only; production Consumer integration must submit the output handle as one layer of its complete scene through Runtime API.

## Continuous Engine frame pump

The primary source-backed playback path no longer relies exclusively on `SurfaceTexture.OnFrameAvailableListener`. While MediaPlayer is playing, `NativeGraphics.Renderer` runs a single fixed-delay sampling task every 16 ms on its existing serialized render executor. The task calls the existing native SurfaceTexture update/conversion path, records the latched timestamp, and posts the Consumer frame callback whenever the latched timestamp changes. Android frame callbacks remain enabled as low-latency hints and use the same renderer executor; duplicate timestamps do not trigger duplicate Consumer presentations.

The pump starts after successful MediaPlayer start and is stopped on pause, error, release, source deletion, and renderer close. MediaPlayer remains configured with `setLooping(true)`, so the same decoder/session/source continues across clip boundaries; no player, SurfaceTexture, EGL session, or output texture is recreated at loop boundaries. This is continuous frame acquisition, not an automatic recovery/recreation mechanism.

### Duplicate-frame conversion suppression

Each pump tick must still call `SurfaceTexture.updateTexImage()` to latch the newest queued buffer. Immediately afterward, the JNI callback reads `SurfaceTexture.getTimestamp()` before requesting the transform matrix. If the positive timestamp exactly matches the last successfully converted timestamp for that source, Native Core returns a successful no-conversion result: it skips transform-matrix allocation/readback and the OES-to-RGBA GPU blit. A changed timestamp is converted and recorded only after the blit succeeds.

Timestamp comparison is equality-only, not monotonicity-based. A lower timestamp at a MediaPlayer loop boundary is therefore treated as a new frame. If timestamps are unavailable or non-positive, the bridge retains the safe prior behavior and converts rather than suppressing a frame. The public C video-source update API and its callback ABI remain unchanged; the timestamp-aware path is a private JNI/Engine bridge.

Diagnostics distinguish successful SurfaceTexture polls from actual RGBA conversions. Repeated polls remain expected at a 16 ms sampling cadence, while conversions should track distinct source frames much more closely.

## Chat loop first-frame bridge

The Engine keeps one optional same-size RGBA render target per video source as a cache of the first successfully converted frame. The cache is captured on the serialized renderer executor; it does not create another MediaPlayer, decoder, SurfaceTexture, or playback timeline.

While the MediaPlayer is active, the existing 16 ms frame pump samples its playback position at a throttled interval. Only an observed transition from near the end of the clip to near the beginning is treated as a loop boundary. The Engine records the decoded-frame sequence at that point and queues a restore on the same renderer executor. If a newly converted frame from the next pass has already arrived, that frame wins and the cached copy is skipped. Otherwise, the cached first frame is copied into the ordinary RGBA output texture and the existing Consumer frame callback is posted, so the chat scene can present a valid frame while the decoder supplies the next one.

The restore is invalidated when the source is paused, stopped, rebound, or deleted. Cache allocation failure leaves the bridge unavailable for that source; a failed copy is counted and retried on subsequent converted frames. Neither failure stops video playback, and both are exposed through source diagnostics. The additional render target is Engine-owned and charged to the same GPU resource budget. It is released with the video source.

This is a one-frame visual bridge, not true gapless decoding or pre-decoding of the next cycle. It intentionally does not alter MediaPlayer looping, decoder state, timestamps, Consumer scene composition, or the public C/JNI ABI.

## Playback-stall telemetry

The standalone diagnostic attaches MediaPlayer info and completion listeners after onPrepared but before playback starts. During the bounded playback window it samples isPlaying(), currentPosition, and duration once per second and reports info/completion callback counts. This separates MediaPlayer playback-state/position stalls from a SurfaceTexture frame-notification stall. These observations are diagnostic only and do not alter playback policy.

## Resource bounds

- Each renderer session permits at most two live video sources. The limit bounds concurrent decoder surfaces and GPU render targets; source creation fails cleanly when the limit is reached.
- Each RGBA output target is limited to 4096 px per dimension and 64 MiB, and its allocation is still charged against the Engine's shared GPU budget. The Consumer should size the output for the active presentation viewport rather than blindly allocating at the encoded video's maximum resolution.
- A VideoEngine session owns the source after `createSessionFromSource`. Releasing/destroying that session also releases its SurfaceTexture, external OES object and RGBA output target. A source not transferred to a VideoEngine session must be explicitly deleted through `video_api.deleteSource`.

## Synchronization and backpressure

- All EGL/GLES and SurfaceTexture.updateTexImage() operations are serialized on the owning NativeGraphics.Renderer executor.
- A continuous Engine frame pump runs with a 16 ms fixed delay while the MediaPlayer is active. It samples the newest SurfaceTexture buffer and dispatches a Consumer frame notification only when the latched timestamp changes.
- The pump is started after MediaPlayer starts and is cancelled on pause, error, session release, source deletion, and renderer shutdown. It does not create another decoder, SurfaceTexture, EGL session, or GPU texture.
- Frame-available callbacks are notifications, not a frame queue. Multiple pending notifications may be coalesced; the newest decoded frame is sampled.
- Diagnostic presentation uses one renderer-executor transaction for frame begin, output-texture draw, and frame end; decoder updates cannot be interleaved inside those boundaries.
- Track frame notifications, successful SurfaceTexture updates, failed updates, and coalesced callbacks so a stalled pipeline reports its failing stage.
- A stale callback must be rejected using a source/session generation token.
- No blocking wait is allowed on Android's UI thread.
- Frame conversion and compositor presentation must not overlap another operation on the same EGL session.

## Resource and lifecycle rules

- Every source is bound to one renderer/session generation and has an opaque Engine handle.
- The external OES object and RGBA output texture are accounted and released by Engine. The OES object is not counted as an independently uploadable public texture.
- Enforce existing per-texture/session dimension and memory budgets before allocation. Reject invalid or oversized video dimensions without disturbing the current wallpaper assignment.
- Release order: stop accepting frame callbacks; pause/release MediaPlayer; release its Surface; release SurfaceTexture; delete OES and RGBA GPU resources on the owning render thread.
- Surface detach, chat pause/destroy, Consumer unload, and renderer shutdown must cancel pending frame work before releasing source resources.
- Context loss invalidates GL object names. A source must be recreated/rebound or fail into a recoverable error state; stale handles must never be reused.
- The static PNG/JPEG path and all existing Engine diagnostics remain unchanged.

## GLES compatibility

- The primary path follows the Engine's selected GLES3 profile and uses the matching external-image shader extension when available.
- Preserve a GLSL ES 1.00/GLES2-compatible fallback where the required external-image extension is present.
- Capability detection and shader compilation must fail closed with a useful diagnostic. Do not silently route video through a Consumer TextureView overlay.

## Runtime API compatibility

- Additive Runtime API v1 methods only; do not remove or change existing method signatures.
- Consumers receive opaque video-session/source identifiers and ordinary output texture handles only where the public contract explicitly permits them.
- No secondary-DEX implementation classes or native pointers cross the Python/Java bridge.
- Keep existing VideoEngine compatibility methods until callers and tests have migrated.

## Continuous playback diagnostic

- The Video Texture Bridge diagnostic must not stop after reaching a minimum frame count. It keeps MediaPlayer active for at least one full selected clip when the duration permits, with a bounded 30-second diagnostic window for long files.
- During that window, it samples MediaPlayer position and Engine distinct source-frame timestamps. A playback stop, position stall, or source-frame stall lasting more than three seconds fails the diagnostic before pause/resume and cleanup.
- For clips longer than the bounded window, the result must identify that the complete clip was not covered; passing this bounded run is not proof of full-file playback.
- After continuous playback, the diagnostic performs three pause/resume cycles on the same MediaPlayer/source pair and requires at least five new presented frames and five new distinct source timestamps after every resume.

## Required validation before device release

- Host tests: source-handle limits, stale-generation rejection, resource accounting, failure cleanup, and unchanged static texture behavior.
- Native Android build: GLES2/GLES3 shader variants, JNI signatures/exports, and all supported ABIs.
- CI regression guards: preserve both mandatory Engine diagnostics and the complete existing native test matrix.
- Device tests: create/play/pause/resume/replace/release; repeated frame updates; resize; chat pause/destroy/recreate; Surface detach/reattach; unsupported extension; context loss/recovery; no stale frames or resource leaks.
- Visual confirmation must show video inside the Engine-rendered wallpaper surface, with subsequent Engine effects/compositor layers still functioning.

## Non-goals for this stage

- GIF and animated WebP decoders.
- Consumer UI and media-picker changes.
- Glass panels or new effects.
- Replacing the existing static asset pipeline.


## Post-resume decoder diagnostics (Engine 0.46.8)

The Video Texture Bridge diagnostic samples `MediaPlayer.getMetrics()` once per second during each Pause → Resume observation window, and continues sampling after the same-Handler and dedicated-HandlerThread listener experiments. The complete `PersistableBundle` is logged so device-provided frame, playback-time, dropped-frame and codec counters can be compared before and after the pause. Metric availability and semantics remain device/codec-dependent; these values are observational and do not gate playback behavior.

This diagnostic uses one Engine-owned video source on a fresh diagnostic renderer. The native runtime allows at most two live video sources per renderer session. The test does not use the Consumer Asset Cache path, and it does not allocate a growing set of independent texture handles. Therefore a post-resume decoder-metric increase with flat SurfaceTexture callbacks points beyond MediaPlayer's reported decode progress, while flat decoder frames with advancing playback position points earlier in the MediaPlayer/output pipeline. The diagnostic does not claim that MediaPlayer metrics prove successful BufferQueue queueing.


## Single-poll SurfaceTexture wake-up diagnostic (Engine 0.47.0-video-single-poll-wakeup-diagnostic-build1)

After the ordinary post-resume observation, same-listener rebind, dedicated-HandlerThread experiment, and bounded queue poll identify a stall, the diagnostic performs exactly one manual update through the existing nativeVideoSourceUpdate operation. It then observes a five-second passive window without further manual updates. The passive window samples listener callbacks, native update counters, SurfaceTexture timestamps, RGBA presentations, and decoder metrics.

- If callback counts and presentations resume during the passive window, the single manual update may have stimulated or unblocked the ordinary callback-driven path. This is evidence of a wake-up/notification interaction, not proof of a specific Android framework defect.
- If callbacks remain flat but timestamps/native updates advance, progress is occurring without normal listener delivery.
- If callbacks, native updates, timestamps, and presentations all remain flat, one successful manual update did not restore the passive path.
- If the one manual update fails, its failure is reported separately.

No additional manual update is issued during the observation window. The probe remains diagnostic-only, runs only after a detected stall, does not alter MediaPlayer state or listener registration, and does not change normal playback behavior. No Java, JNI, native ABI, DEX, or Consumer implementation is changed by this diagnostic.


## Compact Engine diagnostic log export

The Engine settings expose a separate **Скопировать краткие диагностические логи** action. It copies a bounded text summary (maximum 9,000 characters) from the Engine diagnostic log buffer to the Android clipboard. The summary keeps build identity, diagnostic stages, PASS/FAIL and exception information, key video playback/resume/poll results, and EGL cleanup status. Repetitive per-second samples, frame counters, large decoder bundles, listener snapshots, and verbose sample arrays are omitted or collapsed. The existing full-log viewer and full-log copy action remain unchanged; use them when a deeper trace is required.


## Persistent MediaCodec loop backend

The optional revision-4 capability video.mediacodec_loop_backend adds a separate Engine-owned MediaCodecVideoEngine for video-only, muted chat wallpapers. It does not replace the existing MediaPlayer VideoEngine, its compatibility methods, or the MediaPlayer diagnostic suite.

The production backend owns one persistent MediaExtractor and one MediaCodec for the entire session. At end-of-track it seeks the same extractor to the previous sync sample, offsets the next pass onto a monotonically increasing presentation timeline, and continues the same decoder. Extractor-provided sample timestamps are preserved within each pass, including valid non-monotonic decode-order timestamps for B-frames; only the per-pass base offset is advanced beyond the previous pass's maximum queued PTS. It sends no EOS and performs no MediaCodec.flush() at the loop boundary. Audio tracks are intentionally not decoded.

The decoder worker queues input and explicitly paces output release against source presentation timestamps on a monotonic clock. The clock is anchored to the first decoded output, and pause duration is excluded from playback time. This explicit pacing is required because a SurfaceTexture consumer must not be assumed to throttle buffer release from MediaCodec's requested render timestamp alone. The worker does not perform SurfaceTexture or GLES work. The existing Engine frame pump continues to sample SurfaceTexture and convert OES to the ordinary RGBA output texture on the serialized renderer executor. Consumer callbacks remain notifications, and complete scene composition remains Consumer-owned through the typed Runtime API.

Pause stops the frame pump and stops queuing new samples while pending decoder output is drained without rendering. Resume continues the same extractor and decoder and shifts the presentation clock by the paused duration. Destroy cancels and joins the decoder worker before releasing codec, extractor and Surface resources. Renderer teardown releases all renderer-bound MediaCodecVideoEngine instances before closing the renderer.

This backend is opt-in. MediaPlayer remains the compatibility fallback when the capability is absent or MediaCodec setup fails. The new path must pass real-device loop-boundary, pause/resume, chat-switch, Surface-loss and unload validation before becoming the Consumer default. CI and host/static tests cannot prove device decoder continuity or visual quality.

The MediaPlayer compatibility path remains available and is still used when the optional MediaCodec capability is unavailable or decoder setup is rejected.
