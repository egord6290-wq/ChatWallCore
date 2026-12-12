# Video Texture Bridge v1

## Status

Proposed additive Engine capability. This document defines the ownership and lifecycle contract before native/API implementation. It does not claim that video playback is implemented.

## Goal

Feed decoded Android video frames into the existing ChatWallEngine compositor as ordinary Engine-owned RGBA textures. Video must not be presented as a separate Android view or as an independent overlay above the Engine surface.

## Ownership

- ChatWallEngine owns the external GPU texture, SurfaceTexture, Surface, frame handoff, conversion target, and all EGL/GLES work.
- VideoEngine owns MediaPlayer configuration and playback state. It writes decoded frames only to the Engine-provided Surface.
- Consumer owns media assignment, chat identity, user settings, and chat lifecycle signals. It never creates SurfaceTexture/Surface, accesses EGL/GLES, or draws video itself.
- Native Core owns external-texture allocation, frame conversion, resource accounting, and publication of the resulting ordinary texture.
- The OES texture is private to the video-source implementation. It is not exposed as a regular WlcTextureId and cannot be passed to ordinary sampler2D draw operations.

## Frame pipeline

1. The Engine render session allocates a GL_TEXTURE_EXTERNAL_OES texture while its EGL context is current.
2. Engine creates the matching SurfaceTexture on the renderer's serialized render thread and binds a MediaPlayer Surface to it.
3. MediaPlayer decodes into that Surface. Frame-available notifications are coalesced and submitted to the same renderer executor; decoder callbacks never issue GLES calls.
4. A single render-thread transaction makes the owning EGL context current, calls SurfaceTexture.updateTexImage(), reads its 4x4 transform matrix, and blits the external image into an Engine-owned RGBA8 texture.
5. The RGBA8 texture enters the existing Engine scene/compositor path. Effects, masks, blending, blur, and future glass composition therefore operate on the same ordinary texture contract as static assets.
6. Presentation and frame scheduling remain Engine-owned. Consumer only starts, pauses, resumes, or releases a video session through Runtime API.

## Synchronization and backpressure

- All EGL/GLES and SurfaceTexture.updateTexImage() operations are serialized on the owning NativeGraphics.Renderer executor.
- Frame-available callbacks are notifications, not a frame queue. Multiple pending notifications may be coalesced; the newest decoded frame is sampled.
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
