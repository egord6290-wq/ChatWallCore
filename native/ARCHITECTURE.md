# Native graphics architecture

## Current module boundaries

The native library is split into four layers. The split is intentionally incremental: the public graphics API and existing GLES rendering behavior remain unchanged while platform dependencies are moved behind private interfaces.

### Public graphics API

- `include/wlc_graphics.h` is the platform-independent C API for sessions, textures, layers, groups, render targets, and composition.
- `include/wlc_graphics_android.h` contains Android-only window attach/detach entry points. These are adapters around the public graphics API, not part of the platform-neutral surface.

### Graphics core

- `src/main/cpp/native_graphics.cpp` owns sessions, public texture handles, resource accounting, scene/compositor policy, and platform orchestration.
- Each session owns a `std::unique_ptr<WlcRendererBackend>` injected by the platform composition root through a backend factory.
- Independent texture operations, legacy RGBA preview upload/presentation, render targets, frame lifecycle, blur, and compositor packet execution call only the neutral backend contract. Graphics Core no longer includes GLES headers or calls GLES adapters directly.
- `native_graphics_android.cpp` is only the Android composition root: it selects the GLES renderer factory and attaches the platform returned by `wlc_android_egl_platform_create`. The dedicated Android/EGL adapter owns native-window acquisition, EGL initialization, callback wiring, and platform-context destruction; the renderer detects the current GLES version itself.

### Resource manager boundary

- `src/main/cpp/wlc_resource_manager.h` owns the per-session resource registry: independent texture metadata, render-target framebuffer handles, render-target pool entries, handle allocation, and GPU memory accounting.
- The manager is deliberately backend-command-free. It never calls GLES, activates contexts, or destroys GPU objects; the graphics core performs those operations on the owning render thread and commits the corresponding metadata changes.
- Active texture/scratch bytes and pooled render-target bytes share the existing 128 MiB session budget. The render-target pool remains limited to four entries and 32 MiB. Texture handles remain monotonic and are not recycled.
- Resource admission and storage replacement use overflow-safe budget checks. Pool take/cache operations update the pool ledger together with the metadata operation.

### GLES utility boundary

- `src/main/cpp/wlc_gles_shader.h/.cpp` owns shader compilation and program linking, including the fixed `aPosition`/`aTexCoord` attribute contract.
- The utility requires an already-current GLES context and returns program handles to its caller. `WlcGlesRendererSession` owns program lifetime, uniform lookup, vertex buffers, and renderer draw state; the graphics core does not manage GL programs or locations.
- Both the standard texture pipeline and Gaussian blur pipeline use this shared utility, so shader lifecycle/error handling is no longer duplicated in the core.

### GLES texture utility boundary

- Texture sampling application is centralized in `wlc_gles_texture_apply_sampling`. It validates the complete min/mag filter and S/T wrap descriptor before issuing GLES parameter calls. Accepted values remain NEAREST/LINEAR and CLAMP_TO_EDGE/REPEAT/MIRRORED_REPEAT; public API enum mapping and stored per-texture policy remain in the core. Independent texture and compositor mask draw paths share this validation boundary.

- `src/main/cpp/wlc_gles_texture.h/.cpp` provides low-level GLES texture commands. The unified `wlc_gles_texture_resource_adapter.h/.cpp` coordinates object creation/deletion, storage allocation/update, upload binding/pixel-store state, and sampler application as one private resource boundary.
- The helper operates only with an already-current GLES context on the render thread. The graphics core owns public texture IDs, registry metadata, and accounting; the GLES backend owns native texture object handles and their GPU lifecycle. The utility performs explicit bind/parameter commands and does not cache or restore texture state. Framebuffer attachment and draw submission remain separate boundaries.
- The utility is used by the presentation texture, independent textures, render-target storage, and Gaussian-blur scratch texture paths. It preserves the existing GLES formats and allocation-versus-update decisions.

### GLES buffer utility

- `src/main/cpp/wlc_gles_buffer.h/.cpp` owns buffer object creation/deletion, binding, storage allocation, and sub-data updates.
- The helper requires an already-current GLES context on the render thread. `WlcGlesRendererSession` owns vertex-buffer handles, layouts, upload timing, and draw submission policy.
- The presentation pipeline, compositor vertex updates, and Gaussian-blur quad uploads use this utility; the core no longer calls the GLES buffer-object API directly.

### GLES framebuffer utility

- `src/main/cpp/wlc_gles_framebuffer.h/.cpp` owns the low-level framebuffer object commands: creation/deletion, binding, color-texture attachment, and completeness queries.
- The helper requires an already-current GLES context on the render thread. It does not own render-target texture pairs, pooling, nesting, or GPU budget accounting.
- Blur scratch setup/passes continue to use this low-level utility directly. Render-target lifecycle sequences are orchestrated by the GLES render-target adapter.

### GLES texture-object adapter

- `src/main/cpp/wlc_gles_texture_object_adapter.h/.cpp` orchestrates independent GLES texture-object creation and rollback for a batch. It uses the existing low-level texture utility and checks the batch initialization error contract once after creation.
- Partial allocation failure deletes every object already created and zeroes the output handles. Batch deletion and single-object deletion are ownership-neutral wrappers; the adapter never registers public handles, changes resource accounting, or owns texture metadata.
- The graphics core retains the 16-handle admission limit, handle allocation, registry transactions, GPU budget, upload/storage policy, and render-target ownership.

### GLES pass-state adapter

- `src/main/cpp/wlc_gles_pass_state_adapter.h/.cpp` centralizes shared render-pass transitions: bind a framebuffer, set its viewport, disable blending, and clear the target; restoration binds the requested framebuffer and viewport with an explicit blend-reset policy.
- The frame and render-target adapters use the same command sequence while retaining their operation-specific error labels. The adapter emits commands explicitly and deliberately keeps no cached GL state or implicit state-query mechanism, avoiding desynchronization when another GLES path changes the context.
- It requires an already-current GLES context on the owning render thread. It owns no framebuffer/texture objects, session, render-target stack, surface dimensions, or presentation lifecycle.

### GLES render-target adapter
- `gles_render_target_adapter_smoke` compiles the production render-target and shared pass-state adapters against isolated host GLES stubs. It covers texture/FBO allocation failures, storage and completeness rollback, output-handle publication, explicit pair destruction, target begin/clear state, parent/default framebuffer restoration, viewport changes, GLsizei dimension-overflow rejection, and error propagation. The adapter rejects dimensions that cannot be represented by GLES `GLsizei` before issuing allocation or viewport commands.
- The smoke validates adapter command sequencing and rollback contracts only. It does not exercise real GLES framebuffer completeness, driver state, nested-target policy, resource pooling, or rendered pixels; nesting/pooling remain in Graphics Core and ResourceManager.


- `src/main/cpp/wlc_gles_render_target_adapter.h/.cpp` orchestrates GLES render-target resource operations: allocate RGBA8 texture storage, create and validate its framebuffer attachment, delegate begin/clear and parent/default target restoration to the shared pass-state adapter, and destroy a texture/framebuffer pair.
- The adapter requires an already-current GLES context on the owning render thread and reports errors through narrow callbacks. It does not own session state, resource handles, the active nesting stack, pool policy, or memory accounting.
- `ResourceManager` remains the owner of render-target metadata and pool accounting. `native_graphics.cpp` retains API validation, thread/frame checks, handle registration, budget admission, nesting order, and parent lookup.
- Texture ownership remains single and explicit: active render-target textures are released by the resource-registry teardown path, while the adapter releases both objects when a target is explicitly discarded or a pooled pair is destroyed.


### GLES Gaussian blur adapter

- `src/main/cpp/wlc_gles_blur_adapter.h/.cpp` owns the GLES implementation of the existing separable Gaussian blur: scratch RGBA8 texture/FBO creation and destruction, lazy shader program creation, cached locations, Gaussian weight generation, horizontal/vertical 13-tap passes, and default-target/viewport cleanup.
- The adapter requires an already-current GLES context on the owning render thread. It uses the existing GLES texture, framebuffer, shader, program, buffer, draw, and state utilities; it does not create a second low-level resource API.
- `WlcGlesRendererSession` owns the per-session blur state and scratch/program lifecycle. The graphics core retains public API validation, session/thread/frame checks, context activation, the 64 MiB per-scratch limit, shared 128 MiB session budget admission/accounting, texture update statistics, and performance logging.
- Existing behavior is preserved: RGBA8 independent textures only, radius 1–24, a separable 13-tap Gaussian kernel, two iterations for radii above 8, premultiplied-alpha sampling, and reusable dimension-matched scratch storage.
- The adapter does not change the public C API/JNI contract or the consumer plugin.


### GLES draw utility

- `src/main/cpp/wlc_gles_draw.h/.cpp` owns vertex-attribute activation/layout setup, `glDrawArrays` submission, and attribute cleanup.
- The utility consumes the currently bound array buffer but does not own or change its binding. `WlcGlesRendererSession` retains vertex-buffer ownership, geometry generation/upload, shader/uniform state, and draw submission policy.
- Both the simple texture presentation paths, Gaussian blur passes, and scene compositor use this shared draw utility. The core no longer calls GLES vertex-attribute or draw-array APIs directly.

### GLES program and uniform utility

- `src/main/cpp/wlc_gles_program.h/.cpp` owns program attribute/uniform lookup, program activation/deletion, and typed uniform submission.
- The utility requires an already-current GLES context on the render thread. Program handles and cached locations are owned by `WlcGlesRendererSession`.
- The renderer session uses this utility for the standard texture pipeline, Gaussian blur pipeline, and teardown. Graphics Core does not call GLES program/uniform APIs or own shader locations.
- This is a narrow GLES utility boundary, not a renderer-independent shader abstraction; shader source, program lifetime policy, and uniform-location caching remain inside the concrete GLES backend.

### GLES full-screen texture draw adapter

- `src/main/cpp/wlc_gles_texture_draw_adapter.h/.cpp` owns the GLES command sequence for the existing full-screen textured-quad presentation: viewport setup, standard pipeline activation, source texture binding, default presentation uniforms, blend disable, vertex layout/draw, and transient program/buffer unbinding.
- The adapter borrows the `WlcGlesTexturePipeline` owned by `WlcGlesRendererSession` and the selected texture object; it does not allocate or destroy either resource, upload pixels, query platform dimensions, or present the EGL surface.
- The renderer backend supplies viewport dimensions and invokes this adapter for independent texture and legacy RGBA preview presentation. Graphics Core does not call the adapter.
- The adapter keeps the existing full-screen quad, sampler/tint/alpha defaults, mask-disabled state, and blend behavior. Transient program and array-buffer bindings are released on both successful and failed draw submission.

### GLES renderer session resource owner

- `src/main/cpp/wlc_gles_renderer_session.h/.cpp` is the concrete GLES implementation of `WlcRendererBackend`. It owns the standard texture pipeline, blur resources, and backend callback adapters.
- `RenderSession` owns the renderer through `std::unique_ptr<WlcRendererBackend>`; the platform composition root supplies the selected backend factory.
- Independent texture operations, legacy RGBA preview upload/presentation, render-target lifecycle, frame lifecycle, blur execution, and compositor packet submission enter through backend methods. Concrete GLES types and GL object fields remain private to the backend.

### GLES frame and surface-presentation adapter

- `src/main/cpp/wlc_gles_frame_adapter.h/.cpp` owns the GLES command sequences for standalone surface clearing, compositor-frame initialization, and frame-presentation state cleanup.
- Standalone clear preserves stale-driver-error draining and checks viewport, clear-color, and clear commands independently. The adapter stops before EGL/platform buffer swap; the graphics core remains responsible for presenting the cleared surface.
- Compositor frame begin delegates the default-framebuffer bind, viewport, blend reset, and clear sequence to the shared GLES pass-state adapter. Frame presentation continues to release transient framebuffer/program/buffer bindings and preserve the existing post-present blend cleanup.
- The adapter requires an already-current GLES context on the owning render thread. Error checking and stale-error draining are supplied through explicit callbacks; it owns no session, render-target stack, EGL/Surface lifecycle, or platform swap.
- The graphics core retains session/thread/frame validation, render-target stack ownership, surface dimension lookup, platform buffer swapping, and logical frame-active state transitions. The renderer backend executes the GLES frame commands. Public C ABI/JNI and diagnostic scenarios remain unchanged.

### Compositor policy boundary

- `src/main/cpp/wlc_compositor_policy.h/.cpp` resolves the requested blend mode into a backend-neutral policy: shader mode, color/alpha factors, and whether separate alpha factors are required.
- It handles Normal/Additive/Multiply/Screen, premultiplied render-target sources, and the existing destination-render-target Normal alpha behavior. It has no GLES dependency and is covered by a host-compiled runtime smoke test in native CI plus a CMake compile target.
- The GLES compositor backend translates policy factors to GLES enums and submits them through `wlc_gles_state`; `native_graphics.cpp` supplies neutral packet and resource data.

### GLES fixed-function state utility

- `src/main/cpp/wlc_gles_state.h/.cpp` owns the core's viewport, pixel-store, active texture-unit, capability enable/disable, clear-color/clear, and blend-function commands.
- The utility is stateless and requires the caller's current GLES context on the render thread; it does not cache, restore, or implicitly reorder state.
- The concrete renderer backend chooses state values and command order. Graphics Core supplies neutral operation inputs; texture binding and sampling parameters remain inside the GLES backend boundary.
- The core no longer invokes these fixed-function state APIs directly.

### GLES failure contracts and shader-interface validation

- `wlc_gles_shader_validation.h` provides a small GLES-independent check for signed shader attribute/uniform locations. A location of `-1` means the requested symbol is unavailable and must never be converted to an unsigned vertex-attribute index.
- The standard texture pipeline, compositor adapter, and Gaussian blur adapter validate every required shader location before issuing draw or uniform commands. A failed blur interface deletes the unusable program and resets its cached locations while retaining independently owned scratch storage for normal session teardown.
- Render-target and compositor adapters require explicit error-check callbacks. Missing callbacks are a failed adapter contract, never an implicit successful GL check. Gaussian blur already follows this strict rule; scratch creation and execution now also require both error and diagnostic callbacks.
- `gles_shader_validation_smoke` exercises valid location zero, multiple valid locations, missing locations at each position, null input, and empty input as a host runtime test. Native CI runs it independently of Android/GPU availability.
- These checks do not change resource ownership, GLES command ordering, public C ABI/JNI, shader semantics, diagnostics, or Consumer behavior.

### Android/EGL platform adapter

- `src/main/cpp/wlc_android_egl_platform.h/.cpp` creates the concrete Android platform and returns it through the neutral `WlcGraphicsPlatform` callback table. It owns allocation, callback wiring, transfer of platform-context ownership, and failure cleanup before that ownership is transferred.
- `src/main/cpp/wlc_egl_backend.cpp` remains the lower-level EGL resource owner: native-window reference, EGL display/config/context/surface, ES3-to-ES2 fallback, buffer geometry, make-current, swap, dimensions, and EGL teardown.
- `native_graphics_android.cpp` now only validates the incoming window, configures logging, requests the platform adapter, and injects the selected renderer factory. It contains no EGL lifecycle callbacks or EGL object management.
- The core still invokes the neutral callbacks at the same lifecycle points. Renderer resources are released while the EGL context is current; the platform destroy callback then tears down EGL and releases the acquired native-window reference.
- `src/main/cpp/native_graphics_jni.cpp` remains the Java/Surface bridge. JNI and Android types must remain outside the graphics core.

### Private platform boundary

`include/wlc_graphics_internal.h` defines the private `WlcGraphicsPlatform` callback table. It intentionally contains no Android or EGL types.

The core takes ownership of `platform.context` when `wlc_graphics_internal_attach_platform` is called. It validates the complete callback contract and makes the platform context current before invoking the renderer factory or initializing a backend. The private C++ bridge also receives a `WlcRendererBackendFactory`; the Android composition root currently supplies the GLES factory. During teardown, `shutdown()` releases renderer resources while the context is current when possible; the renderer object is then destroyed before the platform `destroy` callback. A renderer destructor must therefore be context-independent, while `shutdown()` owns all graphics-API cleanup. The platform `destroy` callback is invoked exactly once on successful detach and on attach failure after ownership has been accepted. Host lifecycle smoke coverage verifies this ordering and failure cleanup against the actual core implementation.

## Thread and lifetime invariants

1. A session is owned by the thread that attaches it. Rendering, resource mutation, and detach must happen on that thread.
2. The platform callback context must remain valid until the core invokes `destroy`.
3. The platform adapter is responsible for making its graphics context current before the core performs GL work.
4. During teardown, the core attempts to make the context current, releases its GL resources when possible, and always invokes the platform destroy callback.
5. The Android adapter owns EGL and native-window lifetime. The core must never acquire, release, or retain an `ANativeWindow`.
6. The public C API and Android attach/detach signatures remain stable during this internal refactor.

## ResourceManager v1 device validation

A full on-device EGL regression sequence was completed against ChatWallEngine GLES core `0.26.5`. The diagnostic window used a fullscreen `SurfaceView` (990×2310); the EGL session attached successfully and all diagnostic stages completed.

### Resource accounting and texture lifecycle

- Verified R8, RG8, RGB8, and RGBA8 storage (1/2/3/4 bytes per pixel), visual sampling, same-size update reuse, and format-switch reallocation.
- Verified R8 grayscale/alpha interpretation, RG8 luminance-alpha interpretation, and red-channel mask selection.
- Created three independent texture handles; same-size update reused storage, dimension change reallocated storage, and explicit deletion reduced the live handle count.
- Verified the 16-handle session limit, rejection of the 17th create, safe rejection of double-delete and draw-after-delete, and automatic session teardown.
- Real Android content URI image decoded off the render thread (1080×2400 ARGB_8888, bounded decode), uploaded to an independent RGBA8 texture, and rendered through a persistent scene COVER layer.

### Render targets and memory budget

- Verified the shared 128 MiB session budget includes active render targets and cached pool entries. A request that would exceed the budget was rejected before GPU allocation, with statistics unchanged.
- Verified exact-size render-target pool reuse without repeated GPU allocation; pool remained bounded to four entries / 32 MiB.
- Verified nested RGBA8 render targets, transparent clears, premultiplied group output, parent-target restoration, four accepted nesting levels, rejection of a fifth level, and prevention of frame presentation while a render target is active.
- Verified group composition applies two independent masks to the completed offscreen group before blending the group as one texture.

### Compositor and scene regression

- Verified normal/additive/multiply/screen blending, independent R8 masks and all four mask-combination operations, texture sampling filters and wrap modes, GPU tint and alpha/luminance masking, and atlas inset/UV validation.
- Verified independent layer bounds, rotation, alpha, five 45-degree pivot positions, STRETCH/CONTAIN/COVER fit modes, and one-frame composition/presentation.
- Verified persistent scene layer IDs, parameter updates, reorder, removal, clear, nested groups (up to four levels), inherited opacity/visibility, reparenting, and cycle/depth guards.
- Diagnostic log reported all visual frames presented, including real-image rendering. This records successful presentation; it is not a substitute for a separate human review of captured screenshots.

### Teardown result

- After surface destruction and EGL detach, the native diagnostic reported zero remaining independent texture handles and zero active EGL sessions.
- All session-owned GPU texture handles were released. No EGL session leak was reported.

### Validation scope

This device run validates the ResourceManager integration and the exercised GLES paths on the tested Android device/runtime. It does not establish performance characteristics across all GPUs, drivers, Android versions, or devices. Native CI builds all Android ABIs. The standalone ResourceManager smoke remains a helper-level compile target. `graphics_resource_manager_integration_smoke` compiles the actual Graphics Core and exercises its public texture/render-target APIs through a fake renderer. It verifies transactional batch-create failure, upload failure without metadata mutation, same-storage updates versus reallocation, format changes, deletion failure rollback, the 16-handle registry behavior, the shared 128 MiB active-plus-pooled budget, exact-size pool reuse, the four-entry pool cap, and teardown of active and pooled resources. The smoke runs in Native CI without Android, EGL, or GPU access. The compositor blend-policy matrix is also compiled and executed as a host runtime smoke test.

## Compositor geometry and mask policy boundary

- `wlc_compositor_geometry.h/.cpp` computes normalized layer bounds, pivot-relative rotation, and atlas UV orientation into an interleaved clip-space vertex array. It has no GLES dependency.
- `wlc_compositor_mask_policy.h/.cpp` validates and resolves mask enablement, both channel interpretations, combine mode, and texture channel mode into a shader-facing policy. It has no GLES dependency.
- `native_graphics.cpp` builds the neutral policies and draw packet. Texture lookup and public render-thread ownership remain in the core; the GLES backend handles uniform/buffer submission and GPU command ordering.
- `compositor_geometry_mask_smoke` exercises normalized geometry, pivot/rotation, render-target UV flip, invalid bounds, mask mode combinations, and invalid mask configurations as a host runtime test.

## Compositor draw packet boundary

- `wlc_compositor_draw_packet.h/.cpp` atomically resolves geometry vertices, mask policy, blend policy, opacity, and tint into one backend-neutral layer packet.
- The packet intentionally contains no GLES enums, GL object names, EGL state, session pointers, or texture handles. The graphics backend still resolves resource handles, enforces render-thread ownership, binds textures, translates blend factors, uploads vertices/uniforms, and issues the draw.
- Failed packet construction leaves the caller's output unchanged.
- `compositor_draw_packet_smoke` validates combined geometry/mask/blend/tint state, premultiplied shader mode selection, second-mask-only compatibility, and rejection of invalid input.

## Immediate-mode compositor host integration

- The current native C ABI exposes an immediate-mode frame compositor: callers begin a frame, submit texture-layer draw calls, optionally nest render targets, and present once. It does not expose a retained scene graph or standalone native Scene Manager API.
- `graphics_compositor_integration_smoke` compiles the actual Graphics Core and drives those public operations through a fake renderer. It verifies frame-state guards, invalid-input rejection, layer packet/resource binding, two-mask configuration, all four blend modes, premultiplied render-target sampling, V-flipped render-target UVs, four-level target nesting, cycle rejection, parent/default framebuffer restoration, failed-begin rollback, failed-restore retry, draw failure propagation, swap failure handling, and session teardown.
- The smoke runs in Native CI without Android, EGL, or GPU access. It validates orchestration and policy handoff, not pixel output or GLES driver behavior.

## GLES Gaussian blur adapter host coverage

- `gles_blur_adapter_smoke` compiles the production blur adapter and shader-program builder against isolated host GLES stubs. It exercises shader compile/link failure cleanup, required attribute/uniform lookup, cached program reuse, scratch framebuffer completeness and rollback, horizontal/vertical pass ordering, one- versus two-iteration radius behavior, GL error/draw failure restoration, and idempotent resource teardown.
- The GLES calls are deterministic stubs: this verifies adapter orchestration and cleanup contracts, not actual driver shader compilation, rendered pixels, GPU synchronization, or performance. Android/GLES device validation remains separate.

## Gaussian blur host integration

- `graphics_blur_integration_smoke` compiles the actual Graphics Core and exercises the public in-place Gaussian blur API through a fake renderer. It covers radius and source validation, active-frame/thread-context guards, backend preparation and execution failures, scratch allocation/reuse on matching dimensions, scratch replacement on dimension changes, update-stat accounting, and release during session teardown.
- The smoke also verifies that blur scratch bytes share the existing 128 MiB session budget with independent textures and that budget rejection occurs before scratch/backend allocation. The test uses synthetic backend handles and does not allocate real GPU or 256 MiB pixel buffers.
- The smoke runs in Native CI without Android, EGL, or GPU access. It validates Graphics Core orchestration and accounting, not Gaussian pixel output, shader compilation, or GLES driver behavior.

## Renderer backend separation is now an active architecture goal

The renderer-neutral interface is implemented by the concrete `WlcGlesRendererSession`. Independent textures, legacy RGBA preview upload/presentation, render targets, frame lifecycle, blur, and compositor packet execution all route through that operation surface. Graphics Core owns only the abstract backend interface and contains no GLES headers, GL object types, or direct GLES adapter calls.

The platform attach contract now carries only platform lifecycle callbacks and the renderer factory; GLES version detection belongs to the concrete renderer. Further platform-boundary work can now focus on lifecycle ownership and callback semantics without leaking renderer-specific capability flags into Graphics Core. The backend contract smoke validates the renderer interface, while `graphics_session_lifecycle_smoke` compiles the actual Graphics Core on the host with a fake platform and fake renderer. It covers attach ordering, callback validation, context-current failure, renderer-factory/initialization failure, thread-affine detach, exactly-once platform destruction, and renderer-before-platform teardown. Vulkan is deferred to the long-term backlog and will be reconsidered only if a concrete product or technical need emerges.

The target must preserve GLES 3.0 with GLES 2.0 fallback, every current texture/compositor/blur/render-target behavior, memory accounting and pooling, render-thread affinity, deterministic cleanup, diagnostics, legacy media paths, and the public C ABI/JNI.


## Compositor command executor boundary

- `wlc_compositor_command_executor.h/.cpp` owns the backend-neutral command order for one resolved draw packet: begin, source/mask texture binding, uniform submission, blend application, geometry upload, draw, and finish.
- The executor validates required texture bindings before starting and invokes backend abort exactly once after any failure once begin succeeds.
- `WlcCompositorCommandSink` is the backend contract. The GLES sink is owned by `WlcGlesRendererSession` and maps ordered operations to the existing GLES utility layer; the executor itself contains no GLES headers, GL enums, or GPU handles.
- Host runtime smoke coverage verifies full command order, optional masks, missing-resource rejection before backend entry, and failure short-circuit/abort behavior.
- This is an execution boundary, not a second renderer: resource lookup, GL context/thread ownership, and actual GLES calls remain in the GLES adapter. Future backends can implement the same sink contract without changing packet resolution or command sequencing.


### GLES compositor adapter module

- `src/main/cpp/wlc_gles_compositor_adapter.h/.cpp` is the concrete GLES implementation of `WlcCompositorCommandSink`.
- It owns GLES command translation for compositor packet execution: texture-unit binding and sampling, uniform submission, blend-state application, vertex upload, triangle-strip draw, and cleanup.
- The adapter header is GLES-free. It receives session-owned GL object/uniform identifiers and narrow callbacks for context activation, pipeline readiness, and diagnostics; it does not own the session, program, buffer, textures, or EGL context.
- `native_graphics.cpp` performs scene/resource lookup and packet construction, then calls `WlcRendererBackend::drawCompositorPacket`. The concrete backend creates the GLES adapter context and invokes `wlc_compositor_execute_draw_packet`; the core no longer constructs a GLES compositor adapter.
- The adapter requires the session's owning render thread and current context. It preserves the existing source/mask texture units, sampling descriptors, blend factors, shader uniforms, vertex layout, and cleanup state.
- The backend-neutral executor remains independently host-tested. Android NDK builds compile the GLES adapter for each supported ABI.


### Unified GLES texture resource adapter

- `wlc_gles_texture_resource_adapter.h/.cpp` is the single private GLES boundary for independently managed texture objects and their storage: transactional batch creation/rollback, single/batch deletion, storage allocation versus same-size subimage update, upload binding and unpack alignment, and validated sampling application.
- Object and storage operations share one narrow error context and one render-thread/current-context contract. The adapter reports GL failures through callbacks and returns measured upload-command duration before error inspection.
- The graphics core retains public handles, registry transactions, neutral format/dimension validation, same-storage decisions, resource metadata, allocation/update counters, GPU budget admission, performance labels, and session lifetime. Backend format translation and GLES upload calls are inside `WlcGlesRendererSession`.
- The adapter does not own the session or ResourceManager and does not absorb render-target or Gaussian-blur scratch texture lifecycles. Those remain with their existing owners.
- `gles_texture_resource_smoke` compiles the production adapter against deterministic GLES wrapper stubs. It covers batch creation/rollback, idempotent deletion, allocation versus same-storage update, upload binding and unpack alignment, sampling validation, upload timing initialization, incomplete callback contracts, invalid handles/dimensions/pixels, and GL-error propagation for create, upload, and sampling paths. It verifies rejected operations issue no GL commands and that failed batch creation clears partially published handles.
- The smoke validates adapter orchestration and failure contracts, not actual driver uploads, texture contents, sampling output, GPU synchronization, or performance. Android NDK CI separately compiles the module for all supported ABIs.


### Android/EGL platform integration host coverage
- A controlled recovery-cycle case injects `EGL_CONTEXT_LOST` only through the host EGL stub, verifies that the terminal session rejects further rendering and is detached without GLES shutdown, then creates a fresh session against the same still-valid fake window and verifies a successful frame plus balanced EGL/window cleanup. This validates Engine-side classification, teardown, and reattachment orchestration; it does not simulate or validate an actual Android driver reset.
- `android_egl_platform_integration_smoke` compiles the production Android EGL platform adapter, EGL backend, and Graphics Core session lifecycle against isolated host declarations for EGL and `ANativeWindow`. It drives the real platform callbacks through Graphics Core attach/detach with a fake renderer and verifies context-current ordering, renderer initialization/shutdown/destruction before EGL surface/context/display teardown, native-window acquire/release balance, dimensions, buffer swap, ES3-to-ES2 context fallback, and rollback when window-surface creation fails.
- EGL and native-window calls are deterministic host stubs. This validates the production adapter boundary and resource-ordering contract, not Android's actual EGL driver, Surface lifecycle callbacks, context-loss behavior, rendered output, GPU synchronization, or performance. Device validation remains separate.

### GLES renderer session pipeline lifecycle host coverage
- `gles_renderer_session_pipeline_lifecycle_smoke` compiles the production `WlcGlesRendererSession` with the production textured-quad pipeline adapter, full-screen draw adapter, draw utility, and shader builder. It verifies renderer initialization and GLES 3/2 capability detection, lazy session-owned pipeline creation, repeated draw reuse, preview upload/draw through the same default texture, transient binding cleanup, shutdown deletion of program/VBO/default texture, idempotent shutdown, rejection of operations after shutdown, and clean reinitialization. Unrelated texture-resource, blur, render-target, frame, and compositor services are isolated behind deterministic host stubs.
- The smoke validates backend ownership and lifecycle orchestration with GLES stubs, not real driver behavior, rendered pixels, EGL context-loss handling on device, GPU synchronization, or performance. Device validation remains separate.

### GLES textured-quad pipeline adapter
- `gles_texture_pipeline_adapter_smoke` compiles the production pipeline adapter and shader-program builder against isolated host GLES stubs. It covers shader creation/compile/link failures, required attribute/uniform lookup, VBO/default-texture allocation rollback, GL-error cleanup, successful handle/location publication, idempotent ensure, partial-state recovery, and idempotent destruction. Every failed initialization now uses the full pipeline destroy/reset path so stale attribute and uniform locations cannot survive after the GL program is deleted.
- The smoke validates resource ownership and adapter failure sequencing, not real GPU shader compilation, driver-specific uniform optimization, rendered pixels, or performance. GLES 2.0/3.0 shader behavior remains subject to Android device validation.
- `gles_texture_pipeline_draw_integration_smoke` compiles the production texture pipeline, full-screen texture draw adapter, draw utility, and shader builder together. It initializes the real pipeline adapter, submits a draw using the published program/VBO/attribute/uniform locations, verifies viewport, texture binding, uniform defaults, vertex layout, draw mode/count, and transient program/buffer unbinding, then checks invalid-input rejection and GL-error propagation with cleanup. GLES stubs validate the cross-adapter command contract, not rendered pixels, actual driver behavior, or GPU performance.

- `wlc_gles_texture_pipeline_adapter.h/.cpp` owns creation and teardown of the session's standard textured-quad shader program, its required attribute/uniform locations, the static quad VBO, and the default texture object.
- The adapter preserves the existing vertex data/layout, shader sources and mask/channel/blend behavior. It reports shader diagnostics through narrow callbacks and validates the completed pipeline before publishing it as ready.
- Pipeline object handles and locations are grouped in `WlcGlesTexturePipeline`; the graphics session remains the lifecycle owner and destroys the bundle while its EGL context is current.
- `WlcGlesRendererSession` owns the pipeline and invokes it through backend draw operations. Graphics Core retains session/thread checks, public resource registries, and platform activation; legacy RGBA preview upload and presentation also enter through the neutral backend contract.
- Partial initialization is cleaned up transactionally. No public C ABI, JNI, Consumer, shader semantics, or rendering backend changes.


### GLES error adapter

- `wlc_gles_error_adapter.h/.cpp` owns the concrete GLES error-queue polling and draining operations used by native adapters.
- It reports formatted GL failures through narrow error/log callbacks; application error storage and logging remain owned by the graphics core.
- Frame stale-error cleanup and adapter error checks share this implementation, preserving the existing check-and-drain behavior and error message format.
- Host smoke coverage verifies clean queues, first-error reporting, draining of subsequent errors, explicit queue clearing, and incomplete callback rejection.
- `native_graphics.cpp` delegates GLES error inspection and clearing; it no longer calls `glGetError` directly.


### GLES texture pixel-format resolution adapter

- `wlc_gles_texture_format_adapter.h/.cpp` owns the GLES-specific mapping from the stable public pixel-format identifiers to sized internal format, external format, upload type, and bytes per pixel.
- The graphics core retains public enum validation, dimensions/size limits, session budget admission, and texture allocation/update accounting. GLES-version capability policy (R8/RG8 require ES3) is queried through `WlcRendererBackend::supportsPixelFormat`.
- The adapter does not perform GL calls, allocate resources, or own session state; it only resolves the backend format descriptor. Unsupported identifiers leave the caller's output unchanged.
- Host smoke coverage verifies RGBA8/RGB8/R8/RG8 mappings, byte sizes, upload type, null output, and invalid identifiers.
- Public C ABI/JNI, pixel layout semantics, upload ordering, and Consumer behavior remain unchanged.


### Backend-neutral resource registry types

- `wlc_graphics_resource_types.h` defines opaque backend texture/framebuffer handles and API-neutral texture sampling descriptors.
- `ResourceManager` stores only opaque handles, dimensions, format metadata, sampling choices, and budget/accounting data. It no longer includes GLES headers or stores GLES enum values.
- The compositor command contract carries the same neutral sampling descriptor. Backend sinks translate it at their own boundary.
- `wlc_gles_texture_sampling_adapter.h/.cpp` resolves filter and wrap choices to GLES constants. Both standalone texture operations and compositor sampling use this resolver through the GLES texture layer.
- Render-target pool bookkeeping remains backend-neutral; GLES handle narrowing occurs only when calling the concrete GLES render-target adapter.
- Host smoke coverage verifies default and alternate filter/wrap mappings, rejects invalid descriptors without mutating output, and keeps the existing resource-manager accounting test independent of GLES headers.
- This change does not alter public C ABI/JNI, texture sampling values, render-target pooling policy, GPU budgets, or rendering behavior.


## Graphics Core build-target boundary

- `wlc_graphics_core` is a standalone position-independent static target containing the public graphics API implementation, session/resource orchestration, ResourceManager, and backend-neutral compositor policy/packet execution. Its source list has no Android, JNI, EGL, or GLES implementation files and it builds without an Android SDK.
- `wlc_graphics` remains the single Android shared-library facade and retains the existing `libwlc_graphics.so` filename, public C ABI, and JNI entry points. It contains the Android/JNI/EGL composition root and the concrete GLES backend, and links `wlc_graphics_core` statically. This is a build/ownership boundary, not a second runtime shared library.
- The GLES backend is selected by the Android composition root and injected through `WlcRendererBackendFactory`. Graphics Core does not select GLES, inspect GL capabilities, or include Android/EGL/GLES headers.
- `wlc_graphics_core_host_smoke` links the actual CMake Core target and executes the existing production session-lifecycle smoke on the host. This proves that the Core target can be configured, compiled, linked, and exercised without Android/EGL/GLES stubs. Existing adapter and fake-renderer integration smokes remain in place.
- Existing public C API and JNI signatures remain compatible and exported from the final Android facade. The new session-state JNI entry point is an additive private bridge used by the Engine DEX; the platform/factory contract remains private.


## EGL session-loss and recovery contract

- The private platform boundary reports a neutral failure classification separately from its platform-specific numeric error: ordinary failure, Surface loss, or context loss. EGL constants remain inside the Android/EGL adapter.
- The GLES error adapter separately recognizes the `GL_CONTEXT_LOST` error token (`0x0507`) and reports it through a renderer-neutral terminal-failure callback. No GL/EGL constants enter Graphics Core; ordinary GLES errors retain their existing diagnostic path.
- GLES error checks stop querying the error queue immediately when context loss is observed, including while draining secondary errors. The pre-frame stale-error drain uses the same contract and aborts before issuing further GL commands if it finds context loss.
- GLES2 devices without a robustness extension do not gain synthetic context-loss detection: they continue to rely on the Android/EGL platform signal. If the driver exposes `GL_CONTEXT_LOST`, the same terminal path is used.
- A session that observes Surface/context loss from either the platform or GLES backend enters a terminal state. Core operations reject it until the owner detaches it; detach remains valid so ownership and session accounting can be completed.
- GPU cleanup is attempted only while the platform context can be made current. After a classified loss, the GLES backend is destroyed without issuing GL commands, then the EGL objects and acquired native-window reference are released.
- The Java renderer bridge serializes state queries and session recreation on its render executor. The Consumer may recreate only against a still-valid Android Surface. Every GPU handle from the previous context is discarded and rebuilt from the retained CPU Bitmap cache; CPU asset caching and media pipelines are unchanged.
- Host EGL integration coverage distinguishes context loss from Surface loss, verifies terminal operation rejection, and checks that teardown releases EGL/window ownership without calling renderer GPU shutdown after loss. Real-device recovery still requires Android Surface/driver validation.

## Graphics Core integration coverage

The host CMake test suite links the same `wlc_graphics_core` static target that the Android facade consumes. Session lifecycle, ResourceManager integration, compositor packet/frame integration, and blur/resource-budget integration tests therefore exercise the compiled Core archive rather than recompiling a parallel source list in the CI shell. These tests use a fake renderer and fake platform callbacks; they validate Core orchestration and contracts, not actual GPU driver behavior. GLES adapter tests remain separate and continue to compile the concrete adapter units against their focused test doubles.


## GLES Shader Manager foundation

- `wlc_gles_shader_manager.h/.cpp` introduces a renderer-owned manager intended to be embedded in one `WlcGlesRendererSession`; it is not process-global and is not exposed through Graphics Core or the public C API.
- Descriptors provide stable ID/revision, explicit GLES 2.0 and GLES 3.0 source variants, attribute bindings, and typed required/optional uniform declarations. The active renderer profile is selected by the concrete GLES backend; there is no implicit source rewriting or fallback substitution.
- Resolution uses the existing compile/link utility with descriptor-provided attribute bindings, then resolves and validates interface locations once. The existing two-attribute builder remains source-compatible and preserves the `aPosition=0` / `aTexCoord=1` contract used by current pipelines.
- Program records are session-local and carry opaque manager handles plus the EGL context generation. The bounded cache uses an exact descriptor identity (including source contents, revision, profile, bindings, and uniform declarations) and deterministic least-recently-used eviction.
- Typed uniform writes are accepted only for the declared type and only after the matching manager handle has been bound. Supported initial types are int, float, vec2, vec4, and float arrays; matrix/sampler convenience types can be added when a concrete pipeline requires them.
- Normal release/eviction and healthy-context shutdown delete GL programs on the owning render thread. Context invalidation clears records without issuing GLES calls; a fresh context generation must be initialized before programs can be rebuilt. The manager destructor is intentionally context-independent, so the session owner must call `shutdown(true)` before EGL teardown or `shutdown(false)` after loss.
- `gles_shader_manager_smoke` compiles the production manager, shader builder, and program utility against isolated host GLES declarations. It covers descriptor resolution/cache hits, typed uniform checks, bounded LRU eviction, required-uniform failure cleanup, stale-handle rejection, and context invalidation without GL deletion. It validates ownership and command sequencing only, not real driver compilation or rendered pixels.
- Existing texture and Gaussian-blur pipelines are not migrated in this foundation change; their program ownership and rendered behavior remain unchanged. The next integration step will migrate one existing pipeline at a time after the manager contract is validated.


## Shader Manager renderer-session lifecycle

- Each `WlcGlesRendererSession` owns exactly one `WlcGlesShaderManager`. The manager is initialized only after the platform EGL/GLES context is current and the renderer has detected its GLES profile.
- A monotonically allocated process-local context generation is assigned to each renderer initialization. Shader handles and cached programs remain scoped to that manager/session and generation; they are not transferable between sessions.
- The manager receives only renderer-owned error callbacks. GLES error classification remains in the existing GLES error adapter, and the renderer's context-loss callback marks the session locally terminal before forwarding the platform-neutral terminal signal to Graphics Core.
- The standard textured-quad pipeline now resolves its GLES2/GLES3 program descriptor, attribute bindings, and typed uniform interface through the session Shader Manager. The manager owns the cached GL program; the pipeline retains only its internal opaque handle plus the renderer-local GL bindings needed by the existing draw/compositor adapters. Both adapters bind/unbind through the manager while preserving their established draw and uniform command sequence.
- Healthy shutdown releases blur resources, releases the texture pipeline's manager handle while the owning context is current, then shuts down any remaining manager records before EGL teardown. If context loss has been observed, manager invalidation and pipeline rollback clear CPU-side records without issuing GLES deletion or unbind commands.
- Graphics Core remains unaware of Shader Manager types and GLES handles. Its existing terminal-session behavior continues to prevent later renderer operations after context loss; its context-independent renderer destruction remains safe when it skips `shutdown()`.
- The renderer-session lifecycle smoke now covers per-session manager initialization, descriptor resolution and cache reuse, typed uniform submission, healthy-context program cleanup, fresh generation after reinitialization, and context-loss invalidation without program deletion. This is host-stub lifecycle coverage, not driver compilation or device rendering validation.
- The standard texture pipeline and its compositor/full-screen draw consumers now use the Shader Manager for program resolution, cache ownership, binding, and teardown. Gaussian blur deliberately remains on its existing path for a separate migration step. The manager-backed texture pipeline host smoke verifies GLES2/GLES3 descriptor selection, interface publication, idempotent ensure, binding state, and manager-owned program release; the existing adapter smoke continues to cover its standalone compatibility path.
