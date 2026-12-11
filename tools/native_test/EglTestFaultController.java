package com.chatwallcore;

/**
 * Test-only JNI control for the isolated NativeTest EGL fault-injection build.
 * This class is compiled into the NativeTest DEX only and is never part of
 * the production ChatWallCore Java archive or Engine plugin.
 */
public final class EglTestFaultController {
    private EglTestFaultController() {
    }

    public static boolean isAvailable() {
        try {
            return nativeResetForRun();
        } catch (UnsatisfiedLinkError unavailable) {
            return false;
        }
    }

    public static native boolean nativeResetForRun();
    public static native boolean nativeArmNextContextLoss();
    public static native int nativeInjectedContextLossCount();
    public static native boolean nativeIsContextLossArmed();
}
