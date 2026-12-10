# Shader System Architecture

Status: Shader Manager, texture pipeline, Gaussian Blur, linear Effects execution, custom shader registry/reflection, and the internal GLES custom-pass path are integrated. Built-in Color Adjust and the existing Shader Lab modes are device-validated on Redmi Note 14 4G / Android 16. The additive custom-shader Runtime API now supports descriptor registration/lookup/release and copied typed snapshots for single-pass execution. Custom GLSL still requires isolated Shader Lab validation on real GLES3 and GLES2 contexts.

## Goals

Build a renderer-owned, reusable shader-program system for ChatWallEngine. The first implementation target is the existing OpenGL ES renderer, preserving GLES 3.0 support and GLES 2.0 fallback.

The system must support built-in rendering pipelines and future independent Engine clients without coupling shader management to wallpapers, Telegram, ExteraGram, or a particular visual effect.

## Explicit non-goals

- Do not modify ChatLiveWallpapers to exercise or validate the Shader System.
- Do not add shader-specific GLES types, handles, or commands to renderer-neutral Graphics Core.
- Migrate existing renderer pipelines incrementally. The standard textured-quad pipeline and Gaussian Blur are manager-backed; additional effect composition is staged separately.
- Do not introduce a public C ABI or JNI change until the internal ownership and lifecycle contracts are implemented and covered.
- Do not add Vulkan now. It remains a long-term option only if a concrete product or technical need appears.
- Do not remove or combine the Quick EGL diagnostic and Extended GPU Regression.

## Existing foundation

The current GLES backend already has:
- `wlc_gles_shader.h/.cpp` for shader compilation and program linking.
- `wlc_gles_program.h/.cpp` for program activation/deletion, attribute and uniform lookup, and typed uniform submission.
- `wlc_gles_shader_validation.h` for signed attribute/uniform location validation.
- Per-session program ownership in `WlcGlesRendererSession`.
- Existing texture and Gaussian-blur pipelines that compile programs and retain their required locations.

The new system should consolidate and generalize these capabilities rather than create a parallel GL command layer. Existing pipelines remain behaviorally unchanged while migration is incremental.

## Ownership and module boundaries

### Graphics Core

Graphics Core remains renderer-neutral. It owns session orchestration, render-thread validation, public resource policy, and the neutral renderer contract. It must not know about GLSL source, GL program names, uniform locations, or GLES shader compilation.

### Renderer backend

The concrete renderer owns all API-specific shader resources. For GLES:
- A per-session `WlcGlesShaderManager` (name provisional) owns program records and the GLES program cache.
- Program creation, linking, reflection, uniform writes, and destruction happen only on the owning render thread with the EGL context current.
- The manager is part of the GLES renderer session lifetime, not a process-global singleton.
- The renderer owns the shader manager and passes narrow callbacks/context explicitly; shader utilities do not reach into global state.

A future renderer backend may implement the same higher-level shader concepts using its own API without importing GLES headers into Graphics Core.

### Engine plugin and consumers

ChatWallEngine remains the reusable plugin and owns the native renderer implementation plus its supported Engine API.

ChatLiveWallpapers remains a consumer and is not used as a Shader System test harness.

A separate **Shader Lab** plugin will consume ChatWallEngine through its public runtime API and contain only its own UI, demo scenes, and test controls. The runtime API exposes only validated high-level renderer operations (including tint and channel interpretation); it does not expose raw GL program names, uniform locations, or renderer-session internals. Shader Lab must not embed another copy of Engine DEX or native libraries, and must not depend on ChatLiveWallpapers.

## Core concepts

### Shader descriptor

A stable descriptor identifies a logical shader program and contains or resolves:
- stable program ID and revision;
- vertex and fragment source variants;
- required attribute bindings;
- expected uniform interface and value types;
- supported renderer/profile requirements;
- optional compile-time defines.

Source ownership remains CPU-side and survives EGL context loss. Initial built-in sources may be compiled into the Engine library. External/user shader loading is not required for the foundation and must not be assumed by the API.

### Shader program instance

A program instance is a context-local GPU resource created from a descriptor. It contains:
- opaque backend program handle;
- resolved attribute locations;
- resolved uniform locations and declared types;
- descriptor/source identity and profile key;
- context generation in which it was created;
- validation/diagnostic state.

Raw GLuint values never cross the renderer boundary or public Engine API.

### Shader manager and cache

The manager provides explicit operations to resolve/create, find, bind, update typed uniforms, release, and invalidate programs.

The initial cache is per renderer session and keyed by a deterministic identity derived from source contents/revision, compile-time defines, shader profile, and attribute-binding contract. It must not share GL program objects between EGL contexts, sessions, or devices.

The cache must have explicit bounds and deterministic eviction/release behavior. Cache hits reuse the program and reflected locations; they must not repeat compilation or location lookup. The first implementation should use a small bounded cache with simple ownership rules rather than introduce a generalized asset database.

### Uniform interface

Uniforms are declared by name and type in the descriptor and resolved once after successful link. Updates use typed operations (scalar, vector, matrix, sampler, and array forms only when implemented and validated).

A missing required uniform or a type mismatch fails program validation. Optional uniforms may be absent only when the descriptor explicitly marks them optional. A location of -1 is never converted to an unsigned index or submitted as a valid location.

Uniform values are supplied per draw/pass; the manager does not silently retain arbitrary GL state across unrelated pipelines. Any CPU-side default values belong to the descriptor or caller-owned material/parameter block, not to an implicit global state cache.

### Custom shader descriptor registry foundation

The first internal custom-shader foundation is deliberately CPU-only:

- `WlcCustomShaderRegistry` is owned by each `WlcGlesRendererSession`; it stores deep copies of the logical descriptor, both fragment-profile source strings, and typed parameter metadata.
- Registration validates the `custom.<namespace>.<name>` ID, positive revision, per-profile and combined UTF-8 source limits, parameter count/name uniqueness, supported parameter types, finite defaults, and inclusive bounds.
- Identical ID/revision/content registration is idempotent. The same ID/revision with different content is rejected; a new revision may coexist without replacing the old descriptor.
- Registry IDs are monotonically allocated and are not reused after unregister. The registry remains intact when the EGL context is lost and is cleared only when the renderer session is shut down.
- Both source variants are token-checked at registration: exactly one Engine-owned `uniform sampler2D uTexture` and one correctly typed `uParam_<name>` per parameter are required.
- Arrays, uniform blocks, comma declarations, unknown/reserved uniform names, duplicate declarations, missing parameters, extra samplers, and mismatched parameter types are rejected.
- The CPU binding builder maps the Engine sampler and each `uParam_<name>` to a typed binding with its stable parameter index.
- The registry remains CPU-only and never compiles or executes source itself. The additive trusted-consumer Runtime API reaches it through the render-thread bridge; actual compilation and execution remain in the GLES adapter.

### Linked uniform reflection

After a program links, the GLES Shader Manager enumerates active uniforms with `glGetActiveUniform` and validates each declared uniform against the driver's linked interface before publishing a cache record:

- `Int` accepts only GL integer uniforms; `Sampler2D` is a distinct Engine-owned binding and accepts only GL sampler2D. `Float`, `Vec2`, and `Vec4` require their exact GLES types.
- Float-array declarations carry an expected element count; the linked array length must match exactly, and updates cannot exceed that length.
- The driver-reported `name[0]` form for arrays is normalized to the descriptor's base name.
- Missing required uniforms, type mismatches, and array-size mismatches delete the partial program while the context is healthy and never enter the cache.
- Strict custom-interface mode rejects every linked active uniform that is not explicitly declared in the Shader Manager descriptor; duplicate reflected names are rejected as malformed reflection.
- Reflection failures are checked through the renderer's existing context/error callback before further GL work.

This foundation hardens all current Shader Manager clients, including the textured-quad and Gaussian Blur programs. Strict reflection and the cached typed binding map are now used by the internal custom-pass adapter to compile and execute registered source variants.

## Shader profiles and compatibility

- GLES 2.0 / GLSL ES 1.00 is the mandatory fallback profile.
- GLES 3.0 / GLSL ES 3.00 may be selected when supported.
- A descriptor must provide a valid source variant for the selected profile or fail with a clear diagnostic.
- Do not silently rewrite arbitrary shader source. Profile selection is explicit and deterministic.
- Capability detection stays in the concrete renderer; renderer-neutral Core receives no GLES version flags.

## Lifecycle and context loss

1. A shader program is created only while its owning session context is current.
2. Successful compile/link is followed by required-interface validation before the program is published to the cache.
3. Any partial failure deletes every shader/program object created during that attempt while the context is valid.
4. Normal release deletes the GL program on the render thread with the context current.
5. On Surface/EGL context loss, program handles and locations become invalid immediately. The manager invalidates the entire context-local cache without issuing GL deletion calls against the lost context.
6. CPU descriptors/source remain available. After a new session/context is attached, programs are lazily rebuilt from those descriptors and their interfaces are revalidated.
7. A context generation is attached to every program record so stale handles cannot be reused after recovery.
8. Session teardown releases programs before EGL teardown when the context is current; the manager destructor itself must remain context-independent.

## Diagnostics and failure behavior

Diagnostics should distinguish source/descriptor errors, shader compilation failure, link failure, required-interface failure, cache hit/miss/eviction, stale-generation access, and context-loss invalidation.

Errors use the existing renderer/session callback contract. A context-lost result is terminal for the current session and must stop further GLES commands. Ordinary compile/link/interface failures remain recoverable operation failures and must not be misclassified as context loss.

## Testing strategy

### Host tests

Use isolated GLES stubs to verify manager policy and command sequencing:
- descriptor validation and profile selection;
- compile/link success and every partial-failure cleanup path;
- required/optional attribute and uniform validation;
- typed uniform dispatch and invalid type/location rejection;
- deterministic cache keys, hit/miss behavior, bounds, eviction, and release;
- context-generation invalidation without GL deletion after loss;
- lazy recreation after a new context generation;
- thread/context precondition and error propagation.

Host stubs validate ownership and call sequences, not real driver compilation or rendered pixels.

### Android/GPU validation

Use Shader Lab, not ChatLiveWallpapers, for on-device visual checks. Begin with simple, isolated effects (for example: solid color, texture tint, grayscale, and UV distortion) and a small source image or generated test texture.

Validate GLES 3.0 and GLES 2.0 fallback where available, compile/link diagnostics, uniform updates, switching effects, Surface recreation, and context-loss recovery. Distinguish normal Surface recreation from an actual EGL/GL context-loss test.

## Incremental delivery plan

1. **Architecture and contracts** — this document; settle ownership, descriptors, cache identity, uniform validation, profiles, and lifecycle.
2. **Shader Manager foundation** — implement bounded per-session program records/cache and strict failure cleanup on top of existing GLES utilities; add host stub tests.
3. **Pipeline integration** — the standard textured-quad program is resolved, cached, bound, and released through the per-session Shader Manager. Its GLES2 and GLES3 sources preserve the existing shader semantics; the compositor/full-screen draw adapters keep their current geometry and uniform submission paths. Gaussian blur remains on its existing implementation for a later isolated migration.
4. **Engine API surface** — expose existing validated texture-shader operations through the Engine runtime API additively. Keep raw GL handles, program names, and uniform locations private; no JNI/C ABI expansion is needed for operations already present in the DEX bridge.
5. **Shader Lab** — create a separate minimal plugin consuming the Engine runtime API, with tint/channel effects and lifecycle diagnostics. No dependency on ChatLiveWallpapers.
6. **Broader shader library** — add additional built-in shader programs and effect composition only after the manager and test client are stable.

Each stage is independently testable. No stage may remove existing rendering behavior, diagnostics, media paths, or public API compatibility.

## Acceptance criteria for the foundation

- Ownership is per GLES renderer session and context-local.
- Graphics Core remains free of GLES/GLSL dependencies.
- The standard texture pipeline is manager-backed without changing its draw semantics; Gaussian blur retains its previous implementation and behavior.
- GLES 3.0 and GLES 2.0 fallback are both represented in the descriptor/profile model.
- Context loss invalidates handles without issuing GL deletion calls on a lost context.
- Host tests cover deterministic manager policy and failure cleanup before Shader Lab is used.
- Shader Lab is a separate Engine consumer; ChatLiveWallpapers is untouched by shader experiments.


## Texture channel interpretation contract

The standard GLES texture pipeline exposes stable channel modes through the validated Engine draw API:

- Mode 0: preserve the sampled RGBA color.
- Mode 1: display the source red channel as opaque grayscale.
- Mode 2: preserve the original RGB channels and replace alpha with the source red channel.
- Mode 3: display source red as grayscale and use source green as alpha (legacy channel-combination behavior).
- Mode 4: display source red as opaque grayscale, intended for inspecting an alpha mask without blending it into the background.

Mode 2 must not replace RGB with white or grayscale. The shader applies the selected interpretation before the existing tint, opacity, mask, and blend policy. The native API accepts channel modes 0..4; mask-channel selection remains 0..3. GLES 2.0 and GLES 3.0 shader variants must implement identical channel semantics.


## Alpha Preview Java bridge validation fix

- Source channel interpretation mode 4 (opaque red-channel preview) is accepted by the C ABI, GLES texture shader, and compositor policy.
- The Java `NativeGraphics` facade must apply the same 0..4 range for both single-mask and multi-mask texture draws. Mask channel selectors and mask combine modes remain 0..3.
- A stale Java-side 0..3 guard returned `false` before JNI without setting native `last_error`, which produced an empty Shader Lab failure message. The guard is now centralized and covered by a host smoke test for accepted modes 0..4 and rejected values outside that range.
- ChatWallCore DEX version advances independently to 0.25.0; Native Core remains 0.35.2 because no native binary behavior changed in this fix.


## Gaussian blur Shader Manager migration

- The existing separable 13-tap Gaussian blur is represented by a stable built-in descriptor with explicit GLES 2.0 and GLES 3.0 source variants and typed declarations for sampler, texel size, direction, radius, and seven weights.
- Each renderer session resolves and caches the blur program through its existing Shader Manager. Program lifetime is released through the manager on healthy teardown; context-loss teardown continues to invalidate manager records without issuing GLES deletion calls.
- The blur adapter retains ownership of its framebuffer and scratch texture. The 13-tap sampling kernel, premultiplied-alpha handling, radius/iteration policy, pass order, timing fields, and destination accounting are unchanged.
- Uniform submission uses the manager's typed API; no direct program compilation, program deletion, or raw uniform submission remains in the blur adapter.
- Host smoke exercises shader compile/link/interface failures, cache reuse, typed uniform dispatch, one- and two-iteration passes, failure cleanup, and manager-owned program release. Host coverage does not replace device-side GLES2/GLES3 visual validation.


## Multi-pass Effects Layer architecture

### Purpose and scope

The Effects Layer composes multiple built-in shader operations into one ordered GPU effect chain. It is the next stage after the Shader Manager and the first manager-backed texture and Gaussian Blur pipelines. The initial implementation is an internal Engine capability exercised only through the isolated Shader Lab consumer.

The first delivery is deliberately bounded:
- Support ordered passes over one source texture, with an explicit output.
- Reuse the existing built-in texture, channel, tint, and Gaussian Blur operations where their semantics fit.
- Add a small number of deterministic pass descriptors; do not expose arbitrary GLSL or a user shader editor.
- Keep GLES 2.0 as the mandatory fallback and GLES 3.0 as the preferred profile when supported.
- Keep the existing single-pass APIs and wallpaper/media paths unchanged.

### Ownership boundaries

- **Graphics Core** remains renderer-neutral. It may validate neutral resource handles, dimensions, frame state, and resource budgets, but must not know shader IDs, GLSL, uniforms, or GLES pass commands.
- **GLES renderer session** owns the Effects Layer executor, per-session Shader Manager references, and context-local intermediate GPU resources. The executor runs only on the owning render thread while the session context is current.
- **Shader Manager** remains the sole owner of shader program records. Effect passes refer to opaque manager handles or stable built-in descriptors; they never own or delete GL program objects.
- **Render-target adapter** remains responsible for GLES framebuffer/texture object operations. The Effects Layer schedules passes and leases intermediate targets through an explicit resource contract; it must not duplicate low-level framebuffer code.
- **Shader Lab** remains a thin consumer of validated Engine operations. It must not receive raw GL names, locations, shader-manager handles, or internal renderer objects.

### Pass and chain model

A pass is an immutable execution description containing:
- a stable built-in effect ID and revision;
- a validated parameter block with explicit types and finite/range-checked values;
- an input texture reference;
- an output target reference and dimensions;
- sampling and alpha/color-space expectations required by that built-in effect.

A chain is an ordered list of passes with a single declared source and final output. The first implementation does not need a general-purpose graph, branching, cycles, or user-authored nodes. Linear chains cover the immediate requirement and keep scheduling deterministic.

Each pass consumes the previous pass output. Intermediate outputs alternate between two compatible scratch targets (ping-pong) when more than one pass is required. A pass must never sample from the texture currently attached as its own output framebuffer. The source remains immutable unless an existing API explicitly documents in-place mutation; chain execution must not silently overwrite the caller's source.

### Resource and state rules

- Intermediate targets must use the existing render-target allocation, validation, and accounting policy; do not create an untracked second GPU memory budget.
- Respect the existing per-session 128 MiB GPU resource budget and render-target pool limits. If the required chain cannot reserve its intermediates, fail before drawing and leave the source and caller-visible output unchanged.
- Validate dimensions, formats, pass count, parameter values, and all input/output handles before the first pass.
- Acquire/prepare all required intermediates transactionally. Roll back every successfully acquired target if preparation fails.
- Bind each output target with its own viewport, execute exactly one pass, and restore the parent/default framebuffer and viewport on every success and failure path.
- Do not depend on implicit GL state left by a previous pass. Each pass explicitly binds its shader, uniforms, texture units, sampling policy, target, viewport, and blend policy.
- Keep alpha handling explicit. Existing premultiplied-alpha Gaussian Blur behavior must remain unchanged; effect composition must not accidentally mix premultiplied and straight-alpha assumptions.
- Context loss invalidates all context-local intermediate resources and shader handles without issuing GLES deletion calls against a lost context. CPU-side built-in descriptors and chain descriptions remain recoverable.

### Failure contract

A chain is atomic from the caller's perspective: validation and resource reservation happen before the first draw; on a pass failure, no partial output is published as the completed result. The executor reports the failing pass ID and stage (target acquisition, shader resolution, bind/uniform setup, draw, or target restoration). Context loss is terminal for the current renderer session and aborts all remaining passes immediately. Ordinary shader or target failures remain recoverable operation failures.

### Initial built-in sequence and validation

The first on-device chain should be simple and diagnostic:
1. Normal texture pass.
2. Tint pass with fixed, visibly non-neutral parameters.
3. Gaussian Blur pass.
4. Final output pass.

A second chain should include Alpha Preview followed by Blur to verify that channel interpretation and alpha behavior are explicit rather than inherited accidentally. Shader Lab must retain one immutable calibration source texture across mode/chain switches so that input mutation cannot hide pipeline errors.

Host coverage should use fake renderer/resource operations to verify validation, ordered pass execution, ping-pong selection, transactional target acquisition, cleanup, restoration on every failure point, and context-loss abort. GLES-stub coverage should verify concrete target/pass command sequencing. Host tests do not claim real driver correctness or visual output; Shader Lab device runs provide that evidence.

### Delivery stages

1. **Architecture and contracts** — this section; define linear chain semantics, renderer ownership, target/resource accounting, state restoration, failure behavior, and test boundaries.
2. **Effects executor foundation** — internal linear pass model and deterministic executor, with fake-renderer host tests. No public API or Shader Lab UI changes yet.
3. **GLES pass integration** — execute manager-backed built-in passes using existing Render Target and draw adapters; add GLES-stub sequencing/rollback tests.
4. **Validated Engine API** — expose only a bounded high-level chain operation or named built-in presets. Keep raw shader/program state private; avoid arbitrary source injection.
5. **Shader Lab chain controls** — add named test chains and pass-by-pass diagnostics. Continue using the isolated plugin, not ChatLiveWallpapers.
6. **Additional built-ins** — only after chain lifecycle, resource accounting, and device validation are stable.

No stage may remove existing one-pass operations, blur behavior, media paths, diagnostics, or public API compatibility.


## Effects Executor foundation

The first implementation stage adds an internal bounded linear executor without wiring it into the GLES renderer or public Engine API.

- A chain contains 1–8 immutable pass descriptors with stable IDs/revisions and up to 16 finite float parameters per pass.
- Source and final output are caller-owned; the executor never mutates or releases them.
- Before the first pass, the executor transactionally acquires up to two chain ping-pong targets plus at most one auxiliary target requested by a composite pass. All targets use source dimensions. Auxiliary targets are reserved separately and never become chain outputs; the final pass writes to the caller-provided output.
- Acquired targets are validated for nonzero handles, matching dimensions, and non-aliasing with the source, final output, and one another. Each pass declares its bounded auxiliary target requirement before admission.
- No pass starts unless all required intermediates are ready.
- On a pass failure, parent framebuffer/viewport restoration is attempted, every acquired intermediate is released, and no output texture is published.
- Parent restoration failure also prevents output publication.
- The executor is renderer-operation agnostic: callbacks perform target acquisition/release, pass execution, and parent restoration. It does not import GLES or enter renderer-neutral Graphics Core.
- Host smoke covers one- and three-pass execution, ping-pong order, transactional acquisition failure, pass failure cleanup, restoration failure, and invalid parameter rejection.

This foundation does not yet execute actual shaders. The GLES adapter binds executor callbacks to the renderer session's Shader Manager and standard textured-quad pipeline. Texture origin is explicit neutral resource metadata: uploaded Bitmap/RGBA textures use Android top-left pixel orientation, while framebuffer-backed Render Targets use GL-native bottom-left origin. The Effects executor propagates the source origin into the first pass and marks every intermediate output as a Render Target for subsequent passes. The GLES adapter selects the corresponding UV buffer per input; the ordinary texture draw API likewise selects Render-Target geometry when ResourceManager identifies the source as a Render Target. This keeps both Bitmap→Render Target and Render Target→Render Target chains upright without relying on a global UV convention. Intermediate target acquire/release are injected by the Graphics Core/Resource Manager caller; target begin/restore use the existing Render Target adapter. The built-ins are `normal`, `tint`, and `gaussian_blur`. Gaussian Blur declares one auxiliary target, performs a horizontal draw into that ResourceManager-owned scratch target, then a vertical draw into the pass output. Its source is never attached to a framebuffer or modified. The existing legacy in-place blur API remains unchanged.


## GLES Effects pass integration

The first GLES integration stage adds a renderer-session-only execution path. It reuses the session-owned Shader Manager and standard textured-quad pipeline, and delegates intermediate target allocation, binding, and restoration to the existing GLES Render Target adapter.

- The initial supported built-ins are `normal` (zero parameters) and `tint` (four finite RGBA multipliers).
- Every pass explicitly binds its output framebuffer/viewport, shader, input texture, sampler, neutral mask/channel/blend state, tint, and Render-Target-origin vertex buffer. This avoids applying the Android Bitmap upload UV flip to framebuffer-backed textures.
- Intermediate target acquisition/release is injected by the caller through Resource Manager callbacks. The GLES adapter does not allocate or own scratch targets and cannot bypass the shared 128 MiB session budget or target pool.
- Context-loss checks prevent parent restoration or target deletion from issuing GLES commands after the session is lost.
- The final output target and source texture remain caller-owned.
- This is an internal renderer-session method only. No public C ABI, JNI, Engine runtime API, Shader Lab UI, or Consumer behavior changes in this stage.

At this stage, Gaussian Blur was initially deferred because the legacy blur adapter writes its vertical pass back into the source texture. The destination-preserving composite pass described below resolves that limitation without changing the existing legacy blur path.


## Destination-preserving Gaussian Blur Effects pass

The Effects pass contract now supports at most one auxiliary target per pass, admitted transactionally alongside the chain ping-pong targets. This is used by the composite `gaussian_blur` built-in:

- Parameters: one finite integer radius in the inclusive range 1–24.
- The executor reserves one auxiliary ResourceManager target before the first draw. It is not used as a chain output and is released with the other intermediates on every exit.
- The GLES blur adapter draws the horizontal 13-tap pass from the immutable input texture into the auxiliary target, then draws the vertical pass from that auxiliary texture into the pass output target.
- The input/source texture is never attached to a framebuffer. The output texture is caller-owned and is not deleted or reallocated by the blur adapter.
- The blur shader program remains owned by the session Shader Manager. The existing legacy in-place Gaussian Blur entry point and its scratch allocation/accounting remain unchanged.
- Host smoke validates auxiliary target reservation/rollback and that the destination-preserving adapter draws to the supplied scratch and output framebuffers without attaching or writing to the source texture.

This makes a chain such as `normal → tint → gaussian_blur → output` structurally possible while preserving Resource Manager ownership and the shared GPU budget. Runtime API exposure and Shader Lab controls remain separate stages.


## Validated Engine Runtime Effects API

The bounded built-in chain is now reachable from the standalone ChatWallEngine runtime API without exposing shader source, GL program handles, framebuffer handles, JNI entry points, or the renderer's internal Shader Manager.

- Runtime API version remains 1; the new method is additive.
- ChatWallCore DEX 0.26.0 exposes `nativeExecuteEffects(rendererId, sourceTexture, outputTarget, passTypes, parameters)`.
- ChatWallEngine runtime API exposes `execute_effects`, `create_render_target`, and `draw_texture` through the existing `native_api` map.
- `passTypes` contains 1–8 integer built-ins: 0 = normal, 1 = tint, 2 = Gaussian Blur.
- `parameters` contains exactly four finite floats per pass. Normal consumes none; tint consumes RGBA in [0,1]; Gaussian Blur consumes the first value as an integer radius in [1,24].
- The caller creates a same-size RGBA8 output Render Target. Source and output must be distinct. Execution is serialized on the renderer's owning thread and is rejected while a frame or nested render target is active.
- Resource Manager admits every chain and auxiliary target before the first draw, reuses exact-size pooled targets, and charges active and pooled bytes to the existing 128 MiB session budget (with the existing 32 MiB / four-entry pool cap).
- A successful execution updates the caller-owned output target's update counter. The chain does not present or swap the window; the caller can draw the output target explicitly.
- The private JNI bridge is additive. The public Graphics Core C ABI remains unchanged, and the Consumer plugin does not acquire a graphics dependency.

No arbitrary GLSL source or custom program injection is part of this API. Additional built-ins and higher-level presets remain separate, versioned additions.


## Internal custom GLSL Effects pass execution

The native implementation connects the session-owned custom descriptor registry, strict GLES Shader Manager interface validation, and the existing linear Effects executor. The GLES pass remains an Engine-owned renderer operation; the consumer-facing bridge is described in the following section.

- `WlcEffectsPass` carries a session-scoped opaque custom descriptor ID and a const typed parameter snapshot. Existing built-in pass fields and their meanings remain unchanged.
- `WlcGlesRendererSession` injects its own CPU-only registry into the GLES Effects adapter. The adapter rejects stale IDs, ID/revision mismatches, built-in/custom payload mixing, and auxiliary-target requests for custom shaders.
- The GLES adapter constructs a temporary Shader Manager descriptor from the registry-owned source variants and typed uniform binding metadata. It always supplies the Engine-owned full-screen vertex shader and fixed `aPosition` / `aTexCoord` bindings, enables strict active-uniform reflection, and resolves through the existing per-session LRU cache.
- Each pass binds only the Engine source sampler and declared `uParam_*` values. Float, Int, Vec2, and Vec4 use their matching Shader Manager setters. An omitted snapshot selects descriptor defaults; a supplied snapshot must be complete, correctly typed, finite, and within inclusive bounds.
- All custom passes are preflighted before Effects scratch-target acquisition or the first draw. Source/output texture aliasing is rejected. Each pass writes to the executor-selected output Render Target and the executor restores the parent framebuffer/viewport and releases scratch targets through its existing lifecycle.
- The custom path uses the same Bitmap-versus-Render-Target UV selection as built-in Effects passes. It does not create, retain, or expose GLES objects outside the renderer session.
- A dedicated GLES host integration smoke covers GLES3 and GLES2 source selection, reflected sampler and all typed uniforms, program cache reuse across repeated passes, distinct per-pass snapshots, default values, two-pass ping-pong, target release/restoration, and invalid-range rejection before GPU work.

Host stubs prove command sequencing and contract enforcement, not driver compilation or rendered pixel correctness.

## Custom-shader Runtime API v1

The additive Runtime API exposes a narrow trusted-consumer surface through NativeGraphics.Renderer and the ChatWallCore static bridge:

- registerCustomShader accepts stable descriptor ID/revision, GLES2 and GLES3 fragment sources, and parallel parameter metadata arrays. Parameter types are Float, Int, Vec2, and Vec4; each descriptor is limited to 16 parameters. Bounds are represented by per-parameter flags and component-wise arrays.
- Registration executes on the renderer's single render thread. The JNI adapter checks source byte lengths and exact array dimensions before constructing the descriptor. The session-owned registry deep-copies both sources and metadata; no Java array or caller buffer is retained.
- hasCustomShader checks the opaque session-scoped ID and exact revision. unregisterCustomShader releases every cached Shader Manager program for that descriptor revision before removing its registry record.
- executeCustomShader writes one custom pass into a caller-owned same-size RGBA8 Render Target. Null snapshot arrays select descriptor defaults. Otherwise, Java clones the supplied type/float/int arrays before queueing; JNI copies them into bounded stack storage, and the GLES Effects adapter validates the complete snapshot before any intermediate-target acquisition or draw.
- The Runtime API does not expose GLES program handles, uniform locations, raw registry IDs outside the opaque session token, or any consumer-owned GL resources. It does not yet expose custom shaders as members of a public multi-pass chain.
- These operations are additive to Runtime API v1. The public Graphics Core C ABI is unchanged; only the private Engine JNI bridge is extended.

Java host smoke coverage validates descriptor/snapshot array shapes, limits, ID syntax, duplicate names, and non-finite values. Native CI compiles the new bridge for all supported ABIs and runs the custom GLES integration smoke. No real-device validation of arbitrary custom GLSL is claimed yet; the next stage is the isolated Shader Lab consumer, followed by GLES3 and GLES2 device checks.
