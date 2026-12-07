# ChatWall Native Graphics

This is an independent Android NDK module. It is intentionally isolated from
the existing Java/Dex build and does not change the current VideoEngine.

## Current milestone

- Build a shared Android library named `libwlc_graphics.so`.
- Expose an optional JNI facade and version probe.
- Create an EGL window context from an Android `Surface`.
- Clear and present a diagnostic frame.
- Release EGL and the acquired `ANativeWindow` reference deterministically.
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
The current Java facade does not create that thread automatically; its caller
must keep all three operations on one dedicated render thread. A later
milestone will provide managed render-thread ownership and a command queue.

The Java facade accepts `Object` rather than importing Android classes, so
the existing Java-only DEX build does not gain an Android SDK dependency.

## ABI policy

The primary target is `arm64-v8a`. CI also builds `armeabi-v7a` and
`x86_64` to catch portability issues.

## Next steps

1. Keep the ABI build and JNI export checks green in CI.
2. Verify loading and EGL surface lifecycle in the actual ExteraGram runtime.
3. Add managed render-thread ownership and a command queue.
4. Add textured quads, shader management and resource handles.
