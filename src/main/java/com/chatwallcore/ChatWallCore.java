package com.chatwallcore;

import java.util.HashMap;
import java.util.Map;

/**
 * Static integer-handle bridge for embedded Python runtimes.
 * No object whose class was loaded by the secondary DexClassLoader crosses
 * the Python/Java boundary.
 */
public final class ChatWallCore {
    public static final String VERSION = "0.4.2";
    private static volatile boolean initialized;
    private static final Map<Integer, VideoEngine> VIDEO_ENGINES = new HashMap<Integer, VideoEngine>();
    private static int nextVideoId = 1;

    private ChatWallCore() {}

    public static synchronized boolean initialize() {
        initialized = true;
        return true;
    }

    public static boolean isInitialized() { return initialized; }

    private static synchronized VideoEngine findVideoEngine(int id) {
        return VIDEO_ENGINES.get(Integer.valueOf(id));
    }

    public static synchronized int createVideoEngine() {
        if (!initialized) initialize();
        int id = nextVideoId++;
        if (nextVideoId <= 0) nextVideoId = 1;
        VIDEO_ENGINES.put(Integer.valueOf(id), new VideoEngine());
        return id;
    }

    // Use double at the reflection boundary: embedded Python bridges naturally
    // box Python float literals as java.lang.Double. Narrow explicitly here.
    public static boolean videoCreateSession(int id, String path, Object texture,
            Object preparedListener, Object sizeListener, Object errorListener, double volume) {
        VideoEngine engine = findVideoEngine(id);
        return engine != null && engine.createSession(path, texture, preparedListener,
                sizeListener, errorListener, (float) volume);
    }
    public static boolean videoStart(int id) {
        VideoEngine engine = findVideoEngine(id);
        return engine != null && engine.start();
    }
    public static boolean videoOnPrepared(int id, int width, int height) {
        VideoEngine engine = findVideoEngine(id);
        return engine != null && engine.onPrepared(width, height);
    }
    public static void videoMarkError(int id) {
        VideoEngine engine = findVideoEngine(id);
        if (engine != null) engine.markError();
    }
    public static void videoRelease(int id) {
        VideoEngine engine = findVideoEngine(id);
        if (engine != null) engine.release();
    }
    public static void videoPause(int id) {
        VideoEngine engine = findVideoEngine(id);
        if (engine != null) engine.pause();
    }
    public static boolean videoResume(int id) {
        VideoEngine engine = findVideoEngine(id);
        return engine != null && engine.resume();
    }
    public static synchronized void videoDestroy(int id) {
        VideoEngine engine = VIDEO_ENGINES.remove(Integer.valueOf(id));
        if (engine != null) engine.release();
    }
    public static synchronized void shutdown() {
        for (VideoEngine engine : VIDEO_ENGINES.values()) engine.release();
        VIDEO_ENGINES.clear();
        initialized = false;
    }
}