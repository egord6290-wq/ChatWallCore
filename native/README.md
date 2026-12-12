# ChatWall Native Graphics

This is an independent Android NDK module. It is intentionally isolated from
the existing Java/Dex build and does not change the current VideoEngine.

## Current milestone

- Build a shared Android library named `libwlc_graphics.so`.
- Expose a reusable, versioned C ABI plus an optional JNI facade.
- Create an EGL window context from an Android `Surface`.
- Clear and present a diagnostic frame.
- Upload RGBA8 textures from native memory, Java direct ByteBuffers, or Android Bitmap pixels; compile a minimal shader program and draw a full-screen textured quad.
- Reuse GPU texture storage for same-size uploads with glTexSubImage2D; reallocate only when dimensions change.
- Expose per-session texture allocation/update counters for runtime verification.
- Release EGL and the acquired `ANativeWindow` reference deterministically.
- Report the number of registered EGL sessions for leak diagnostics.
- Keep native loading optional: the Java/Dex core remains usable without the
  shared library.

## Public API boundary

`wlc_graphics.h` is the platform-neutral public graphics contract. It does not
include Android SDK headers. `wlc_graphics_android.h` is the Android Surface/
ANativeWindow adapter used by the current EGL backend. CI compiles both headers
as C11 translation units: one generic consumer and one Android host consumer.
Keep Telegram, ExteraGram, plugin settings, chat/view discovery and wallpaper
policy outside `native/`; those belong in host adapters.

## Build locally

From the repository root, with Android NDK installed:

```bash
cmake -S native -B native/build \
  -DCMAKE_TOOLCHAIN_FILE="$ANDROID_NDK_HOME/build/cmake/android.toolchain.cmake" \
  -DANDROID_ABI=arm64-v8a \
  -DANDROID_PLATFORM=android-23

cmake --build native/build --config Release
```

## Thread and lifecycle contract

The first implementation is deliberately synchronous. The thread that calls
`attachSurface` owns the EGL context and must also call
`renderTestFrame` and `detachSurface`. Calls from another thread are rejected.
The low-level Java methods do not create that thread automatically. The
higher-level `NativeGraphics.createRenderer()` API now owns a single-thread
executor and returns `Future` objects for attach/render/detach operations.
`Renderer.close()` queues final cleanup before shutting the executor down.
Do not call `Future.get()` from Android's UI thread. If the plugin extracts the
`.so` into its private files directory instead of the app library path, call
`NativeGraphics.loadFromPath(absolutePath)` before `createRenderer()`. A later
native milestone may move command ownership fully into C++ if profiling justifies it.

The platform-neutral graphics API is declared in `native/include/wlc_graphics.h`.
It contains texture, sampling, blur, compositor, render-target and session-level
operations without including Android headers. Android window ownership is kept
in the adapter header `native/include/wlc_graphics_android.h`, which declares
`wlc_graphics_attach_window(ANativeWindow*)` and `wlc_graphics_detach_surface()`.
The current EGL backend implements that Android adapter; future host backends can
provide their own session creation/lifecycle adapter without pulling Telegram or
ExteraGram into the graphics ABI. The JNI layer remains a thin Android adapter
on top of the C APIs. `wlc_graphics_active_session_count()` exposes a
thread-safe count of registered sessions for lifecycle/leak diagnostics. CI verifies both the JNI and C ABI exports and also
compiles the public header from a C11 translation unit.

The Java facade accepts `Object` rather than importing Android classes, so
the existing Java-only DEX build does not gain an Android SDK dependency.
`ChatWallCore` exposes the renderer through integer handles and platform
`Future` return values, preserving the existing embedded-Python bridge rule
that objects defined by the secondary DEX must not cross that boundary.
`nativeFutureIsDone()` and `nativeFutureGet()` let the plugin poll results
without blocking the UI thread.

## Embedded plugin integration

The static `ChatWallCore` bridge keeps custom DEX objects inside Java:

1. If the library was extracted from the ABI bundle, call
   `nativeGraphicsLoadFromPath(absolutePath)`; then check
   `nativeGraphicsAvailable()`.
2. Call `createNativeRenderer()`. A return value of `0` means unavailable.
3. Pass the renderer ID and a valid Android `Surface` to
   `nativeAttachSurface(id, surface)`.
4. Poll the returned platform `Future` with `nativeFutureIsDone(future)`,
   then read it using `nativeFutureGet(future)`. A positive `Long` means the
   Surface attached successfully.
5. Queue `nativeRenderTestFrame(id, r, g, b, a)` or
   `nativeRenderBitmap(id, bitmap)`; the same executor preserves operation
   order. Bitmap pixels are read and converted to RGBA8 before the Future is
   returned. Same-dimension uploads update the existing GPU allocation via
   `glTexSubImage2D`; changed dimensions allocate storage with `glTexImage2D`.
   `nativeTextureStats(id)` reports per-session allocation/update counts.
6. Queue `nativeDetachSurface(id)`, wait for its result, then call
   `nativeDestroyRenderer(id)`. `shutdown()` also closes all registered
   native renderers.

These calls do not make a working wallpaper integration by themselves. The
plugin must supply and manage the actual Surface lifecycle. Never wait on a
Future from the Android UI thread.

## ABI policy

The primary target is `arm64-v8a`. CI also builds `armeabi-v7a` and
`x86_64` to catch portability issues.

## Frame compositor (0.11.0)

The native compositor exposes explicit begin/draw/end frame operations. A frame begins by clearing the target, then accepts multiple independent texture layers in normalized top-left coordinates. Each layer supports a normalized rectangle, center rotation in radians, and opacity with standard source-alpha blending. Layer draws do not swap the window; `frame_end` presents the complete composition once. The existing full-screen texture draw API remains available for compatibility.

## Texture atlas regions (0.13.0)

The compositor can draw a normalized UV sub-rectangle from an existing texture
into any normalized destination rectangle. UV coordinates use a top-left
origin and are validated as finite, ordered values within [0,1]. The original
full-texture region API remains source- and ABI-compatible by forwarding to
the new UV API with the full [0,1] range. Atlas cells therefore share one GPU
texture handle and one upload while retaining independent destination bounds,
rotation, opacity, and per-texture sampling state. The diagnostic uses a
four-color 2x2 atlas, draws each quadrant separately, and rejects invalid UV
bounds.

## Atlas alpha and sampling diagnostic (native core 0.13.0)

The follow-up diagnostic uploads one 256x256 RGBA atlas with four distinct
alpha patterns. The atlas uses linear minification/magnification and each UV
cell is inset by four texels on all sides. Transparent regions reveal the
underlying compositor layers; semi-transparent regions exercise source-alpha
blending. High-contrast opaque cell borders make accidental sampling across
neighboring atlas cells easier to spot. This is a visual device test: CI verifies
the Java/DEX and native packaging, while the user confirms the rendered result.

## Image fit modes (native core 0.17.0)

The compositor supports three per-layer image fitting policies. `STRETCH` maps the full texture to the destination rectangle; `CONTAIN` preserves the full image and centers it inside the destination; `COVER` fills the destination and center-crops the excess source axis. Aspect calculations use physical viewport dimensions, so portrait and landscape surfaces behave correctly. Mode values are 0 (stretch), 1 (contain), and 2 (cover). Invalid modes are rejected. Fit draws reuse the existing GPU texture and shader path without uploading or reallocating pixel storage.

## Next steps

1. Keep the ABI build, C11 header and JNI/C ABI export checks green in CI; the workflow also packages all three ABIs into one archive.
2. Verify texture allocations and same-size updates on-device, including repeated Surface teardown.
3. Add explicit texture handles for multiple simultaneous images, per-texture deletion, and bounded resource ownership.
4. Add pixel-format handling and explicit texture formats.
5. Add explicit texture formats, pixel conversion paths and robust resource budget/failure handling.
6. Profile the Java-managed render executor and decide whether a native command queue is warranted.

## ExteraGram diagnostic plugin

The `ChatWallNativeTest.py` workflow artifact is a self-contained test plugin.
It embeds the DEX and all three ABI builds, extracts the matching
`libwlc_graphics.so` into the app's private files directory, loads it by
absolute path, and exposes an EGL test in the plugin settings. The test opens
a temporary `SurfaceView`, attaches EGL, uploads a generated RGBA checkerboard,
compiles/uses the texture shader, and draws a full-screen quad. Closing the
dialog destroys the renderer, texture, VBO and shader program, then detaches
the Surface. The public C API also exposes `wlc_graphics_render_rgba()` for
caller-owned RGBA8 pixel buffers (maximum 64 MiB per upload). Java exposes
`Renderer.renderRgba(ByteBuffer, width, height)`: it validates and copies the
remaining direct-buffer bytes before queueing work. `Renderer.renderBitmap(Object)`
reads Android Bitmap pixels through the public Bitmap API, converts ARGB pixels
to tightly packed RGBA8 in a direct ByteBuffer, and queues that owned buffer
without an extra copy. JNI passes the direct buffer address to the C API on the
renderer thread. The 0.6.0-build1 diagnostic plugin exercises the Java-generated ByteBuffer
path, an Android ARGB_8888 Bitmap allocation upload, and a second same-size
Bitmap upload with changed pixels. It expects two GPU allocations total
(ByteBuffer 128x128 and Bitmap 256x256) and one in-place Bitmap update
(256x256), then verifies the session is cleaned up.

Install the generated `.py` file as a normal ExteraGram plugin. This is a
runtime diagnostic only; it does not replace or modify the live-wallpaper
plugin and does not yet test chat-window integration.


## Independent GPU texture handles (0.9.0)

The native session can own up to 16 independent texture handles, with a 64 MiB per-texture limit and 128 MiB aggregate independent-texture budget. Each handle supports RGBA8 upload, same-size `glTexSubImage2D` updates, dimension-change reallocation, drawing, per-handle allocation/update statistics, and explicit deletion. Session teardown releases every remaining handle. All operations are serialized on the renderer thread.


## Texture lifecycle diagnostics (0.10.0)

The native API exposes a process-wide live independent-texture handle counter. It increments only after successful handle registration, decrements on explicit deletion, and releases the remaining count when an EGL session is destroyed. The diagnostic build verifies the 16-handle session limit, rejection of a 17th handle, stale-handle rejection, safe replacement after deletion, and automatic release of all still-live handles during session teardown. The stress test creates empty texture objects only; it does not allocate large GPU image storage.


## Render-target pool and GPU memory accounting (native core 0.24.0)

Deleting a framebuffer-backed render target releases its public texture handle but
may retain the underlying RGBA8 texture and FBO in a small per-session cache.
The cache keeps at most four exact-size targets and 32 MiB. A later create with
matching dimensions reuses both GPU objects without another texture/FBO allocation.
Other target sizes are allocated normally; excess cache entries are destroyed.
Cached bytes remain charged against the same 128 MiB per-session GPU budget as
live independent textures, so pooling cannot bypass memory limits. Session
teardown deletes both live resources and cached targets. Per-texture diagnostics
include physical render-target allocation/reuse counters, cache entry count,
cached bytes and active texture bytes. The plugin regression verifies exact-size
reuse, framebuffer bind/restore, the four-entry cap and cache accounting. It also
checks shared-budget rejection with a 49 MiB live FBO texture and 16 MiB pooled target:
a further 64 MiB render target must be rejected before GPU allocation, without
changing either active or cached byte accounting.


## Graphics Core build boundary

CMake builds `wlc_graphics_core` as a position-independent static library from
platform-neutral session/resource/compositor sources. It has no Android, JNI,
EGL, or GLES source dependencies and can be configured on a regular host.
The Android `wlc_graphics` shared library remains the sole packaged runtime
library: it links Core and contains the Android/JNI/EGL composition root plus
the concrete GLES renderer. This preserves `libwlc_graphics.so`, the public
C ABI, and all existing Java/JNI entry points while making the Core build
boundary independently verifiable.

The `wlc_graphics_core_host_smoke` target links the actual Core target and
runs the existing session lifecycle coverage without Android or graphics API
stubs. The existing Android ABI matrix continues to build and verify the
packaged shared library and its exported symbols.


### Host integration coverage

The host CMake build includes lifecycle, ResourceManager, compositor, and blur integration smokes linked against the actual `wlc_graphics_core` archive. Run them with:

```sh
cmake -S native -B build/native-core-host -DCMAKE_BUILD_TYPE=Release
cmake --build build/native-core-host --target \
  wlc_graphics_core_host_smoke \
  wlc_graphics_resource_manager_integration_smoke \
  wlc_graphics_compositor_integration_smoke \
  wlc_graphics_blur_integration_smoke --parallel 2
ctest --test-dir build/native-core-host --output-on-failure
```

These fake-renderer tests cover Core integration and do not replace Android device validation of EGL, Surface, JNI, or real GPU execution.


## Resource-pool runtime diagnostics (native core 0.36.4)

The existing read-only session and per-texture statistics expose live ResourceManager state: active independent texture-handle count/bytes, active render-target count/bytes, cached render-target count/bytes, total committed ResourceManager bytes, the 128 MiB ResourceManager budget, the four-entry/32 MiB pool limits, backend allocations, exact-size reuse hits, pool misses, and cache rejections. Pool misses are counted when no exact-size cached target is available; rejections count targets that cannot be retained because an entry/byte limit is reached or cache insertion fails. The output now labels its scope as `independent_handles_and_render_targets`.

**Accounting boundary:** this budget covers resources registered in the native `ResourceManager` (independent texture handles plus active/cached render targets). It does not claim to include renderer-private preview/compositor textures, blur scratch allocations, EGL implementation overhead, driver bookkeeping, or other GPU allocations not registered in that manager. The initial `nativeRenderBitmap` regression uses the renderer-owned preview texture path, so `active_texture_count=0` there is expected; its allocation/update counters are renderer-level counters, not ResourceManager handle counts. No public C ABI or resource ownership behavior changes.


## EGL context diagnostics (0.36.7)

The private Android EGL platform adapter reports the client version requested during attach and the version returned by `eglQueryContext`. The same snapshot includes EGL vendor/version/extensions, selected config attributes, and whether the current EGL display, context, draw surface and read surface match the session objects. Native-window dimensions and format are captured immediately before and after the existing `ANativeWindow_setBuffersGeometry` call. These fields are exposed through the Engine's internal GLES context-info diagnostic string; the production automatic ES3-first attach path is unchanged.
