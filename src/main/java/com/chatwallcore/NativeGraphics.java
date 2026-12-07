package com.chatwallcore;

/**
 * Optional JNI entry point for the standalone ChatWall native graphics engine.
 *
 * The Java/Dex core remains usable when the native library is absent. Native
 * functionality is opt-in until the runtime integration has been verified.
 */
public final class NativeGraphics {
    private static final boolean AVAILABLE;
    private static final String VERSION;

    static {
        boolean loaded = false;
        String version = "unavailable";
        try {
            System.loadLibrary("wlc_graphics");
            loaded = true;
            version = nativeGetVersion();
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

    private static native String nativeGetVersion();
}
