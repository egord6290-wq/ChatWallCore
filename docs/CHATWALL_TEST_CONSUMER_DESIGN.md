# ChatWall Test Consumer

## Purpose

A temporary, standalone consumer used to validate that an independent plugin can own and operate its own ChatWallEngine renderer and EGL session while another Engine consumer (currently ChatWall Shader Lab) remains active.

This is an integration probe, not a production wallpaper plugin and not a replacement for ChatLiveWallpapers.

## Ownership boundary

- ChatWallEngine remains the sole owner of the graphics core, native library, DEX, renderer implementation, EGL/GLES internals and public Runtime API.
- ChatWall Test Consumer connects to the already loaded chatwall_engine module and obtains get_runtime_api().
- The consumer creates exactly one renderer through Runtime API v1 and owns only that renderer ID, its TextureView Surface and the associated session lifecycle.
- It does not load a private Engine copy, embed Engine DEX/native payload, call EGL/GLES directly, inspect Shader Lab internals or modify ChatLiveWallpapers.
- Shader Lab is an external integration participant. The consumer does not introspect it; continuity after this consumer closes remains a manual device assertion.

## Test behavior

1. Resolve the active ChatWallEngine instance and require Runtime API v1.
2. Create a new renderer using create_renderer.
3. Attach a private TextureView Surface using attach_surface.
4. Require the new session to report READY.
5. Present 120 clear frames through frame_begin/frame_end, with a bounded 250 ms interval.
6. Require the same session to remain READY at the end.
7. On Surface destruction or plugin unload, detach the Surface and destroy only the renderer ID owned by this consumer.

## Device procedure

1. Enable ChatWallEngine and ChatWall Shader Lab.
2. Open Shader Lab and leave its preview active.
3. Enable ChatWall Test Consumer and open its settings window.
4. Wait for ATTACH PASS, then run 120 кадров.
5. Confirm the test preview updates while Shader Lab remains active and responsive.
6. Close the Test Consumer window. Confirm Shader Lab preview still works.
7. Disable/unload only ChatWall Test Consumer. Confirm Shader Lab remains active.
8. Send the Test Consumer QUICK SUMMARY and cleanup log lines.

## What PASS means

A PASS confirms that this consumer's own Runtime API calls, renderer/session lifecycle, 120 frame presentations and READY-state checks completed while the external consumer was intended to remain active.

It does not prove that the external consumer was introspected, that all process-global GPU/native resources are isolated, or that Android driver-level failures cannot occur. The final external-consumer continuity assertion must be observed on the device.

## Validation boundary

- Host CI: Python syntax, package contract, no embedded Engine payload and no direct EGL/GLES calls.
- Android device: real Runtime API, independent renderer/session, simultaneous Shader Lab preview, Surface detach and consumer-only unload.
- No Engine, Native Core, Shader Lab or ChatLiveWallpapers source is changed by this plugin.
