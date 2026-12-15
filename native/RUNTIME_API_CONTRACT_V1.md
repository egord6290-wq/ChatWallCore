# ChatWallEngine Runtime API v1 — typed facade and resource ownership

## API identity and compatibility

The Runtime API keeps `api_version = 1` as its major compatibility line. The additive typed facade is published as `api_revision = 4` and is discovered through capability flags rather than by guessing which DEX methods exist.

A Consumer should request the API with its stable plugin ID:

```python
api = engine.get_runtime_api("chat_live_wallpapers_next")
assert api["api_version"] == 1
assert api["runtime"].supports("renderer.consumer_leases")
runtime = api["runtime"]
```

The typed facade exposes validated Python methods for renderer lifecycle, surfaces, textures, atomic and persistent scene composition, channel masks, GPU effects, custom shaders, video sources/sessions and prepared-asset cache operations. Revision 3 adds read-only `video_source_stats(video_engine_id)` and `video_frame_listener_stats(video_engine_id)` methods for diagnosing the legacy MediaPlayer session. Revision 4 adds a separate opt-in MediaCodec loop backend and read-only `video_media_codec_info`, `video_media_codec_stats`, and `video_media_codec_error` methods; the existing MediaPlayer methods and signatures remain unchanged. Array-based scene/effect/shader calls accept Java primitive arrays matching their declared element types. It does not expose Java `Method` instances, the implementation `Class`, or the secondary `ClassLoader`. Reflection lookup remains private to ChatWallEngine.

The no-argument `get_runtime_api()` result is a deprecated v1 compatibility surface. It retains `native_api`, `asset_api`, `video_api`, `core_class` and `class_loader` for existing Consumers during migration. These implementation details are not part of the stable typed contract and must not be used by new Consumers. Existing v1 method names and signatures are not removed by this revision.

## Capability flags

The typed facade currently advertises:

- `api.typed_facade`
- `api.capability_flags`
- `renderer.consumer_leases`
- `renderer.serial_executor`
- `renderer.atomic_scene`
- `renderer.surface_recovery`
- `texture.upload_and_composite`
- `scene.persistent_layers`
- `scene.groups`
- `effects.gpu_chain`
- `shader.custom`
- `mask.channel_sampling`
- `video.texture_bridge`
- `video.texture_bridge.diagnostics`
- `video.mediacodec_loop_backend`
- `asset_cache.adaptive_cpu_budget`

Consumers must check a capability before depending on an optional feature. Unknown capabilities are false. API version identifies the major contract; API revision describes additive surface growth.

## Consumer lease and resource ownership

A lease is acquired using the stable Consumer plugin ID (1–128 characters). Repeated acquisition for the same ID is idempotent. Renderers created through the typed facade are registered to that lease.

A renderer is the ownership root for its EGL session and every child GPU resource created inside that session: ordinary textures, render targets, video source OES/RGBA objects, and scene state. VideoEngine instances created through the lease are bound to one of its renderers. Scene layers/groups are renderer-scoped. Consumers cannot use a renderer ID that was not created by their facade.

Calling `runtime.close()` releases the lease. The Engine removes all owned renderers, clears their scene state, releases bound VideoEngine instances, and queues renderer cleanup on each renderer's own executor. Renderer teardown releases SurfaceTexture objects and detaches EGL; native session destruction releases session-owned GPU resources. `Renderer.detachSurface()` is idempotent: when its session is already absent, its Future completes successfully without issuing another native detach. Cleanup verifies the global live-texture count independently of the detach result, so an already-detached renderer cannot skip GPU teardown verification. Engine shutdown remains the final cleanup guard.

Consumers must call `runtime.close()` from their unload/teardown path. The facade also attempts best-effort cleanup from `__del__`, but garbage collection is not a deterministic lifecycle mechanism. A Consumer must not rely on it. The deprecated raw v1 reflection API is unscoped and does not provide lease ownership guarantees until that Consumer migrates.

The Engine tracks lease owner IDs and renderer counts for diagnostics. Resource handles remain opaque; a texture handle is valid only in the renderer/session that created it.

## Threading and frame contract

Each `NativeGraphics.Renderer` owns one single-thread executor named `ChatWallNativeRender`. Surface attach establishes the native EGL session on this executor. All EGL/GLES operations, SurfaceTexture `updateTexImage()`, video OES-to-RGBA conversion, texture uploads/draws, frame begin/end and detach are serialized through the same executor.

Methods that perform renderer work return Java `Future` objects. They are asynchronous submission results, not permission to block the Android UI thread. Consumers must not call `Future.get()` on the main/UI thread.

For a complete scene, use the facade's `render_scene(...)` operation. It submits frame-begin, ordered layer draws and frame-end as one indivisible renderer task. The low-level `frame_begin` and `frame_end` methods remain available for controlled single-producer workflows, but separate submissions from multiple callers can interleave and are not an atomic frame transaction.

The current `render_scene(...)` scene packet is limited to 1–16 ordered texture layers with per-layer geometry, rotation, opacity and fit mode. The Python facade submits the packet through one private Reflection invocation; the renderer executor performs one task, and the Android JNI bridge receives the complete primitive-array packet in one JNI entry. Native code validates the complete packet before beginning the frame, then executes the ordered native draws and presents once. This removes the per-layer Java-to-JNI crossing from the atomic scene path. Specialized tint, mask, blend, pivot and atlas operations remain available through their existing APIs; this first command-buffer revision does not silently replace or remove them.

MediaPlayer, MediaCodec and SurfaceTexture callbacks are notifications only. They never perform GLES work on the callback thread. The Engine coalesces notifications and schedules sampling/conversion on the renderer executor. A Consumer frame callback should submit its complete scene through the facade; it must not access EGL/GLES directly.

## CPU prepared-asset cache

The CPU Asset Cache starts with a 32 MiB working budget and may recover gradually to a 128 MiB maximum while the host is foregrounded. Recovery is spread over 45 seconds. Android memory-trim callbacks reduce the current budget and evict inactive entries; active chat leases remain protected. The cache does not allocate the full maximum eagerly.

This is separate from the Engine's GPU budget, per-texture allocation limits, render-target pool budget and video output target limit. The temporary 64 MiB CPU-cache override has been removed. Consumers should not set the global CPU budget directly; memory pressure and foreground lifecycle are managed by ChatWallEngine.

## Validation

- The extended GPU regression includes an 8-cycle on-device Consumer lease soak: create lease/renderer, attach EGL, allocate GPU texture/render target, delete a texture, detach Surface, release the lease, and verify EGL session count and owner registry return to baseline. A foreign Consumer is also rejected when it tries to use another lease's renderer ID.
- Java smoke test covers idempotent lease acquisition, owner validation, non-reused lease tokens and release.
- Asset cache smoke test covers the 32 MiB initial budget, 128 MiB maximum and gradual recovery.
- Engine static contract test checks the typed facade, capabilities, owner tracking, legacy compatibility and thread contract.
- The 8-cycle Consumer lease lifecycle regression has passed on a physical Android device. The native scene command-buffer path is a new change and must be rechecked on-device; CI and host/static tests do not establish device rendering correctness.


## Video pipeline diagnostics (revision 3)

When `video.texture_bridge.diagnostics` is true, a Consumer may read `video_source_stats(video_engine_id)` and `video_frame_listener_stats(video_engine_id)` for a VideoEngine it owns. The source-stat method returns a Java `Future<long[]>`; call `get()` only from a worker thread. The source snapshot preserves the existing first eleven fields and appends: `last_frame_interval_ns`, `last_timestamp_regression_gap_ns`, `max_timestamp_regression_gap_ns`, `last_timestamp_regression_realtime_ns`, `timestamp_before_regression_ns`, `timestamp_after_regression_ns`, and `last_frame_arrival_realtime_ns`. A timestamp regression is observed from `SurfaceTexture.getTimestamp()`; the gap is the wall-clock interval between the last distinct timestamp before the regression and the first distinct timestamp after it. It is diagnostic evidence, not proof by itself that MediaPlayer reached a file-loop boundary. The methods are read-only and do not call `updateTexImage()`, flush a decoder, seek, or alter playback.


The `video.texture_bridge.playback_position_diagnostics` capability identifies Engines that append MediaPlayer timing values to the listener snapshot. Consumers should check this flag before reading the appended fields. The revision-3 `video_frame_listener_stats(video_engine_id)` snapshot preserves its original 26 fields and appends three read-only MediaPlayer values: `duration_ms`, `current_position_ms`, and `is_playing` (1/0). Values are `-1` when the player is not prepared or the Android query is unavailable. The Java implementation copies callback counters while holding the VideoEngine monitor, then queries MediaPlayer outside that monitor so diagnostic sampling does not hold up SurfaceTexture callback delivery. These fields are observational only; they do not seek, pause, resume, or otherwise control playback.


## Persistent MediaCodec loop backend (revision 4)

The optional video.mediacodec_loop_backend capability exposes a separate Engine-owned MediaCodecVideoEngine. Consumers may select it when the capability is present; the existing MediaPlayer VideoEngine remains available as a compatibility fallback and its API, diagnostics and lifecycle are not replaced.

The backend is intentionally video-only and muted. It selects one video track, owns one MediaExtractor, one MediaCodec, and one Surface bound to the existing Engine-owned SurfaceTexture. At end-of-track it seeks the same extractor to the previous sync sample, advances the next pass onto a monotonically increasing presentation-time timeline, and continues feeding the same decoder. Extractor-provided sample timestamps are preserved within each pass, including valid non-monotonic decode-order timestamps for B-frames; only the per-pass base offset is advanced beyond the previous pass's maximum queued PTS. It does not queue EOS and does not call MediaCodec.flush() at a loop boundary. Audio tracks are not decoded.

The decoder worker only reads samples, queues codec input, and schedules codec output against a monotonic clock. SurfaceTexture sampling, OES-to-RGBA conversion and compositor work remain on the existing serialized NativeGraphics renderer executor and continuous frame pump. Consumer callbacks are posted as notifications; the Consumer still submits the complete scene through the typed Runtime facade.

Pause stops the Engine frame pump and stops feeding new samples while draining pending codec output without rendering it. Resume preserves the same extractor/decoder session and shifts the presentation clock by the paused duration. Destroy cancels and joins the decoder worker before releasing MediaCodec, MediaExtractor and Surface. Renderer teardown also releases every bound MediaCodecVideoEngine before closing the renderer.

The new backend is opt-in and must not become the Consumer default until real-device visual loop, pause/resume, chat-switch, Surface-loss and unload validation succeeds. CI verifies Java/DEX compilation and static lifecycle contracts only; it cannot establish gapless playback on a device decoder. The MediaPlayer fallback remains available if the capability is absent or MediaCodec session creation fails.
