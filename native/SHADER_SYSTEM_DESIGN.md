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

A separate **Shader Lab** plugin (`plugin/shader_lab.py`) consumes ChatWallEngine through its public runtime API. It owns only its UI, generated test texture, Surface lifecycle, and demo controls. The runtime API exposes validated high-level renderer operations (including tint and channel interpretation); it does not expose raw GL program names, uniform locations, or renderer-session internals. Shader Lab does not embed Engine DEX/native libraries and does not depend on ChatLiveWallpapers.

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

Use Shader Lab, not ChatLiveWallpapers, for on-device visual checks. The first isolated lab build uses a generated 256x256 test texture and exercises normal textured drawing, GPU tint, grayscale channel interpretation, and red-channel-to-alpha. Arbitrary GLSL, UV distortion, and user-provided shader sources are not exposed by this initial consumer.

Validate GLES 3.0 and GLES 2.0 fallback where available, compile/link diagnostics, uniform updates, switching effects, Surface recreation, and context-loss recovery. Distinguish normal Surface recreation from an actual EGL/GL context-loss test.

## Incremental delivery plan

1. **Architecture and contracts** — this document; settle ownership, descriptors, cache identity, uniform validation, profiles, and lifecycle.
2. **Shader Manager foundation** — implement bounded per-session program records/cache and strict failure cleanup on top of existing GLES utilities; add host stub tests.
3. **Pipeline integration** — the standard textured-quad program is resolved, cached, bound, and released through the per-session Shader Manager. Its GLES2 and GLES3 sources preserve the existing shader semantics; the compositor/full-screen draw adapters keep their current geometry and uniform submission paths. Gaussian blur remains on its existing implementation for a later isolated migration.
4. **Engine API surface** — expose existing validated texture-shader operations through the Engine runtime API additively. Keep raw GL handles, program names, and uniform locations private; no JNI/C ABI expansion is needed for operations already present in the DEX bridge.
5. **Shader Lab** — initial separate Engine consumer implemented as `plugin/shader_lab.py`, with generated texture, tint/channel effects, and isolated Surface/renderer teardown. Broader shader demos remain gated on additional built-in shader descriptors and a future effect API.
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

## Shader Lab initial implementation

- Plugin ID: `chatwall_shader_lab`; independent package artifact: `ChatWallShaderLab.plugin`.
- Connects to the active `chatwall_engine` module through `get_runtime_api()` and checks runtime API version 1 plus the required high-level methods.
- Creates its own renderer handle, TextureView/Surface, generated 256x256 checkerboard Bitmap, and GPU texture. All renderer operations are serialized on a dedicated worker.
- Initial modes: normal textured quad, GPU tint, grayscale channel interpretation, and red-channel-to-alpha.
- Texture handles are released before Surface detach while the session is healthy; renderer teardown is serialized after detach. Surface destruction waits for the worker's detach operation before allowing TextureView to release its SurfaceTexture.
- The package contains only the Shader Lab Python plugin. Its packaging workflow rejects Engine DEX/native payload markers.
- This is a visual consumer of the manager-backed standard texture pipeline, not an arbitrary GLSL editor. New shader programs and UV-distortion demos require a later descriptor/effect API stage.

Device acceptance remains separate from host packaging: verify Engine discovery, each effect mode, Surface recreation, dialog close, plugin unload, and actual rendered output on Android. A normal Surface recreation must not be reported as a verified EGL context-loss recovery test.


## Shader Lab build 0.1.1 — callback and diagnostics hardening

- Fix dynamic-proxy listener constructors by invoking the generated Java proxy superclass initializer before storing Python callback/session state. This applies to TextureView, click, and dialog-dismiss listeners.
- Add an isolated 500-entry Shader Lab log buffer with timestamps, traceback capture, a selectable in-plugin log viewer, and clipboard export. Logs cover plugin/session startup, UI effect clicks, Surface lifecycle, renderer/texture setup, frame submission, worker failures, and teardown.
- Logging remains local to Shader Lab and does not change ChatWallEngine diagnostics or ChatLiveWallpapers.


## Shader Lab build 0.1.2 — Activity-owned windows

- Resolve the current ExteraGram Activity from `get_last_fragment().getParentActivity()`, with `LaunchActivity.instance` as a fallback.
- Reject missing, finishing, or destroyed Activities before constructing any window.
- Construct the Shader Lab Dialog and all child views with the live Activity context, never `ApplicationLoader.applicationContext`.
- Use the same Activity resolver for the in-plugin diagnostic log viewer. Keep application context only for non-window services such as clipboard access.
- This fixes the `WindowManager.BadTokenException: token null` observed when showing the Shader Lab dialog.


## Shader Lab build 0.1.3 — explicit ARGB int overload

- The checkerboard generator wraps each ARGB color as `java.lang.Integer` before calling `Paint.setColor`, forcing Android's `setColor(int)` overload. Passing a Python integer directly can bind to the packed-long Color overload on newer Android versions, which interprets the value as a ColorSpace-tagged long and throws `IllegalArgumentException: Invalid ID`.
- Worker failures continue to surface in the dialog status and timestamped log with traceback.


## Shader Lab build 0.1.5 — restore Java Integer bridge import

- Restored `java.lang.Integer` import used by Engine runtime API bridge calls (`renderer_id`, channel arguments, draw flags and teardown). This is separate from Bitmap color painting, which continues to use the unambiguous `Paint.setARGB(a, r, g, b)` API.


## Shader Lab build 0.1.6 — fixed calibration texture and draw geometry

- Replace the repeating palette with a deterministic asymmetric 8×8 calibration pattern: per-cell colors, dark cell boundaries, and opposite-corner orientation markers.
- Generate the Bitmap once per Shader Lab session and upload it once per Surface attachment. Effect changes reuse the same texture ID; no effect switch recreates or uploads the source image.
- Route the Normal mode through the same validated textured-region Tint draw operation as the Tint mode, using identity RGBA multipliers. This removes the separate fit-mode geometry from the baseline comparison.
- All four modes retain the same normalized source region and renderer session. Channel modes continue to use the Engine channel operation.
- Logs identify the calibration pattern and texture ID at upload, render start, and successful presentation. Host CI checks the fixed pattern marker and that Shader Lab no longer calls the distinct fit draw API.
- Device acceptance: confirm all four modes retain the same grid boundaries, orientation markers, and framing. Color changes are expected; geometry changes are not.


## Shader Lab channel-alpha verification

The isolated Shader Lab exposes two distinct checks for red-derived alpha:

- `R → Alpha` uses channel mode 2: original RGB is retained and source red becomes output alpha.
- `Alpha Preview` uses channel mode 4: source red is displayed as opaque grayscale so the mask can be inspected independently of blending.

These are separate render modes and must not be conflated. The Lab remains a standalone consumer of the validated Engine runtime API.


## Shader Lab build 0.1.8 — preserve draw diagnostics

- Snapshot the native `last_error` immediately when a draw operation returns false and retain that value through frame finalization. The native frame-end entry point clears the shared error slot, so the snapshot must precede it.
- Report the captured draw error after frame cleanup. If the slot is empty, emit the explicit `<native last_error empty>` marker rather than an uninformative blank suffix.
- An empty native error can indicate rejection in a higher-level Java validation guard before JNI is reached; it does not by itself prove a GLES/compositor failure.
- Package validation checks the diagnostic snapshot and ordering relative to frame-end, as well as the isolated plugin version marker.


## Shader Lab build 0.1.9 — isolated Gaussian blur validation

- Shader Lab adds a Gaussian Blur effect using the already validated Engine runtime API `blur_texture`; it does not call private JNI or raw GLES operations.
- The Lab lazily creates a second independent GPU texture from the same calibration Bitmap, applies radius 16 once, and draws that result. The original source texture remains untouched for the other effects.
- A failed first attempt is retried only after re-uploading the original Bitmap, preventing accidental repeated blur of partially modified output. The blur texture is deleted with the source texture during Surface teardown.
- This gives the standalone Shader Lab a direct visual path for validating the manager-backed separable Gaussian blur without using ChatLiveWallpapers.
