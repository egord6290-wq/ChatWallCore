#include <EGL/egl.h>
#include <jni.h>
#include <android/log.h>

#include <atomic>

namespace {

std::atomic<bool> gArmNextContextLoss{false};
std::atomic<jint> gInjectedContextLossCount{0};
thread_local EGLint gPendingInjectedError = EGL_SUCCESS;

}  // namespace

extern "C" EGLBoolean EGLAPIENTRY __real_eglMakeCurrent(
        EGLDisplay display, EGLSurface draw, EGLSurface read, EGLContext context);
extern "C" EGLint EGLAPIENTRY __real_eglGetError(void);

// Linker --wrap redirects only this test build's unresolved EGL imports here.
// All calls except the single explicitly armed make-current operation go to
// the real Android EGL implementation.
extern "C" EGLBoolean EGLAPIENTRY __wrap_eglMakeCurrent(
        EGLDisplay display, EGLSurface draw, EGLSurface read, EGLContext context) {
    bool expected = true;
    const bool eligible = context != EGL_NO_CONTEXT
            && draw != EGL_NO_SURFACE && read != EGL_NO_SURFACE;
    if (eligible && gArmNextContextLoss.compare_exchange_strong(
            expected, false, std::memory_order_relaxed)) {
        // Clear any earlier driver error so the Engine observes only the
        // controlled EGL_CONTEXT_LOST result on its immediately following
        // eglGetError call.
        (void)__real_eglGetError();
        gPendingInjectedError = EGL_CONTEXT_LOST;
        const jint count = gInjectedContextLossCount.fetch_add(
                1, std::memory_order_relaxed) + 1;
        __android_log_print(ANDROID_LOG_WARN, "ChatWallEglTest",
                "Injected one-shot EGL_CONTEXT_LOST at eglMakeCurrent; count=%d",
                static_cast<int>(count));
        return EGL_FALSE;
    }
    return __real_eglMakeCurrent(display, draw, read, context);
}

extern "C" EGLint EGLAPIENTRY __wrap_eglGetError(void) {
    if (gPendingInjectedError != EGL_SUCCESS) {
        const EGLint injected = gPendingInjectedError;
        gPendingInjectedError = EGL_SUCCESS;
        return injected;
    }
    return __real_eglGetError();
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_EglTestFaultController_nativeResetForRun(
        JNIEnv*, jclass) {
    gArmNextContextLoss.store(false, std::memory_order_relaxed);
    gInjectedContextLossCount.store(0, std::memory_order_relaxed);
    return JNI_TRUE;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_EglTestFaultController_nativeArmNextContextLoss(
        JNIEnv*, jclass) {
    bool expected = false;
    return gArmNextContextLoss.compare_exchange_strong(
            expected, true, std::memory_order_relaxed)
            ? JNI_TRUE : JNI_FALSE;
}

extern "C" JNIEXPORT jint JNICALL
Java_com_chatwallcore_EglTestFaultController_nativeInjectedContextLossCount(
        JNIEnv*, jclass) {
    return gInjectedContextLossCount.load(std::memory_order_relaxed);
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_EglTestFaultController_nativeIsContextLossArmed(
        JNIEnv*, jclass) {
    return gArmNextContextLoss.load(std::memory_order_relaxed)
            ? JNI_TRUE : JNI_FALSE;
}
