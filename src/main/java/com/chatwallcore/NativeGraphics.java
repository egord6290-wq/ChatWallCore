package com.chatwallcore;

/**
 * Optional JNI entry point for the standalone ChatWall native graphics engine.
 *
 * Surface attach/render/detach calls must all be made on the same caller
 * thread. The caller is responsible for using a dedicated render thread.
 * The Surface argument is Object so this core keeps compiling
 * without an Android SDK dependency; Android's native bridge validates it.
 */
public final class NativeGraphics {
    private static final boolean AVAILABLE;
    private static final String VERSION;

    static {
        boolean loaded = false;
        String version = "unavailable";
        try {
            System.loadLibrary("wlc_graphics");
            version = nativeGetVersion();
            loaded = true;
        } catch (UnsatisfiedLinkError | SecurityException ignored) {
            // Keep the existing Java/Dex core operational without the .so.
        }
        AVAILABLE = loaded;
        VERSION = version;
    }

    private NativeGraphics() {
    }

    public static boolean isAvailable() {
        return AVAILABLE;
    }

    public static String getVersion() {
        return VERSION;
    }

    /**
     * Creates an EGL context and window surface for an Android Surface.
     * Returns zero on failure. Must be called on the dedicated caller thread.
     */
    public static long attachSurface(Object surface) {
        if (!AVAILABLE || surface == null) return 0L;
        return nativeAttachSurface(surface);
    }

    /**
     * Clears and presents one diagnostic frame.
     * All color channels must be in the inclusive range [0, 1].
     */
    public static boolean renderTestFrame(
            long sessionId, float red, float green, float blue, float alpha) {
        if (!AVAILABLE || sessionId == 0L
                || !isUnit(red) || !isUnit(green)
                || !isUnit(blue) || !isUnit(alpha)) {
            return false;
        }
        return nativeRenderTestFrame(sessionId, red, green, blue, alpha);
    }

    /**
     * Releases EGL and the acquired ANativeWindow reference.
     * Must be called on the same thread used by attachSurface.
     */
    public static boolean detachSurface(long sessionId) {
        if (!AVAILABLE || sessionId == 0L) return false;
        return nativeDetachSurface(sessionId);
    }

    private static boolean isUnit(float value) {
        return value >= 0.0f && value <= 1.0f
                && !Float.isNaN(value) && !Float.isInfinite(value);
    }

    private static native String nativeGetVersion();
    private static native long nativeAttachSurface(Object surface);
    private static native boolean nativeRenderTestFrame(
            long sessionId, float red, float green, float blue, float alpha);
    private static native boolean nativeDetachSurface(long sessionId);
}
