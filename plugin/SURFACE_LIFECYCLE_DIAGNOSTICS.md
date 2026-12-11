# Surface lifecycle trace and preload wait diagnostics

This diagnostic document covers event-oriented logging and the serialized renderer operation queue in the production native still-image host. Renderer attach, redraw, detach, and destroy operations are ordered on one worker queue; redraw requests cannot run concurrently with teardown or be enqueued after its shutdown sentinel.

## Surface trace

Each host emits records with the prefix `SURFACE[NNNN]`. The sequence is local to one `_NativeStillWall` instance.

Common fields:

- `chat`: Telegram dialog ID supplied by the consumer.
- `renderer`: ChatWallEngine renderer handle.
- `generation`: current host generation used to reject stale queued work.
- `active`, `closed`, `valid`, `attached`: host/lifecycle flags.
- `surface`, `attached_surface`, `texture`: Android identity-hash values for correlating wrapper and SurfaceTexture instances. They are diagnostic identities, not durable IDs.
- `queued`: number of operations waiting in the host worker queue.
- `thread`: thread that emitted the event.

Important events include:

- `texture-available`, `surface-wrapper-created`, `surface-created-callback`, `surface-created-accepted`
- `attach-start`, `attach-complete`, `attach-or-first-render-error`
- `render-error`, `frame-presented`
- `texture-destroy-callback`, `texture-invalidated`, `surface-destroyed-callback`
- `detach-begin`, `native-detach-complete`, `native-detach-error`, `detach-complete`
- `pause-request`, `pause-invalidated`, `resume-request`, `host-detach-request`, `renderer-destroy-begin`

Detach records include a `reason` such as `texture-destroyed`, `surface-destroyed`, `pause`, `stale-attach`, or `renderer-destroy`.

The trace is emitted on lifecycle transitions and failures, not on every frame. It is intended to correlate a rendering error with the exact host generation, Android Surface objects, and detach reason. Redraws are serialized with lifecycle operations so a queued frame cannot call the native renderer after teardown.

## Asset preload lookup

The consumer logs one result per Engine cache lookup:

- `lookup hit`: a prepared Bitmap was returned; includes wait duration and poll count.
- `lookup stopped state=missing(0)`: no active/prepared entry was visible for this key at lookup time.
- `lookup stopped state=failed(4)`: the Engine recorded a decode/preload failure.
- `lookup timeout state=queued(1)`: work was still queued when the render path stopped waiting.
- `lookup timeout state=decoding(2)`: decode was still running when the render path stopped waiting.
- `lookup timeout state=unknown(-1)`: no state result was obtained before timeout.

State values are the AssetCacheManager contract: missing=0, queued=1, decoding=2, prepared=3, failed=4. A lookup timeout does not cancel the Engine job; the existing renderer fallback remains unchanged.

The existing first-frame PERF record remains authoritative for the selected bitmap source and total timings. These new records explain why an Engine cache hit or fallback occurred.

## Scope

- Production ChatLiveWallpapers consumer and ChatWallEngine Surface host only.
- CPU Asset Cache Manager implementation and policy are unchanged.
- Existing public native C ABI and JNI signatures remain unchanged; an additive private JNI session-state bridge exposes the internal lifecycle status to the Engine DEX. The private platform callback contract gains normalized failure classification.
- EGL loss moves the session into a terminal state. It is detached and recreated only against a still-valid Android Surface.
- The consumer discards old GPU handles and rebuilds textures from the retained CPU Bitmap cache; the CPU Asset Cache Manager policy is unchanged.
- A context-lost teardown skips GLES deletion calls and relies on EGL context destruction to release driver-owned resources.
- Legacy video, GIF and WebP paths are unchanged.
- No separate diagnostic/test kernel is included or modified.
