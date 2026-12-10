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
   - Draw a texture through the standard full-screen presentation path.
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
   - Own the implementation-specific blur pipeline and scratch GPU objects.
   - Preserve the existing separable 13-tap Gaussian behavior, radius range, iteration policy, premultiplied-alpha behavior, timing fields, and reuse/resize semantics.
   - The core remains responsible for API validation, scratch memory admission/accounting, and public texture statistics.

Backend operations assume the platform has established the required execution context for the current operation. No backend method may retain borrowed pixel buffers or caller-owned packet data after it returns.

### Android/EGL Platform

The platform layer remains independent from renderer implementation details. It owns Android/EGL objects and lifecycle, supplies surface dimensions and presentation, and reports the context version selected by its ES3-to-ES2 fallback. It must not own renderer programs, buffers, textures, framebuffers, scene state, or renderer policy.

The current native_graphics_android.cpp queries GL_VERSION only to determine ES3 support. That capability must move to the EGL/platform capability result so that the platform adapter does not need GLES headers merely to report the context version.

## Current dependency inventory

The following concrete GLES responsibilities are still orchestrated by native_graphics.cpp or the session owner and must move behind the renderer interface:

- `WlcGlesRendererSession` owns `WlcGlesTexturePipeline` (shader program, vertex buffer, default texture, and shader locations) and `WlcGlesBlurState` (cached shader/scratch objects). `RenderSession` no longer stores either concrete structure directly.
- GLES error queue clearing and error-context callbacks.
- Texture batch creation/deletion, format resolution, upload, and sampling application.
- Full-screen textured-quad drawing and texture-pipeline initialization/destruction.
- Render-target texture/framebuffer creation, destruction, begin, and restore operations.
- Surface clear, compositor frame begin, transient state preparation, and post-present cleanup.
- Blur scratch create/destroy and blur execution.
- Construction of WlcGlesCompositorContext, extraction of GL program/VBO/uniform identifiers, and direct construction of WlcGlesCompositorAdapter.
- Conversion of ResourceManager's opaque 64-bit handles to GLuint.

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

1. Freeze this interface and add host tests for neutral data, failure atomicity, and lifecycle ordering.
2. [In progress] Move renderer-owned pipeline/blur state out of RenderSession and establish a GLES session owner. Next, implement the complete GLES backend behind `WlcRendererBackend` and migrate the remaining operations.
3. Route texture resource creation, upload, sampling, and full-screen draw through the interface.
4. Route render-target lifecycle, frame lifecycle, compositor packet execution, and blur through the interface.
5. Remove GLES headers, types, constants, and direct GLES adapter calls from the graphics core. Keep GLES implementation files in a distinct backend target/module.
6. Add a host fake backend that exercises the core's lifecycle, resource transactions, frame ordering, target nesting, and failure paths without a GPU.
7. Run all native ABI builds, DEX/Engine/Consumer packaging checks, and artifact-content guards.
8. On the real Android device, run Quick EGL and Extended GPU Regression separately. Also verify the legacy video/GIF/WebP path and both diagnostics in the final .plugin.

Each migration PR must remain small enough to review, preserve all existing behavior, and be Draft by default. No PR is merged without explicit user approval.
