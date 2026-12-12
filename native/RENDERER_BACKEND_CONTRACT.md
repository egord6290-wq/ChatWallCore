# Renderer Backend Contract

## Status and scope

This document defines the target boundary for fully separating the GLES renderer from the graphics core. It is the contract for the staged migration; it does not introduce Vulkan or change the public C ABI/JNI.

The first implementation remains GLES 3.0 with the existing GLES 2.0 fallback. The Android/EGL platform adapter remains a separate layer and continues to own the native window, EGL display/config/context/surface, buffer geometry, surface dimensions, swap, and teardown.

## Target ownership

### Graphics Core

The core owns renderer-independent application and graphics policy:

- Public C API validation and stable public identifiers.
- Session registry, owner-thread checks, frame state, render-target nesting order, and scene/layer state.
- ResourceManager: texture metadata, opaque backend handles, allocation/update statistics, render-target pool policy, and GPU memory accounting.
- Format/dimension/size validation and backend capability decisions.
- Geometry, mask, blend, and draw-packet policy.
- Operation ordering and state transitions that are meaningful independently of a rendering API.
- Error/log routing and stable public-facing diagnostics.
- Calling the platform lifecycle hooks and the selected renderer backend in a deterministic order.

The core must not include GLES/EGL headers, use GL scalar/object types or constants, store shader locations/programs/VBOs, narrow opaque handles to native GL names, or call wlc_gles_* implementation functions.

### Renderer Backend Interface

The interface is a compact set of meaningful renderer operations, not a one-to-one wrapper around GL calls. Its responsibilities are grouped by lifecycle and workload:

1. **Backend lifecycle and capabilities**
   - Initialize renderer-owned state while the platform context is ready.
   - Report supported pixel formats and relevant renderer capabilities.
   - Release all renderer-owned resources before the platform context is destroyed.
2. **Texture resources**
   - Create and destroy batches of independent textures transactionally.
   - Upload/update storage from a neutral pixel-format descriptor and preserve upload timing.
   - Apply the neutral min/mag filter and wrap descriptor.
   - Draw a texture through the standard full-screen presentation path using the supplied neutral sampling descriptor.
3. **Render targets**
   - Create/destroy the backend texture + framebuffer pair as one renderer operation.
   - Begin a target and restore the requested parent/default target.
   - Receive dimensions and clear color as values; do not own public target IDs, nesting policy, pooling, or memory accounting.
4. **Frame and presentation**
   - Clear the surface, begin a compositor frame, prepare transient renderer state for presentation, and finish post-presentation cleanup.
   - Do not own Android Surface/EGL swap or surface dimensions. The platform layer supplies dimensions and performs the swap.
5. **Composition**
   - Consume the existing backend-neutral draw packet and resource bindings.
   - Own shader/program/VBO/uniform state and translate neutral geometry, sampling, masks, tint, and blend policy into backend commands.
6. **Blur**
   - Own the implementation-specific blur pipeline and scratch GPU objects. `prepareBlurScratch` is called only after the core admits the requested byte size; `releaseBlurResources` runs before independent texture teardown while the platform context is current.
   - Preserve the existing separable 13-tap Gaussian behavior, radius range, iteration policy, premultiplied-alpha behavior, timing fields, and reuse/resize semantics.
   - The core remains responsible for API validation, scratch memory admission/accounting, and public texture statistics.

Backend operations assume the platform has established the required execution context for the current operation. No backend method may retain borrowed pixel buffers or caller-owned packet data after it returns.

### Android/EGL Platform

The platform layer remains independent from renderer implementation details. It owns Android/EGL objects and lifecycle, supplies surface dimensions and presentation, and establishes the execution context before renderer initialization and each backend operation. It must not own renderer programs, buffers, textures, framebuffers, scene state, or renderer policy.

The platform attach contract does not carry GLES-specific capability flags. Once the platform has made its context current, the selected renderer backend detects the capabilities of that context itself. The Android composition root therefore does not include GLES headers or inspect GL_VERSION.

## Current dependency inventory

The following responsibilities are now implemented behind `WlcRendererBackend` by `WlcGlesRendererSession`:

- GLES texture batch creation/deletion, format resolution, upload, sampling, and full-screen independent-texture draw.
- Render-target texture/framebuffer creation, destruction, begin, and restore operations.
- Surface clear, compositor frame begin, transient state preparation, and post-present cleanup.
- Blur scratch resize/release and Gaussian blur execution.
- Compositor adapter construction, shader/VBO/uniform state, and opaque-handle conversion.

The platform/backend composition boundary is now split as follows:

- `native_graphics_android.cpp` is the composition root. It selects the GLES renderer factory and attaches the neutral platform returned by `wlc_android_egl_platform_create`.
- `wlc_android_egl_platform.h/.cpp` owns creation of the `WlcGraphicsPlatform` callback table, callback wiring, platform-context ownership transfer, and adapter-level failure cleanup.
- `wlc_egl_backend.cpp` owns the native-window reference and EGL display/config/context/surface lifecycle, including the existing ES3-to-ES2 fallback, buffer geometry, make-current, swap, dimensions, and teardown.
- After the platform has made its context current, `WlcGlesRendererSession` queries its own GLES version. No GLES-specific capability flag crosses the platform attach contract.

The following responsibilities intentionally stay in the core:

- Session lookup, owner-thread validation, API argument checks, and frame-active checks.
- Public texture handle allocation and registration.
- ResourceManager accounting, the 16-handle limit, 64 MiB per-texture limit, 128 MiB session budget, four-entry/32 MiB render-target pool, and nesting-depth limit.
- Scene/layer lookup, geometry/mask/blend policy construction, draw-packet construction, and public render-target stack order.
- Surface dimensions and platform swap orchestration, until a separately reviewed platform contract changes them.
- Upload/update statistics and performance labels, with measured backend upload/blur timings returned as neutral values.

## Handle and data rules

- Backend texture/framebuffer handles remain opaque 64-bit values from creation through destruction. The core must never assume they are GLuints or encode renderer object semantics in them.
- Public WlcTextureId values remain core-owned, monotonic IDs and are never reused.
- Pixel formats cross the boundary as the existing stable WlcPixelFormat values. The core owns the neutral bytes-per-pixel semantics used for validation and budget accounting; the GLES backend owns only the translation to GL internal format, external format, and upload type. Backend capability checks (for example, R8/RG8 availability on ES3) remain inside the backend.
- Sampling crosses the boundary as WlcTextureSampling; GLES constants remain inside the GLES backend.
- Render-target creation returns both opaque handles as one result so the backend can clean up partial allocation transactionally.
- Compositor input remains WlcCompositorDrawPacket plus WlcCompositorDrawResources; no GL names, uniform locations, or shader-specific values may be added to these neutral structures.
- Error strings and timing values cross as ordinary strings/numbers. No EGL/GLES error enums escape the concrete backend.

## Lifecycle and failure invariants

1. Platform initialization succeeds before renderer initialization begins.
2. Renderer-owned resources are destroyed while the platform execution context is still valid.
3. The core owns public resource registration and accounting; a backend failure must not publish partially created handles.
4. Batch creation is all-or-nothing. On failure, every object created by that batch is destroyed and output handles are cleared.
5. A failed operation leaves core metadata/accounting unchanged unless the operation's existing contract explicitly commits partial progress.
6. Render-target begin/end preserves the existing stack commit rules: only commit a push/pop after the backend confirms the corresponding transition.
7. Every backend operation executes on the session's owning render thread.
8. No implicit GL state cache or hidden state query is introduced as part of the extraction; GLES command ordering and cleanup remain explicit.
9. Backend teardown is idempotent and safe after partial initialization.
10. Platform destruction runs even if renderer teardown reports failure.

## Migration sequence

1. [Complete] Define the neutral renderer contract and add host smoke coverage for the interface.
2. [Complete] Implement the concrete GLES backend and move session pipeline/blur ownership behind it.
3. [Complete] Route independent texture creation, deletion, upload, sampling, and draw through the backend.
4. [Complete] Route render-target lifecycle, frame lifecycle, compositor packet execution, and blur through the backend.
5. [Complete] Inject the backend through the abstract interface, move legacy preview upload/presentation behind neutral methods, and remove GLES headers/types from the graphics core.
6. [In progress] Add host fake-backend tests that exercise core lifecycle, resource transactions, frame ordering, target nesting, and failure paths without a GPU.
7. Run all native ABI builds, DEX/Engine/Consumer packaging checks, and artifact-content guards.
8. On the real Android device, run Quick EGL and Extended GPU Regression separately. Also verify the legacy video/GIF/WebP path and both diagnostics in the final .plugin.

Each migration PR must remain small enough to review, preserve all existing behavior, and be Draft by default. No PR is merged without explicit user approval.

## Diagnostic-only forced GLES2 attach

The production `wlc_graphics_attach_window` path remains automatic: it prefers an ES3 context and falls back to ES2 only when ES3 creation is unavailable. The private JNI diagnostic entry point `nativeAttachSurfaceGles2Diagnostic` uses `wlc_graphics_attach_window_gles2_diagnostic` and requests client version 2 from the Android EGL platform.

Forced mode selects an ES2-capable EGL config and creates an ES2 context directly. It does not probe ES3 and must fail explicitly if the ES2 config or context cannot be created; it must never silently fall back to ES3. EGL display, context, window surface, and native-window references continue to be owned and released by the existing platform/session lifecycle.

The diagnostic consumer must detach its current session and release all session-local GPU handles before switching profiles. After the forced GLES2 session is detached, the consumer may reattach the same renderer and Surface through the unchanged automatic path. Texture, render-target, and shader handles are context/session-local and must be recreated after each attach. No EGL handles or Android window types are exposed through the public C API or passed across the DEX/JNI boundary.


## Platform context diagnostics

The private `WlcGraphicsPlatform` contract may expose an optional `get_diagnostics` callback. Graphics Core invokes it only after the platform has made its context current, then appends the returned snapshot to the existing internal renderer-context diagnostics. The Android EGL adapter reports the requested client version, `eglQueryContext(EGL_CONTEXT_CLIENT_VERSION)`, current display/context/draw/read-surface identity, EGL vendor/version/extensions, selected config ID/renderable type/native visual ID, and native-window dimensions/format before and after the existing buffer-geometry operation. This is diagnostic-only: automatic production context selection and the forced-ES2 diagnostic attach policy are unchanged.
