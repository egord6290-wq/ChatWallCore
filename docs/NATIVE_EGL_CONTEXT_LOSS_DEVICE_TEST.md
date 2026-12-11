# Controlled Android EGL context-loss recovery test

## Purpose

The standalone ChatWall Native Test plugin contains a separate controlled recovery scenario. It validates the Android EGL/JNI/Engine lifecycle after one test-only EGL_CONTEXT_LOST result is returned from the next eligible eglMakeCurrent call.

This is not a hardware GPU reset test and must never be reported as one.

## Isolation boundary

- WLC_ENABLE_EGL_CONTEXT_LOSS_TEST_HOOKS defaults to OFF.
- Only the NativeTest build workflow enables this option.
- The test-only source is linked into the NativeTest copy of libwlc_graphics.so with linker wrapping for eglMakeCurrent and eglGetError.
- Every unarmed EGL call is forwarded to the real Android EGL implementation.
- The hook injects one failure only after the user starts the dedicated test and arms it from the test controller.
- The Java controller is compiled into the NativeTest DEX only. It is not part of the production ChatWallCore JAR or Engine DEX.
- Production native and standalone Engine workflows explicitly reject the test-only JNI exports.

## Device scenario

1. Attach a real Android Surface and create an EGL/GLES renderer session.
2. Upload and render a deterministic CPU-owned Bitmap; sample the SurfaceView with PixelCopy.
3. Arm one eglMakeCurrent failure. The next eligible render-thread call returns EGL_FALSE, and the paired eglGetError returns EGL_CONTEXT_LOST.
4. Verify the Engine marks the session SESSION_CONTEXT_LOST and preserves error 0x300e.
5. Call the existing Java Future-based recoverSurface path against the same still-valid Android Surface.
6. Verify a new session reaches READY and the old session has been detached.
7. Re-upload the retained CPU Bitmap into the new session, render it, and verify the resulting Surface pixels with PixelCopy.
8. Detach and destroy the renderer, then verify the active EGL session count returns to zero.

## What this proves

A device PASS proves that the Engine's Android EGL error classification, lost-session teardown, JNI bridge, Java Future serialization, recovery orchestration, new EGL session creation, CPU asset re-upload, and rendered output verification work when the EGL boundary reports EGL_CONTEXT_LOST.

It does not prove that the device GPU driver itself was reset, that a physical GPU hang occurred, or that a vendor driver will deliver the same event under every failure mode. The test report must retain this distinction.

## Running

Install the artifact named ChatWallNativeTest-0.34.0-egl-context-loss-test-build1-20261212-native-egl-context-loss-test-001. Open the plugin settings and run the separate "Контролируемый EGL_CONTEXT_LOST recovery test" entry. The existing full EGL Surface test and all its GPU regression stages remain available and unchanged.

The test-only library has a unique extraction directory derived from the plugin version so an older mapped shared library cannot be mistaken for the current build.
