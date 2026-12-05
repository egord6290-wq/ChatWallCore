package com.chatwallcore;

/** Stable Object-only bridge for Python runtimes that cannot proxy classes from a child DexClassLoader. */
public final class ChatWallCore {
    public static final String VERSION = "0.4.0";
    private static volatile boolean initialized;
    private ChatWallCore() {}

    public static synchronized boolean initialize() {
        initialized = true;
        return true;
    }

    public static boolean isInitialized() { return initialized; }

    // Deliberately return java.lang.Object: some embedded Python bridges cannot
    // wrap an instance whose concrete class was loaded by a secondary DexClassLoader.
    public static Object createVideoEngine() {
        if (!initialized) initialize();
        return new VideoEngine();
    }

    public static boolean videoCreateSession(Object engine, String path, Object texture,
            Object preparedListener, Object sizeListener, Object errorListener, float volume) {
        return ((VideoEngine) engine).createSession(path, texture, preparedListener,
                sizeListener, errorListener, volume);
    }
    public static Object videoGetPlayer(Object engine) {
        return ((VideoEngine) engine).getPlayer();
    }
    public static Object videoGetSurface(Object engine) {
        return ((VideoEngine) engine).getSurface();
    }
    public static boolean videoStart(Object engine) {
        return ((VideoEngine) engine).start();
    }
    public static boolean videoOnPrepared(Object engine, int width, int height) {
        return ((VideoEngine) engine).onPrepared(width, height);
    }
    public static void videoMarkError(Object engine) {
        ((VideoEngine) engine).markError();
    }
    public static void videoRelease(Object engine) {
        ((VideoEngine) engine).release();
    }
    public static void videoPause(Object engine) {
        ((VideoEngine) engine).pause();
    }
    public static boolean videoResume(Object engine) {
        return ((VideoEngine) engine).resume();
    }
    public static synchronized void shutdown() { initialized = false; }
}