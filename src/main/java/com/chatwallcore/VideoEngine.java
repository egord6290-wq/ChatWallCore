package com.chatwallcore;

import java.lang.reflect.Method;

/**
 * Owns MediaPlayer lifecycle state for one wallpaper surface.
 * Android objects are accepted as Object so the core can be compiled
 * without bundling Telegram or Android framework classes.
 */
public final class VideoEngine {
    public static final int IDLE = 0;
    public static final int PREPARING = 1;
    public static final int READY = 2;
    public static final int PLAYING = 3;
    public static final int PAUSED = 4;
    public static final int ERROR = 5;
    public static final int RELEASED = 6;

    private Object player;
    private boolean active = true;
    private boolean prepared;
    private boolean rendering;
    private int state = IDLE;
    private int videoWidth;
    private int videoHeight;

    public synchronized void attach(Object mediaPlayer) {
        player = mediaPlayer;
        active = true;
        prepared = false;
        rendering = false;
        videoWidth = 0;
        videoHeight = 0;
        state = mediaPlayer == null ? IDLE : PREPARING;
    }

    public synchronized boolean onPrepared(int width, int height) {
        if (player == null) return false;
        videoWidth = Math.max(0, width);
        videoHeight = Math.max(0, height);
        prepared = true;
        state = READY;
        if (active) return start();
        return true;
    }

    public synchronized boolean start() {
        if (player == null || !prepared || !active) return false;
        try {
            if (!isPlaying(player)) invoke(player, "start");
            rendering = true;
            state = PLAYING;
            return true;
        } catch (Throwable ignored) {
            rendering = false;
            state = ERROR;
            return false;
        }
    }

    public synchronized void pause() {
        active = false;
        if (player == null || !prepared) {
            if (state != RELEASED) state = PAUSED;
            return;
        }
        try {
            if (isPlaying(player)) invoke(player, "pause");
        } catch (Throwable ignored) {
        }
        rendering = false;
        state = PAUSED;
    }

    public synchronized boolean resume() {
        active = true;
        if (player == null || !prepared) return false;
        return start();
    }

    public synchronized void markError() {
        rendering = false;
        prepared = false;
        state = ERROR;
    }

    /** Releases the attached MediaPlayer exactly once. */
    public synchronized void release() {
        Object old = player;
        player = null;
        prepared = false;
        rendering = false;
        active = false;
        state = RELEASED;
        if (old != null) {
            try { invoke(old, "release"); } catch (Throwable ignored) {}
        }
    }

    public synchronized boolean isPrepared() { return prepared; }
    public synchronized boolean isRendering() { return rendering; }
    public synchronized boolean isActive() { return active; }
    public synchronized int getState() { return state; }
    public synchronized int getVideoWidth() { return videoWidth; }
    public synchronized int getVideoHeight() { return videoHeight; }

    private static boolean isPlaying(Object target) throws Exception {
        Object result = invoke(target, "isPlaying");
        return result instanceof Boolean && ((Boolean) result).booleanValue();
    }

    private static Object invoke(Object target, String name) throws Exception {
        Method method = target.getClass().getMethod(name);
        method.setAccessible(true);
        return method.invoke(target);
    }
}
