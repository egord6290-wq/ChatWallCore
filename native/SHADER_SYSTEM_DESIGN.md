# Shader System Architecture

Status: architecture implemented; Shader Manager foundation and first GLES texture-pipeline integration are in progress/under validation.

## Goals

Build a renderer-owned, reusable shader-program system for ChatWallEngine. The first implementation target is the existing OpenGL ES renderer, preserving GLES 3.0 support and GLES 2.0 fallback.

The system must support built-in rendering pipelines and future independent Engine clients without coupling shader management to wallpapers, Telegram, ExteraGram, or a particular visual effect.

## Explicit non-goals

- Do not modify ChatLiveWallpapers to exercise or validate the Shader System.
- Do not add shader-specific GLES types, handles, or commands to renderer-neutral Graphics Core.
- Migrate existing renderer pipelines incrementally. The standard textured-quad pipeline is the first manager-backed integration; Gaussian blur remains unchanged until its own migration.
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
