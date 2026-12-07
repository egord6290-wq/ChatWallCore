# ChatWall Native Graphics

This is an independent Android NDK module. It is intentionally isolated from
the existing Java/Dex build and does not change the current VideoEngine.

## Current milestone

- Build a shared Android library named `libwlc_graphics.so`.
- Expose a reusable, versioned C ABI plus an optional JNI facade.
- Create an EGL window context from an Android `Surface`.
- Clear and present a diagnostic frame.
- Upload RGBA8 textures from native memory, Java direct ByteBuffers, or Android Bitmap pixels; compile a minimal shader program and draw a full-screen textured quad.
- Release EGL and the acquired `ANativeWindow` reference deterministically.
- Report the number of registered EGL sessions for leak diagnostics.
- Keep native loading optional: the Java/Dex core remains usable without the
  shared library.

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

The C API is declared in `native/include/wlc_graphics.h`; it accepts a borrowed
`ANativeWindow*` and manages its own reference. The JNI layer is now a thin
adapter over that C API. `wlc_graphics_active_session_count()` exposes a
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
   returned. Poll its `Future` the same way.
6. Queue `nativeDetachSurface(id)`, wait for its result, then call
   `nativeDestroyRenderer(id)`. `shutdown()` also closes all registered
   native renderers.

These calls do not make a working wallpaper integration by themselves. The
plugin must supply and manage the actual Surface lifecycle. Never wait on a
Future from the Android UI thread.

## ABI policy

The primary target is `arm64-v8a`. CI also builds `armeabi-v7a` and
`x86_64` to catch portability issues.

## Next steps

1. Keep the ABI build, C11 header and JNI/C ABI export checks green in CI; the workflow also packages all three ABIs into one archive.
2. Verify session counts return to zero after repeated Surface destruction in the actual ExteraGram runtime.
3. Profile the Java-managed render executor and decide whether a native command queue is warranted.
4. Add reusable texture handles, shader caching and resource lifecycle APIs.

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
renderer thread. The 0.5.0 diagnostic plugin exercises both the Java-generated
ByteBuffer path and an Android ARGB_8888 Bitmap-to-GLES upload.

Install the generated `.py` file as a normal ExteraGram plugin. This is a
runtime diagnostic only; it does not replace or modify the live-wallpaper
plugin and does not yet test chat-window integration.
