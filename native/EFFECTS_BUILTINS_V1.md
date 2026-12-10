# Built-in Effects Pack v1 — Color Adjustment

Status: implemented and device-validated v1. The design below is the normative contract for the built-in `color_adjust` pass. Runtime API exposure and the isolated Shader Lab consumer are tracked in the dependent PRs.

## Scope

Add one bounded, single-pass built-in effect named `color_adjust` to the existing linear Effects chain.

The effect is deliberately a compact color operation rather than a new graph node or a new rendering subsystem. It must work in both GLES 2.0 and GLES 3.0 profiles and compose with the existing `normal`, `tint`, and `gaussian_blur` passes.

## Runtime descriptor

- Stable ID: `color_adjust`
- Initial revision: `1`
- Parameter count: exactly 3 finite floats, in this order:
  1. brightness: `[-1.0, 1.0]`; additive RGB offset, where 0 is neutral.
  2. contrast: `[0.0, 2.0]`; multiplier around the 0.5 midpoint, where 1 is neutral.
  3. saturation: `[0.0, 2.0]`; multiplier around luminance, where 1 is neutral.
- No auxiliary Render Targets.
- No implicit defaults: callers must provide all three values.
- Reject out-of-range, NaN, and infinite values before any draw begins.

The operation order is fixed and versioned: saturation, then contrast, then brightness. The RGB result is clamped to `[0, 1]` at the end. Alpha is copied unchanged from the input. The shader does not perform an implicit transfer-function conversion; values are adjusted in the sampled texture color space.

## GLES implementation boundary

- Keep the generic Effects Executor renderer-neutral.
- Implement the effect in the GLES Effects adapter using a dedicated Shader Manager descriptor/program, rather than adding effect-specific uniforms or branches to the shared wallpaper texture/presentation shader.
- Keep program ownership session-local and context-generation-aware through the existing Shader Manager.
- Do not expose GL program handles, uniform locations, or GLSL source through the Runtime API.
- Supply matching GLSL ES 1.00 and GLSL ES 3.00 source variants.
- Preserve the existing texture-origin selection: Bitmap-origin input uses the Android/top-left vertex buffer; Render-Target-origin input uses the GL-native-origin vertex buffer.
- Render to the executor-provided output target. Never sample from the currently attached output.
- Restore the parent framebuffer and viewport through the existing executor contract.

## Alpha and color behavior

The effect changes RGB only and preserves sampled alpha exactly. It must not premultiply or unpremultiply RGB as a side effect. This matches the current straight-alpha texture contract used by the textured-quad path. Any future color-space-aware or premultiplied-alpha effect must declare a separate explicit contract instead of silently changing this one.

## Required host coverage

1. Descriptor validation: exact parameter count, finite values, and all three parameter ranges.
2. Neutral identity: brightness 0, contrast 1, saturation 1.
3. Boundary values: brightness -1/+1, contrast 0/2, saturation 0/2.
4. Chain placement: before and after Tint; before and after Gaussian Blur.
5. Origin propagation: Bitmap-origin first input and Render-Target-origin first input.
6. Failure behavior: invalid parameters rejected before drawing; draw failure publishes no output and restores parent state.
7. GLES profile parity: descriptor supplies both GLES2 and GLES3 sources and required uniforms are validated.

Host tests validate the Color Adjust descriptor contract, including exact parameter count, finite values, inclusive bounds, neutral values, and invalid values. The dedicated contract smoke is registered with CTest and executed in Native CI. These host checks do not replace device-side shader execution and visual validation.

## Shader Lab validation

Add an isolated Shader Lab control for `Color Adjust` with a known calibration texture. Include neutral settings and non-neutral presets so the user can distinguish:
- saturation reduction/increase,
- contrast reduction/increase,
- brightness reduction/increase.

Keep existing Shader Lab controls and the current Effects chain unchanged. Shader Lab remains a separate consumer of ChatWallEngine; it must not embed Engine DEX or native libraries.

## Implementation and validation record

### Implemented contract

- GLES Effects adapter owns the dedicated Color Adjust shader descriptor and executes it through the session Shader Manager.
- Both GLES 2.0 and GLES 3.0 shader profiles are supplied.
- The executor-provided output Render Target is used; the input texture remains separate.
- Runtime API exposes the stable built-in pass ID `color_adjust` (type 3) and validates all three finite parameters at the Java and native boundaries.
- Parameter order remains brightness, contrast, saturation. The shader applies saturation, contrast around 0.5, then brightness; RGB is clamped and sampled alpha is preserved.
- Shader Lab is a separate consumer. It contains no Engine DEX or native graphics payload.

### Automated validation

- Color Adjust contract smoke is built and registered as a host CTest.
- Native host smoke/CTest and Android builds passed for arm64-v8a, armeabi-v7a, and x86_64.
- Effects Runtime API smoke passed, including neutral values, inclusive parameter bounds, out-of-range values, NaN/Infinity, and unsupported pass IDs.
- Engine + ChatLiveWallpapers packaging CI passed; the package check confirmed both required production diagnostics remain present.
- Shader Lab package CI passed and retained all pre-existing modes.

### Device validation

Device: Redmi Note 14 4G, Android 16  
Shader Lab: `0.2.1-color-adjust-build1`  
Native/Engine GLES runtime marker reported by the plugin: `0.36.3-color-adjust-build1`

The user ran the isolated Shader Lab on the device using the `calibration-8x8-v2` texture.

| Scenario | Device result |
|---|---|
| Initial Normal frame | Presented |
| Color Adjust — neutral (0, 1, 1) | Completed and presented |
| Color Adjust — brightness (+0.18, 1, 1) | Completed and presented |
| Color Adjust — contrast (0, 1.55, 1) | Completed and presented |
| Color Adjust — saturation (0, 1, 1.65) | Completed and presented |
| Repeated neutral preset after non-neutral presets | Completed and presented |
| Effects chain: Normal → Tint → Gaussian Blur | Completed and presented |
| Standalone Gaussian Blur | Completed and presented |
| Alpha Preview, Red-to-Alpha, Normal, Tint, Grayscale | All presented after Color Adjust |
| Output texture reuse | Color Adjust reused output texture ID 2; source texture ID 1 remained separate |
| Surface teardown | Surface destroyed callback and session close request observed |

The user visually confirmed that the four Color Adjust presets matched their intended appearance. This is a successful device validation of the implemented preset paths and their integration with the existing Shader Lab modes.

### Validation limits

- The device run exercised the four published presets, not every possible float value in the supported ranges.
- The log confirms frame presentation; pixel-by-pixel numerical comparison and a full parameter sweep were not performed.
- The log ends with Surface destroyed and session close requested. It is not treated as an independent proof of a forced EGL context-loss recovery scenario.

## Non-goals

- No arbitrary/user-supplied GLSL.
- No branching effect graph, cycles, or dynamic shader loading.
- No changes to the Runtime API shape or JNI/C ABI.
- No modifications to ChatLiveWallpapers.
- No changes to existing Normal, Tint, Gaussian Blur, channel modes, or either production diagnostic.
- No Vulkan work.
