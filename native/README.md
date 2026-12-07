# ChatWall Native Graphics

This is an independent Android NDK module. It is intentionally isolated from
the existing Java/Dex build and does not change the current VideoEngine.

## Current milestone

- Build a shared Android library named `libwlc_graphics.so`.
- Expose a minimal JNI version probe.
- Keep native loading optional: the Java/Dex core must continue to work when
  the library is not packaged or cannot be loaded.

## Build locally

From the repository root, with Android NDK installed:

```bash
cmake -S native -B native/build \
  -DCMAKE_TOOLCHAIN_FILE="$ANDROID_NDK_HOME/build/cmake/android.toolchain.cmake" \
  -DANDROID_ABI=arm64-v8a \
  -DANDROID_PLATFORM=android-23

cmake --build native/build --config Release
```

The output is written under the CMake build directory.

## ABI policy

The first target is `arm64-v8a`. CI also builds `armeabi-v7a` and
`x86_64` so packaging and compatibility issues are visible early.

## Next steps

1. Verify the JNI library loads in the actual ExteraGram plugin runtime.
2. Add EGL context and Android Surface ownership.
3. Render a deterministic test frame.
4. Add the render-thread command queue and resource handles.
