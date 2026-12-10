# Custom Shader Contract v1

Status: proposed contract. This document defines the boundary for trusted Engine clients to register and execute custom fragment shaders. It does not implement or expose the API.

Related design: [Shader System Architecture](SHADER_SYSTEM_DESIGN.md).

## 1. Goals

- Allow an independent ChatWallEngine consumer to provide a small custom GPU fragment effect.
- Reuse the existing per-session GLES Shader Manager and Effects/render-target infrastructure.
- Preserve GLES 2.0 as the mandatory compatibility profile and GLES 3.0 as an explicitly supported profile.
- Keep Graphics Core renderer-neutral and keep all GLES objects, shader-manager handles, and uniform locations inside the GLES renderer.
- Make descriptors and parameter state recoverable after EGL context loss.
- Keep the first version deliberately narrow and testable.

## 2. Non-goals for v1

- User-supplied vertex shaders, custom vertex attributes, geometry/compute shaders, storage buffers, or multiple user textures.
- A general shader graph, branching, cycles, or arbitrary render scheduling.
- Runtime source rewriting, transpilation, includes, remote source loading, or implicit profile conversion.
- Exposing GLuint, GL program objects, raw uniform locations, Shader Manager handles, JNI objects, or renderer internals.
- Claiming that GLSL is sandboxed or safe to execute when obtained from an untrusted source.
- Changing existing built-in effects, wallpaper/media pipelines, or the two production diagnostics.

## 3. Ownership and boundaries

### Consumer

A consumer owns the source text and the logical effect configuration it wants to register. It submits bounded source strings and typed parameter metadata through the Engine API. It never receives a GLES object or performs GL calls.

### ChatWallEngine API

The Engine API validates descriptor shape, identifiers, source-size limits, parameter metadata, and per-call values before scheduling GPU work. It exposes only Engine-scoped opaque custom-shader IDs and operation results.

The API must copy caller-provided strings and arrays before asynchronous work is queued. It must not retain mutable caller arrays or Java/Python objects across the render-thread boundary.

### GLES renderer session

The GLES renderer session owns:
- the CPU-side custom descriptor registry, including both profile source strings and parameter metadata;
- the per-session Shader Manager program records and cache;
- the association between Engine-scoped custom-shader IDs and context-local manager handles.

The CPU descriptor registry must outlive a lost EGL context. The current Shader Manager records program identity but do not own a durable copy of source descriptors; the custom-shader layer must therefore retain those descriptors independently and re-resolve programs lazily after a new context generation is initialized.

Graphics Core remains unaware of GLSL, shader IDs, uniforms, and GLES profile details. The renderer backend is the only layer allowed to translate a custom descriptor into a backend shader descriptor.

## 4. Shader source model

V1 accepts **fragment source only**. The Engine supplies a fixed, tested full-screen vertex shader and fixed attribute bindings. This prevents a consumer from changing geometry, vertex layout, or the compositor's coordinate contract.

Each descriptor provides two explicit fragment variants:

- GLES 2.0 / GLSL ES 1.00 source.
- GLES 3.0 / GLSL ES 3.00 source.

The renderer selects the source matching the active context. It must not rewrite source or silently compile a different profile. If the matching variant is absent or invalid, registration/execution fails with a profile-specific diagnostic. A portable v1 descriptor supplies both variants.

### Fixed fragment interface

The Engine provides one sampled source texture and normalized texture coordinates. The consumer must use the following interface:

GLES 2.0:
```glsl
precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;

void main() {
    gl_FragColor = texture2D(uTexture, vTexCoord);
}
```

GLES 3.0:
```glsl
#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
out vec4 fragColor;

void main() {
    fragColor = texture(uTexture, vTexCoord);
}
```

The snippets describe the required interface, not a required implementation body. The Engine owns the vertex shader and binds `uTexture`; consumers cannot declare additional samplers or change the source coordinate input.

The Engine must reserve `uTexture`, `vTexCoord`, and any future Engine-defined interface names. User parameters are mapped to uniform names with a reserved `uParam_` prefix. A descriptor may not redefine reserved names.

## 5. Descriptor identity and limits

A descriptor contains:

- stable ID in the `custom.<namespace>.<name>` form;
- positive revision;
- GLES 2.0 fragment source;
- GLES 3.0 fragment source;
- zero or more typed parameter declarations.

Changing source, parameter interface, or rendering semantics requires a revision increment. The same ID and revision with different content is invalid; it must not silently replace an already registered descriptor.

Initial v1 limits (implementation constants, subject to measured device constraints):

- ID: 3–96 ASCII characters; lowercase letters, digits, dot, underscore, and hyphen only.
- Each fragment source: at most 32 KiB UTF-8; combined source: at most 64 KiB.
- At most 16 user parameters per descriptor.
- At most 32 registered custom descriptors per renderer session.
- At most 8 compiled programs in the existing per-session Shader Manager cache; eviction affects only the GPU program record, never the CPU descriptor.
- Parameter names: 1–32 ASCII characters, lowercase letters, digits, and underscore; unique within the descriptor.

Limits must be checked before copying/allocating large buffers and before any GLES command. They are not permission to increase the existing GPU resource budget.

## 6. Typed parameter contract

V1 supports these consumer-controlled parameter types:

| Type | Value shape | Validation |
|---|---|---|
| `float` | one number | finite; optional inclusive min/max |
| `int` | one integer | within declared inclusive min/max |
| `vec2` | two numbers | both finite; optional component-wise inclusive bounds |
| `vec4` | four numbers | all finite; optional component-wise inclusive bounds |

Uniform arrays, matrices, consumer samplers, and opaque GL types are not part of v1. The Engine-owned `uTexture` sampler is bound internally and is not a consumer parameter.

Each parameter declaration contains a name, type, default value, and optional bounds. Defaults must pass the same validation as runtime values. Every v1 parameter has a default, so an execution may omit a parameter and use that default; v1 does not define required-at-every-draw parameters. Unknown names, duplicate names, type mismatches, NaN, infinity, and out-of-range values are rejected before the pass begins.

A call uses an immutable parameter snapshot. The Engine applies all values for that draw/pass; it does not depend on values left in GL state by a previous shader or consumer. Unspecified parameters use their declared defaults. No partial parameter update may be observed halfway through a draw.

**Internal foundation implemented:** the GLES Shader Manager enumerates linked active uniforms, normalizes array base names, and compares actual GL types and array sizes with declared metadata before publishing a program into the cache. The strict interface mode additionally rejects every linked active uniform not present in the shader descriptor. The Engine sampler has a distinct `Sampler2D` metadata type; generic integer uniforms remain separate. The session-owned CPU descriptor registry retains deep copies of both fragment-profile sources and typed parameter metadata across EGL context loss, clearing them only at session shutdown.

**Custom-source validation implemented:** registration tokenizes both GLSL profile variants while ignoring comments and preprocessor lines, then requires exactly one `uniform sampler2D uTexture` declaration and exactly one correctly typed `uParam_<name>` declaration for every descriptor parameter. Arrays, uniform blocks, comma declarations, unknown/reserved uniform names, duplicate declarations, missing parameters, extra samplers, and type mismatches are rejected before the descriptor is copied into the registry. A typed binding builder produces the Engine-owned sampler binding and the parameter-to-`uParam_*` mapping with stable descriptor indices; the registry retains this mapping so draw-time execution does not re-tokenize GLSL or rebuild the name map.

**Internal custom-pass execution implemented:** the GLES Effects adapter resolves a registered descriptor through the session Shader Manager in strict-interface mode, uses the Engine-owned full-screen vertex shader and source sampler, applies typed `uParam_*` values (or descriptor defaults), and draws into the caller-provided Effects Render Target. The generic Effects chain carries only a session-scoped opaque descriptor ID and a const per-pass typed snapshot; it does not expose GLES handles. Every pass is preflighted for descriptor ID/revision, parameter count/type/range, and zero auxiliary targets before the executor acquires intermediates or starts drawing. A bounded two-pass host integration smoke verifies GLES3 and GLES2 profile selection, cache reuse, all four parameter types, immutable distinct snapshots, default application, target ping-pong/release, and rejection of out-of-range values before GPU work.

**Engine Runtime API v1 implemented:** the standalone NativeGraphics.Renderer API and ChatWallCore static bridge now expose descriptor registration, exact ID/revision lookup, unregistration, and one-pass custom execution. Registration accepts the two GLSL profile strings plus parallel typed metadata arrays (up to 16 parameters); the JNI boundary enforces source and array limits before constructing the descriptor, and the session registry deep-copies it. The Java bridge clones every metadata array before queueing work on the renderer executor. Execution accepts either no snapshot (all descriptor defaults) or a complete typed snapshot; Java clones supplied arrays synchronously, JNI copies them into bounded native stack storage, and the Effects adapter validates type, finiteness, and bounds before any scratch-target acquisition or draw. Unregistration releases matching cached Shader Manager programs before removing the descriptor. Lookup checks the exact session-scoped ID and revision.

This Runtime API stage exposes a single custom pass into a caller-owned same-size RGBA8 Render Target. It does not yet expose arbitrary custom passes inside public multi-pass chains. The public Graphics Core C ABI remains unchanged; the additive JNI methods are private to the Engine DEX.

## 7. Color, alpha, and coordinate semantics

- The custom pass samples the input texture as stored; the Engine does not silently convert color space or premultiplication.
- The output must follow the same alpha representation as the input contract for the pass. A shader that processes premultiplied input must produce premultiplied output; it must not introduce straight-alpha RGB without an explicit future conversion contract.
- The Engine preserves the established texture-origin/UV contract. Consumers must not invert V coordinates to compensate for backend-specific orientation.
- The Engine owns the output Render Target and framebuffer setup. The consumer supplies only a valid source texture and caller-owned destination target through the validated Engine API.
- Source and destination must not alias. The source remains unchanged.
- The custom pass must explicitly produce the complete output color, including alpha.

V1 does not promise automatic color-space conversion, HDR, multiple inputs, or arbitrary blend-state control.

## 8. Registration, execution, and release lifecycle

1. **Register:** validate and copy the descriptor into the renderer-session CPU registry. Registration returns an opaque ID scoped to that renderer/session. Registration does not require an EGL context to compile immediately.
2. **Resolve:** on first execution, on the owning render thread with the matching EGL context current, build the backend descriptor, compile/link the selected profile, reflect and validate the full interface, and resolve it through the per-session Shader Manager.
3. **Execute:** validate source/destination handles and the complete parameter snapshot before drawing. Execute one custom fragment pass through the renderer's existing pass/render-target machinery. Publish success only after the output pass and target restoration succeed.
4. **Update:** parameter values are per execution, not hidden mutable GL state. Rapid updates may be coalesced by the consumer, but the Engine must execute each accepted call with one internally consistent snapshot.
5. **Context loss:** invalidate all context-local program handles and locations without issuing GLES deletion calls against the lost context. Retain the CPU descriptor and defaults. The next execution after context recovery lazily recompiles and revalidates the selected profile.
6. **Release:** unregister the custom descriptor and invalidate its Engine-scoped ID. Release its program record on the render thread while the context is healthy; after context loss, discard GPU bookkeeping without GL calls. Already queued operations must either complete before release or be rejected deterministically; they must never use a stale ID.
7. **Session destruction:** release all registered descriptors and healthy-context program records before EGL teardown. If the context is lost, clear CPU/GPU bookkeeping without GLES deletion calls.

IDs are session-scoped and must not be reused while a queued operation could still reference them. Stale IDs and handles from an earlier context generation must fail closed.

## 9. Failure and diagnostics contract

Failures are recoverable operation errors unless the renderer reports context loss. Diagnostics distinguish at least:

- invalid descriptor, ID, revision, or size limit;
- unsupported active GLES profile or missing profile source;
- shader compile failure and shader link failure;
- missing required interface member;
- reflected GLSL type/array-size mismatch;
- invalid parameter name, type, value, or range;
- stale custom-shader ID or context generation;
- Render Target/source validation failure;
- pass execution or target-restoration failure.

Compile/link/interface failures must not publish a cache entry. Every partial shader/program object must be released while the context is valid. A context-lost result stops further GLES commands for that session. Diagnostic text is bounded and must not include the full shader source.

## 10. Trust and resource policy

Custom GLSL is executable GPU work. Successful compilation does not establish that a shader is fast, visually safe, or harmless to the device. GLES provides no portable per-shader execution timeout that the Engine can use as a complete sandbox.

Therefore v1 accepts only source supplied by a trusted local Engine consumer. It does not fetch or execute remote shader packages, and it does not claim to sandbox untrusted third-party GLSL. Consumers remain responsible for bounded shader complexity and avoiding expensive loops, excessive texture work, or precision-sensitive assumptions. Engine source-size, descriptor-count, parameter-count, cache, and render-target limits remain mandatory but are not a GPU execution-time guarantee.

## 11. Validation plan

### Host tests

- Descriptor ID/revision/source-size and parameter schema validation.
- Reserved-name and duplicate-name rejection.
- Exact GLES2/GLES3 source selection; missing-profile failure; no source rewriting.
- Reflected uniform type and array-size matching/mismatch.
- Default and runtime parameter validation, including NaN/infinity and inclusive boundaries.
- Immutable parameter snapshots across queued operations.
- Cache hit, LRU eviction, descriptor retention, release, and stale-ID behavior.
- Context invalidation with zero GLES deletion calls after loss, followed by lazy re-resolution from retained CPU source.
- Compile/link/interface partial-failure cleanup and output-target restoration.

### Android / Shader Lab

Use the separate Shader Lab consumer; do not modify ChatLiveWallpapers to test this feature.

Start with two tiny, deterministic fragment effects (for example, RGB invert and a parameterized tint). Verify:
- execution and parameter updates on GLES 3.0;
- GLES 2.0 fallback on a device/context that actually selects that profile;
- profile-specific compile diagnostics;
- switching between built-in and custom effects;
- source/destination separation and texture orientation;
- alpha behavior against a known test texture;
- Surface recreation and actual EGL context-loss recovery as separate cases;
- clean release and re-registration.

Host tests prove descriptor policy and lifecycle sequencing, not real GPU driver behavior or rendered pixels.

## 12. Delivery sequence

1. Land this contract as a documentation-only Draft PR.
2. Implement renderer-side CPU descriptor registry and actual uniform reflection/type validation, with host coverage. Do not expose the public API yet.
3. **Complete:** add a narrow internal GLES custom-pass path that reuses the existing Effects/render-target machinery.
4. **Complete:** add additive Engine Runtime API registration/lookup/unregistration and one-pass execution using opaque session-scoped IDs and copied typed snapshots. JNI additions are private; the public C ABI remains unchanged.
5. Extend the isolated Shader Lab plugin with custom shader registration, parameter controls, and lifecycle tests; validate real GLES3 and GLES2 contexts on device.
6. Only after device validation, consider allowing custom passes inside linear Effects chains. Do not introduce a general graph in v1.

No step may remove existing built-in effects, legacy media paths, diagnostics, or public API behavior.
