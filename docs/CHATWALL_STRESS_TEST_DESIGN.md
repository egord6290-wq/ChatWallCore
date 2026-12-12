# ChatWallStressTest — architecture and implementation contract

Status: living architecture and implementation contract. Runtime changes remain confined to the standalone StressTest consumer unless a separately reviewed Engine diagnostics change is explicitly approved.

## Purpose

ChatWallStressTest is a standalone ExteraGram plugin that validates an installed ChatWallEngine through the Engine's public runtime API on a real Android device.

It complements, rather than replaces, the existing test layers:

- Native host smoke / CTest validates renderer-neutral policy, ownership, failure cleanup, and repeatability without a GPU.
- Android build and DEX checks validate ABI/JNI packaging and Java bridge compatibility.
- ChatWallStressTest validates the installed Engine runtime, real EGL/GLES execution, resource lifecycle, and coexistence with other plugins on-device.

The plugin is a test consumer, not a second Engine, not a replacement for Shader Lab, and not a production dependency of ChatLiveWallpapers.

## Repository and dependency boundary

- Keep the implementation in its own plugin source and standalone packaging workflow.
- Do not embed ChatWallEngine DEX, native libraries, shader sources, or private renderer implementation.
- Do not modify ChatLiveWallpapers to run tests.
- Do not put stress scheduling, test UI, report formatting, or test-only state in Engine.
- The only permitted Engine-side work is a separately reviewed, additive, read-only diagnostics surface if the current public API cannot report a required invariant.
- Never expose raw GL names, framebuffer handles, shader program handles, uniform locations, or arbitrary GLSL through the stress plugin.

The first implementation branch is based on `engine/effects-runtime-api-v1` (the head of Draft PR #107), because it contains the validated Effects Runtime API needed by the test consumer. It must remain stacked on that dependency until the Engine API PR chain is integrated. It must not modify the active Shader Lab branch.

## Engine discovery and handshake

Use the existing in-process handoff already used by Shader Lab:

1. Resolve the loaded Python module `chatwall_engine` from `sys.modules`.
2. Read its active Engine instance.
3. Call `get_runtime_api()`.
4. Require a supported `api_version` and validate every method needed by the selected test before starting.
5. Record the Engine plugin version and Native Core version separately.

This is an in-process module registry bridge, not a host-guaranteed plugin dependency or IPC service. Do not invent a Plugin Manager API or assume automatic dependency ordering.

Discovery behavior:
- If Engine is absent or not ready, show a clear unavailable state and allow an explicit retry.
- If Engine becomes unavailable during a test, stop scheduling new work, drain the test worker, and attempt cleanup using the captured API references before reporting the connection loss.
- Never keep using a stale API snapshot for a new test run. Resolve and validate the active Engine instance again at each run.
- Do not force-enable, unload, or reload another plugin from ChatWallStressTest.

A future client-lease / unload-notification contract may be considered only if real device testing demonstrates that polling and orderly cleanup are insufficient. It is not a prerequisite for the first implementation.

## Runtime ownership and execution

Each test run owns:
- its own test UI and diagnostic Surface/TextureView;
- one renderer handle created through the Engine API;
- one renderer session attached to that test Surface;
- only the textures and Render Targets created by that run;
- one serialized worker queue for all renderer operations;
- its report and cancellation state.

The test plugin must not borrow, replace, resize, or render into the live wallpaper Surface or Shader Lab Surface. It must not call GLES directly. All graphics work goes through the Engine API and therefore follows the Engine's renderer-session owner-thread contract.

The worker queue serializes calls and waits for each Engine Future before issuing dependent operations. UI callbacks only enqueue work. Surface destruction, cancellation, and plugin unload must stop new submissions and run idempotent cleanup in this order:

1. finish or cancel the current operation where the API permits;
2. delete run-owned textures and Render Targets while the session is valid;
3. detach the test Surface;
4. destroy the renderer handle;
5. release Android Surface/TextureView and bitmap objects;
6. verify cleanup using supported read-only counters, when available.

A test failure must never skip cleanup. Cleanup failures are reported separately from the original test failure.

## Test suites

### 1. Engine API and handshake

- Engine absent / not ready / unsupported API version.
- Required-method validation before creating resources.
- Renderer creation, Surface attach, basic texture upload, frame begin/draw/end, detach, and destroy.
- Error propagation and Future completion behavior.
- Re-resolve Engine before a subsequent run and confirm version/API metadata.

### 2. Shader and Effects

Exercise only validated built-in effects exposed by the Engine API:
- Normal;
- Tint;
- Gaussian Blur;
- supported combinations and chain lengths from 1 through 8 passes.

Vary valid parameters, source dimensions, and Bitmap-origin versus Render-Target-origin inputs. Check success/failure status, output publication, frame presentation, and cleanup. Use a fixed asymmetric calibration texture so orientation and channel regressions are visible.

Do not attempt arbitrary GLSL compilation or access Shader Manager internals. Shader compilation/cache-specific tests belong in Engine host tests or a future explicit diagnostic API.

### 3. Texture and Render Target resources

- Repeated create/upload/update/draw/delete cycles.
- Repeated Render Target create/use/delete cycles across a bounded set of dimensions.
- Same-size update versus dimension-change behavior where the public API exposes it.
- Pool reuse and budget rejection/rollback where observable through supported Engine diagnostics.
- Stale-handle and double-delete rejection where the public API defines those operations.
- Final resource/session counters must return to the pre-test baseline.

The first version must use conservative, explicit limits. It must not allocate unbounded textures, deliberately exhaust device memory, or run an unlimited loop. Every stress profile has a fixed duration, iteration ceiling, and resource budget.

### 4. Surface and session lifecycle

- Attach, render, detach, and reattach while retaining the same renderer.
- Repeatedly destroy and recreate the StressTest-owned renderer after a confirmed Surface detach, then attach a fresh session and present a verification frame.
- Keep Surface rebind and renderer recreation as separately counted phases; neither implies EGL context-loss recovery.
- Surface size change.
- Test UI close while idle and while work is queued.
- Manually reopen the diagnostic UI for a fresh run and verify a new Engine handshake and independent run report; closing/reopening the dialog itself is a device-level lifecycle assertion, not an automated self-close loop.
- StressTest plugin unload while a run is active.
- Engine unavailable/replaced between runs.
- Do not mislabel ordinary Surface recreation or an explicit renderer teardown/recreation cycle as `EGL_CONTEXT_LOST`; keep driver-backed `CONTEXT_RECREATE` and spontaneous context-loss recovery as separate assertions.
- Keep the short Lifecycle Stress (three Surface rebinds plus three renderer recreations) as a quick diagnostic.
- Provide a separate **EGL Context Recreate** mode with three cycles: confirm detach, destroy the run-owned renderer, create a fresh renderer, attach the same still-valid Android SurfaceTexture (which creates a new native EGL backend/context through the real device driver), upload a new calibration texture, and verify a presented frame plus TextureView pixels. Display per-cycle progress and report this as `CONTEXT_RECREATE`, never `EGL_CONTEXT_LOST`.
- This mode validates ordinary driver-backed EGL context destruction/recreation and resource reinitialization. It does not inject a context loss and does not prove recovery from a spontaneous driver reset; that remains the separate passive EGL Loss Recovery Stress suite.
- The context-recreate visual assertion allows up to two explicitly logged redraw retries after a non-matching TextureView update. Each retry submits a fresh Engine frame; mismatching samples never pass. Failed samples include expected/observed 4x4 grids and view/capture dimensions.
- Before its three real-driver renderer/EGL recreation cycles, the context-recreate suite runs a bounded healthy-session recovery guard with 12 consecutive `recover_surface` calls. Every call must return zero, preserve the same renderer/session/texture ownership and valid Surface, retain READY state before and after the call, and pass a fresh presented-frame/TextureView pixel verification. This repeatedly exercises the non-destructive rejection path through the installed DEX/JNI/native state query without injecting a failure. The positive lost-session recovery branch remains NOT_EXERCISED unless the real driver reports a terminal loss.
- Add a separate bounded Lifecycle Soak profile: 12 rounds, each containing one same-renderer Surface rebind and one renderer destroy/recreate cycle, with a one-second cooldown and a 180-second work deadline.
- Verify every reattach with a calibration upload, presented frame, and TextureView pixel check. Record completed rebinds, renderer recreations, visual checks, elapsed time, and Engine API/Future wall-time distribution.
- Preserve the existing SurfaceTexture Recreation Stress as a separate TextureView/SurfaceTexture replacement test; Lifecycle Soak does not replace that suite.
- Lifecycle Soak does not force EGL context loss and cannot prove Engine-global/native/GPU leak freedom because those counters are not exposed through the public Runtime API.
- EGL Loss Recovery Stress passively observes Engine-reported terminal states; no observed EGL_CONTEXT_LOST event is reported as NOT_EXERCISED, never as a recovery pass.

### 4. EGL session-loss recovery probe

The standalone StressTest may exercise the Engine's existing recovery contract only through the Runtime API methods `session_state` and `recover_surface`. These methods are optional for compatibility: when absent, this one suite reports UNSUPPORTED while all existing suites remain available.

- The probe is event-driven and passive: it never injects a synthetic EGL/GL failure, calls EGL/GLES directly, or manipulates Engine internals.
- The standard profile remains unchanged: at most 120 frame probes, one-second interval, 180-second probe-admission limit. The additional Extended profile runs at most 600 probes over approximately ten minutes, with a 660-second admission deadline. Both profiles admit at most four recovery events; in-flight recovery and cleanup may finish afterward.
- Only Engine-reported terminal states count. `SESSION_CONTEXT_LOST` and `SESSION_SURFACE_LOST` are counted separately; a normal Surface detach/rebind is not an EGL context-loss event.
- Recovery is attempted only while the same Android Surface remains valid. The Engine recreates the session; StressTest discards the old GPU texture handle without issuing deletion against the lost context, retains the CPU calibration Bitmap, creates a new texture, uploads the Bitmap, and verifies a presented frame visually. If recovery returns no session, StressTest checks the Engine state before considering the Surface detached; otherwise it retains the Surface for conservative cleanup.
- A run with no `EGL_CONTEXT_LOST` event reports NOT_EXERCISED for context-loss recovery. The Extended profile increases observation time only; it does not increase probe frequency, inject faults, or weaken event classification. Passing ordinary frames or a Surface-loss recovery does not prove context-loss recovery. The diagnostic window displays live probe count, percentage, frame count, context/Surface losses, recovery count, and current state. Closing the window reports CANCELLED rather than an Engine failure.
- If the required optional Runtime API methods are unavailable, the suite is unsupported rather than preventing Smoke, Texture, Effects, Lifecycle, Multi-consumer, or Soak tests.

This suite does not replace the Engine's Quick EGL diagnostic or Extended GPU Regression. It changes no Engine, Native Core, Consumer, public C ABI, or JNI source.

### 5. Plugin integration

- Run ChatWallStressTest alongside Shader Lab and, when installed, ChatLiveWallpapers.
- Confirm that each consumer receives a distinct renderer/session and that test resources do not appear in another consumer's session.
- Verify that closing or unloading StressTest releases only its own resources.
- Detect Engine disappearance and report it as an integration/lifecycle event, not as a shader failure.

The test plugin must not automatically unload or reload Shader Lab, ChatLiveWallpapers, or ChatWallEngine. Cross-plugin load/unload scenarios requiring user action are initiated manually and clearly labelled.

### 6. Bounded combined soak

A combined profile runs four bounded rounds of the existing Texture Stress (three cycles per round) and Effects Stress (eight chains / 26 passes per round), with a two-second inter-round cooldown and a 180-second hard ceiling. Each round verifies the persistent diagnostic renderer/session/texture identity and presents a checkpoint frame. The run records Engine API/Future wall-time distributions, completed operation counts, and Java heap observations.

The first implementation can verify only its own transient resource ledger (created handles equal successfully deleted handles). The current public Runtime API does not expose Engine-global, native, or GPU resource counters; those measurements must be labelled unavailable, not inferred from the local ledger. Java heap observations are not GPU/native memory measurements. A future additive read-only Engine diagnostics API may strengthen the baseline check in its own reviewed PR.

The four-round iteration ceiling, two-second cooldown, and 180-second workload-admission limit must be explicit in code and visible in the UI. Cleanup operations remain permitted after the work deadline so timeout handling can never prevent resource release. Cancellation-on-window-close must remain explicit. No hidden background stress continues after the dialog or plugin is closed.

## Metrics and reporting

Every report records:
- StressTest plugin version and unique build marker;
- Engine plugin version, Native Core version, and Engine API version;
- Android version, ABI, and available GLES profile/capabilities when exposed by the Engine;
- selected suite/profile, start/end time, duration, iterations, and completed operations;
- operation latency (min/average/max/p95) measured around the public API/Future boundary;
- pass/fail/skip counts and first failure per stage;
- cleanup result and before/after resource counters where supported.

Do not label API/Future wall-clock latency as pure GPU execution time. Do not report GPU memory usage, GPU utilization, FPS, or driver-level timings unless those values are actually measured and supplied by a supported Engine diagnostic API. Missing metrics are marked unavailable, never estimated.

The diagnostic log buffer remains capped at 2,000 entries. Updating the visible log TextView is coalesced to at most one pending UI dispatch and throttled to a two-second minimum interval; the final report forces a refresh so the last entries remain visible. Log collection and report contents are not throttled. This prevents a high-volume worker log stream from repeatedly rebuilding and reposting the entire visible log on the Android UI thread.

Reports are exportable as text and copyable from the plugin UI. The EGL Recovery profiles also produce a compact summary that can be copied independently of the verbose log. It must include completed probes, probe frames, total frames, context-loss events, Surface-loss events, recovery attempts, successful recoveries, failed recoveries, suite status, context-loss validation status, and elapsed time. A run with zero observed context-loss events must show `EGL_CONTEXT_LOST validation: NOT_EXERCISED`, even when every probe passes. Lifecycle Soak and Lifecycle + Texture Soak must also add per-run entries to the same compact summary, including completed rounds, Surface rebinds, renderer recreations, visual checks, texture create/upload/draw/delete totals when enabled, ledger balance, cleanup-error count, elapsed time, and the failure reason when incomplete. Partial results must be retained on failure or cancellation, not only after a successful 12-round run. Include the StressTest build marker and Run ID so a copied summary can be traced to its exact artifact and execution. Texture accounting describes StressTest-owned transient handles only and must not imply Engine/native/GPU memory leak verification. A report must distinguish:
- test assertion failure;
- Engine API rejection;
- Surface/context lifecycle interruption;
- Engine/plugin disappearance;
- cleanup failure;
- unsupported or unavailable measurement.

## Minimal diagnostic API gap

The current runtime API supports renderer/session operations, but its published `native_api` map does not yet expose every read-only counter needed for independent leak verification.

Before resource-baseline assertions are implemented, inspect the exact Engine API branch and add only the minimum additive read-only metrics required, preferably grouped under a dedicated `diagnostics_api` map:
- active native session count;
- per-renderer live texture-handle count;
- per-renderer texture/resource count or bounded resource stats, if already available internally.

No raw backend handles or mutation operations belong in this diagnostics map. API version 1 may remain compatible if additions are optional and consumers check for their presence; otherwise define an explicit API version transition and compatibility policy before implementation. Do not use reflection into private DEX classes as a workaround.

## Build and CI

Build `ChatWallStressTest.plugin` as a standalone artifact with an independent version and unique build marker. The package must contain only the StressTest plugin source and must not contain Engine DEX/native payloads.

CI should verify:
- Python syntax and package construction;
- plugin ID, version, and build marker;
- standalone artifact has no embedded DEX/native payload;
- all suites and cancellation/cleanup entry points are present;
- duration, iteration, and resource ceilings are enforced;
- EGL recovery probing uses optional Runtime API methods, never synthesizes context loss, and reports unobserved context loss as NOT_EXERCISED;
- Engine API method names and compatibility checks match the declared contract;
- existing Engine Quick EGL and Extended GPU Regression controls remain untouched and present in the Engine artifact.

Validation layers must be reported separately: CI, host tests, Android build/DEX tests, and real-device tests. A successful package build does not prove EGL/GPU behavior.

## Delivery sequence

1. Land this design contract as a Draft-only documentation PR.
2. Implement the standalone plugin shell, Engine discovery/handshake, UI, worker queue, cancellation, and cleanup.
3. Add API smoke and bounded resource tests using only the existing Engine API.
4. Add Effects/Shader tests and collect on-device visual/latency results.
5. Add the smallest required read-only Engine diagnostics API in a separate dependent Draft PR, only after confirming the gap.
6. Add lifecycle and multi-consumer integration tests.
7. Add bounded combined soak, report export, package guards, and device validation.

The existing Quick EGL diagnostic and Extended GPU Regression remain two independent mandatory Engine diagnostics throughout. ChatWallStressTest is a third, separate consumer tool; it does not replace or merge either diagnostic.


## Combined Lifecycle + Texture Soak

The standalone StressTest consumer provides an additive `Lifecycle + Texture Soak` mode. It reuses the established 12-round Lifecycle Soak sequence without changing the existing Lifecycle Soak behavior. Each round performs a same-renderer Surface detach/reattach and a renderer destroy/recreate, then runs the existing bounded Texture Stress workload after each successful attach. The attach calibration frame is visually sampled before the texture workload proceeds. Temporary texture handles are counted across the complete run; each texture must be deleted, the created/deleted ledger must balance, and no new cleanup errors may appear. The existing 180-second work deadline and cleanup allowance remain in force. This measures StressTest-owned handles only: the current public Runtime API does not expose Engine-global, native allocator, or GPU memory counters, so the mode must not claim to prove absence of native/GPU leaks.


The compact summary uses the recorded suite name for every Lifecycle Soak entry, so the combined mode is shown as `Lifecycle + Texture Soak` rather than the standalone `Lifecycle Soak`; failure labels use the same recorded suite name. This is report-only and does not change suite execution or counters.

For `Lifecycle + Texture Soak`, each calibration-frame verification after Surface rebind and renderer recreation allows up to two explicit redraw retries when TextureView reports a frame whose sampled pixels do not match the newly uploaded calibration Bitmap. Every retry re-arms pixel verification and submits a fresh Engine frame; the suite still fails if the output remains mismatched. This handles a possible stale TextureView buffer/update callback without relaxing the pixel-match threshold or treating a failed sample as success.


### 4.2 Deterministic host test for StressTest recovery orchestration

The production Python method `StressTestSession._recover_egl_session` is executed directly by `tools/test_chatwall_stress_egl_recovery_host.py`. The test extracts that method from the plugin source with Python AST and supplies a deterministic fake Runtime API, Surface, and visual-verification boundary. It covers both Engine terminal states (`SESSION_CONTEXT_LOST` and `SESSION_SURFACE_LOST`), successful replacement-session recovery, stale-texture discard, CPU Bitmap upload, READY-state gating, frame/visual verification, ambiguous and confirmed detach after a zero recovery result, texture creation/upload failures, and visual verification failure. The test is part of the StressTest package CI and does not import Android classes or call EGL/GLES.

This proves the Python recovery orchestration and its failure/ownership handling against a controlled API contract. It does **not** simulate an EGL driver reset, validate Java Future/JNI/native behavior, or replace the separate Native host EGL stub test (PR #140) and real-device driver-event validation. The Runtime API bridge remains covered by its existing cross-layer static contract guard.


### 4.3 Structured evidence for event-driven EGL recovery

Each Engine-reported terminal loss now creates a per-event diagnostic record. The trace records the stale texture discard, `recover_surface` result, old/new session IDs, replacement texture creation, retained CPU Bitmap upload result, post-recovery READY state, calibration frame submission, TextureView visual-verification result, and final run cleanup outcome. The copied QUICK SUMMARY includes the per-event stage/status, handles, verification evidence, detach confirmation, remaining owned handles, and cleanup errors. Failed or incomplete attempts retain the last completed stage and failure reason.

The trace is observational: it does not inject loss, change the recovery sequence, add Engine APIs, or claim a driver reset occurred. Cleanup status is recorded after the normal StressTest shutdown path; it is not treated as proof of GPU-driver recovery beyond the event evidence above.
