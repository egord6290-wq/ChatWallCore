package com.chatwallcore;

import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Proxy;

/** Creates and owns Android MediaPlayer + Surface without compile-time Android dependencies. */
public final class VideoEngine {
    public static final int IDLE=0, PREPARING=1, READY=2, PLAYING=3, PAUSED=4, ERROR=5, RELEASED=6;
    private static final long LOOP_MONITOR_INTERVAL_NS = 32_000_000L;
    private static final int LOOP_POSITION_WRAP_TOLERANCE_MS = 500;
    private Object player, surface;
    private Object surfaceTexture, frameListenerProxy;
    private volatile Object frameHandler;
    private volatile Object surfaceTextureHandler;
    private volatile Object frameHandlerThread;
    private volatile Runnable frameListener;
    private volatile long frameCallbackThreadId;
    private volatile String frameCallbackThreadName = "unavailable";
    private long frameDedicatedHandlerInstallAttempts, frameDedicatedHandlerInstallFailures;
    private NativeGraphics.Renderer renderer;
    private long sourceId;
    private boolean active=true, prepared, rendering;
    private int state=IDLE, videoWidth, videoHeight;
    private int playbackDurationMs, lastPlaybackPositionMs = -1;
    private long lastLoopPollNanos;
    private long generation;
    // Diagnostic-only counters for callbacks delivered by Android's SurfaceTexture.
    private long frameCallbacks, frameAccepted, frameDroppedNoPlayer, frameDroppedInactive;
    private long frameDroppedStaleGeneration, frameDroppedStaleSource, frameMissingHandler;
    private long frameDispatchAttempts, frameDispatchFailures;
    private long frameListenerInstallAttempts, frameListenerInstallFailures;
    private long frameListenerReinstallAttempts, frameListenerReinstallFailures;

    private synchronized void resetFrameListenerStats() {
        frameCallbacks = frameAccepted = frameDroppedNoPlayer = frameDroppedInactive = 0L;
        frameDroppedStaleGeneration = frameDroppedStaleSource = frameMissingHandler = 0L;
        frameDispatchAttempts = frameDispatchFailures = 0L;
        frameListenerInstallAttempts = frameListenerInstallFailures = 0L;
        frameListenerReinstallAttempts = frameListenerReinstallFailures = 0L;
        frameDedicatedHandlerInstallAttempts = frameDedicatedHandlerInstallFailures = 0L;
        frameCallbackThreadId = 0L;
        frameCallbackThreadName = "unavailable";
    }

    /** Snapshot of Android callback delivery and Engine-side filtering; diagnostic only. */
    /**
     * Snapshot callback counters under the VideoEngine lock, then query MediaPlayer
     * outside that lock so diagnostic reads cannot hold up SurfaceTexture callbacks.
     * Appended fields: duration_ms, current_position_ms, is_playing (1/0; -1 unavailable).
     */
    public long[] getFrameListenerStats() {
        long[] counters;
        Object currentPlayer;
        boolean playerPrepared;
        synchronized (this) {
            counters = new long[] {
                frameCallbacks, frameAccepted, frameDroppedNoPlayer, frameDroppedInactive,
                frameDroppedStaleGeneration, frameDroppedStaleSource, frameMissingHandler,
                frameDispatchAttempts, frameDispatchFailures, generation, state, active ? 1L : 0L,
                identityHash(surfaceTexture), identityHash(frameListenerProxy), identityHash(surfaceTextureHandler),
                identityHash(player), identityHash(surface), frameListenerInstallAttempts,
                frameListenerInstallFailures, frameListenerReinstallAttempts, frameListenerReinstallFailures,
                identityHash(frameHandlerThread), frameCallbackThreadId,
                frameDedicatedHandlerInstallAttempts, frameDedicatedHandlerInstallFailures,
                identityHash(frameHandler)
            };
            currentPlayer = player;
            playerPrepared = prepared;
        }
        long durationMs = readPlayerLong(currentPlayer, "getDuration", playerPrepared);
        long positionMs = readPlayerLong(currentPlayer, "getCurrentPosition", playerPrepared);
        long playing = readPlayerPlaying(currentPlayer, playerPrepared);
        long[] result = new long[counters.length + 3];
        System.arraycopy(counters, 0, result, 0, counters.length);
        result[counters.length] = durationMs;
        result[counters.length + 1] = positionMs;
        result[counters.length + 2] = playing;
        return result;
    }

    private static long readPlayerLong(Object target, String method, boolean ready) {
        if (target == null || !ready) return -1L;
        try {
            Object value = invoke(target, method, new Class<?>[0], new Object[0]);
            return value instanceof Number ? ((Number) value).longValue() : -1L;
        } catch (Throwable ignored) {
            return -1L;
        }
    }

    private static long readPlayerPlaying(Object target, boolean ready) {
        if (target == null || !ready) return -1L;
        try {
            Object value = invoke(target, "isPlaying", new Class<?>[0], new Object[0]);
            return Boolean.TRUE.equals(value) ? 1L : 0L;
        } catch (Throwable ignored) {
            return -1L;
        }
    }

    private static long identityHash(Object value) {
        return value == null ? 0L : (long) System.identityHashCode(value);
    }

    public synchronized String getFrameCallbackThreadName() { return frameCallbackThreadName; }

    /** Re-registers the exact existing listener and Handler; diagnostic experiment only. */
    public synchronized boolean diagnosticReinstallFrameListener() {
        frameListenerReinstallAttempts++;
        if (surfaceTexture == null || frameListenerProxy == null || surfaceTextureHandler == null) {
            frameListenerReinstallFailures++;
            return false;
        }
        try {
            Class<?> listenerClass = Class.forName(
                    "android.graphics.SurfaceTexture$OnFrameAvailableListener");
            Class<?> handlerClass = Class.forName("android.os.Handler");
            surfaceTexture.getClass().getMethod(
                    "setOnFrameAvailableListener", listenerClass, handlerClass)
                    .invoke(surfaceTexture, frameListenerProxy, surfaceTextureHandler);
            return true;
        } catch (Throwable failure) {
            frameListenerReinstallFailures++;
            return false;
        }
    }

    /** Moves the same listener to an isolated HandlerThread; diagnostic experiment only. */
    public synchronized boolean diagnosticReinstallFrameListenerOnDedicatedThread() {
        frameDedicatedHandlerInstallAttempts++;
        if (surfaceTexture == null || frameListenerProxy == null) {
            frameDedicatedHandlerInstallFailures++;
            return false;
        }
        Object newThread = null;
        Object oldHandler = surfaceTextureHandler;
        Object oldThread = frameHandlerThread;
        try {
            Class<?> threadClass = Class.forName("android.os.HandlerThread");
            Class<?> looperClass = Class.forName("android.os.Looper");
            Class<?> handlerClass = Class.forName("android.os.Handler");
            Class<?> listenerClass = Class.forName(
                    "android.graphics.SurfaceTexture$OnFrameAvailableListener");
            newThread = threadClass.getConstructor(String.class)
                    .newInstance("ChatWallVideoFrameCallbacks");
            threadClass.getMethod("start").invoke(newThread);
            Object looper = threadClass.getMethod("getLooper").invoke(newThread);
            Object newHandler = handlerClass.getConstructor(looperClass).newInstance(looper);
            frameHandlerThread = newThread;
            surfaceTextureHandler = newHandler;
            surfaceTexture.getClass().getMethod(
                    "setOnFrameAvailableListener", listenerClass, handlerClass)
                    .invoke(surfaceTexture, frameListenerProxy, newHandler);
            if (oldThread != null) quitHandlerThread(oldThread);
            return true;
        } catch (Throwable failure) {
            surfaceTextureHandler = oldHandler;
            frameHandlerThread = oldThread;
            frameDedicatedHandlerInstallFailures++;
            if (newThread != null) quitHandlerThread(newThread);
            return false;
        }
    }

    private static void quitHandlerThread(Object thread) {
        if (thread == null) return;
        try {
            thread.getClass().getMethod("quitSafely").invoke(thread);
        } catch (Throwable unavailable) {
            try { thread.getClass().getMethod("quit").invoke(thread); }
            catch (Throwable ignored) {}
        }
    }

    public VideoEngine() {}

    public VideoEngine(NativeGraphics.Renderer renderer) {
        this.renderer = renderer;
    }

    public synchronized boolean isBoundToRenderer(NativeGraphics.Renderer candidate) {
        return renderer != null && renderer == candidate;
    }

    /** Creates MediaPlayer output for an Engine-owned SurfaceTexture source. */
    public synchronized boolean createSessionFromSource(String path, long videoSourceId,
            Object preparedListener, Object sizeListener, Object errorListener,
            Runnable frameListener, float volume) {
        if (renderer == null || videoSourceId == 0L) return false;
        Object texture = renderer.getVideoSourceSurfaceTexture(videoSourceId);
        if (texture == null) return false;
        if (sourceId == videoSourceId) {
            generation++;
            releaseObjects(true);
            prepared = false;
            rendering = false;
            active = false;
            state = RELEASED;
        } else {
            release();
        }
        resetFrameListenerStats();
        sourceId = videoSourceId;
        surfaceTexture = texture;
        renderer.resetVideoLoopCache(sourceId);
        this.frameListener = frameListener;
        if (!createSessionInternal(path, texture, preparedListener,
                sizeListener, errorListener, volume)) return false;
        if (!installFrameAvailableListener()) {
            release();
            return false;
        }
        return prepareAsync();
    }

    private boolean installFrameAvailableListener() {
        try {
            final long source = sourceId;
            final long sourceGeneration = generation;
            Class<?> listenerClass = Class.forName(
                    "android.graphics.SurfaceTexture$OnFrameAvailableListener");
            Class<?> looperClass = Class.forName("android.os.Looper");
            Class<?> handlerClass = Class.forName("android.os.Handler");
            Object looper = looperClass.getMethod("getMainLooper").invoke(null);
            Object handler = handlerClass.getConstructor(looperClass).newInstance(looper);
            InvocationHandler invocation = new InvocationHandler() {
                @Override public Object invoke(Object proxy, Method method, Object[] args) throws Throwable {
                    if ("hashCode".equals(method.getName())) return Integer.valueOf(System.identityHashCode(proxy));
                    if ("equals".equals(method.getName())) return Boolean.valueOf(
                            args != null && args.length == 1 && proxy == args[0]);
                    if ("toString".equals(method.getName())) return "ChatWallEngineVideoFrameListener";
                    if ("onFrameAvailable".equals(method.getName())) {
                        synchronized (VideoEngine.this) {
                            frameCallbacks++;
                            frameCallbackThreadId = Thread.currentThread().getId();
                            frameCallbackThreadName = Thread.currentThread().getName();
                            if (player == null) {
                                frameDroppedNoPlayer++;
                                return null;
                            }
                            if (!active) {
                                frameDroppedInactive++;
                                return null;
                            }
                            if (generation != sourceGeneration) {
                                frameDroppedStaleGeneration++;
                                return null;
                            }
                            if (sourceId != source) {
                                frameDroppedStaleSource++;
                                return null;
                            }
                            if (frameHandler == null) frameMissingHandler++;
                            frameAccepted++;
                            frameDispatchAttempts++;
                        }
                        try {
                            renderer.scheduleVideoFrame(source, frameListener, frameHandler);
                        } catch (Throwable failure) {
                            synchronized (VideoEngine.this) {
                                frameDispatchFailures++;
                            }
                            throw failure;
                        }
                    }
                    return null;
                }
            };
            Object proxy = Proxy.newProxyInstance(listenerClass.getClassLoader(),
                    new Class<?>[] { listenerClass }, invocation);
            Method setListener = surfaceTexture.getClass().getMethod(
                    "setOnFrameAvailableListener", listenerClass, handlerClass);
            frameListenerInstallAttempts++;
            setListener.invoke(surfaceTexture, proxy, handler);
            frameListenerProxy = proxy;
            frameHandler = handler;
            surfaceTextureHandler = handler;
            return true;
        } catch (Throwable failure) {
            frameListenerInstallFailures++;
            markError();
            return false;
        }
    }

    public synchronized boolean createSession(String path,Object texture,Object preparedListener,
            Object sizeListener,Object errorListener,float volume) {
        release();
        if (!createSessionInternal(path, texture, preparedListener,
                sizeListener, errorListener, volume)) return false;
        return prepareAsync();
    }

    private boolean createSessionInternal(String path,Object texture,Object preparedListener,
            Object sizeListener,Object errorListener,float volume) {
        try {
            Class<?> textureClass=Class.forName("android.graphics.SurfaceTexture");
            Class<?> surfaceClass=Class.forName("android.view.Surface");
            Object newSurface=surfaceClass.getConstructor(textureClass).newInstance(texture);
            Class<?> mpClass=Class.forName("android.media.MediaPlayer");
            Object mp=mpClass.getConstructor().newInstance();
            invoke(mp,"setSurface",new Class<?>[]{surfaceClass},new Object[]{newSurface});
            invoke(mp,"setDataSource",new Class<?>[]{String.class},new Object[]{path});
            invoke(mp,"setLooping",new Class<?>[]{boolean.class},new Object[]{Boolean.TRUE});
            invoke(mp,"setVolume",new Class<?>[]{float.class,float.class},
                    new Object[]{Float.valueOf(volume),Float.valueOf(volume)});
            setListener(mp,"setOnPreparedListener","android.media.MediaPlayer$OnPreparedListener",preparedListener);
            setListener(mp,"setOnVideoSizeChangedListener","android.media.MediaPlayer$OnVideoSizeChangedListener",sizeListener);
            setListener(mp,"setOnErrorListener","android.media.MediaPlayer$OnErrorListener",errorListener);
            player=mp; surface=newSurface; active=true; prepared=false; rendering=false;
            videoWidth=videoHeight=0; playbackDurationMs=0; lastPlaybackPositionMs=-1;
            lastLoopPollNanos=0L; state=PREPARING; generation++;
            return true;
        } catch(Throwable failure) {
            state=ERROR; releaseObjects(false); return false;
        }
    }

    private boolean prepareAsync() {
        try {
            if (player == null) return false;
            invoke(player, "prepareAsync", new Class<?>[0], new Object[0]);
            return true;
        } catch (Throwable failure) {
            state = ERROR;
            releaseObjects(false);
            return false;
        }
    }

    private static void setListener(Object mp,String method,String type,Object listener) throws Exception {
        invoke(mp,method,new Class<?>[]{Class.forName(type)},new Object[]{listener});
    }
    public synchronized Object getPlayer(){return player;}
    public synchronized Object getSurface(){return surface;}
    public synchronized long getGeneration(){return generation;}
    public synchronized boolean onPrepared(int w,int h){
        if(player==null)return false; videoWidth=Math.max(0,w); videoHeight=Math.max(0,h);
        try { playbackDurationMs=((Number)invoke(player,"getDuration",new Class<?>[0],new Object[0])).intValue(); }
        catch(Throwable ignored) { playbackDurationMs=0; }
        prepared=true; state=READY; return !active || start();
    }
    public synchronized boolean start(){
        if(player==null||!prepared||!active)return false;
        try {
            Object p=invoke(player,"isPlaying",new Class<?>[0],new Object[0]);
            if(!Boolean.TRUE.equals(p))invoke(player,"start",new Class<?>[0],new Object[0]);
            if(playbackDurationMs<=0) {
                try { playbackDurationMs=((Number)invoke(player,"getDuration",new Class<?>[0],new Object[0])).intValue(); }
                catch(Throwable ignored) {}
            }
            try { lastPlaybackPositionMs=((Number)invoke(player,"getCurrentPosition",new Class<?>[0],new Object[0])).intValue(); }
            catch(Throwable ignored) { lastPlaybackPositionMs=-1; }
            lastLoopPollNanos=0L;
            rendering=true;state=PLAYING;
            if(renderer!=null && sourceId!=0L
                    && !renderer.startVideoFramePump(sourceId, frameListener, frameHandler,
                            new Runnable() {
                                @Override public void run() { checkForLoopBoundary(); }
                            })) {
                try { invoke(player,"pause",new Class<?>[0],new Object[0]); } catch(Throwable ignored) {}
                rendering=false;state=ERROR;return false;
            }
            return true;
        } catch(Throwable e){rendering=false;state=ERROR;return false;}
    }

    /** Samples MediaPlayer position and reports only a real end-to-start wrap. */
    private void checkForLoopBoundary() {
        final Object currentPlayer;
        final long currentSource;
        final long currentGeneration;
        final long pollTimeNs;
        final int durationMs;
        synchronized (this) {
            if (player == null || !active || !rendering || sourceId == 0L || playbackDurationMs <= 0) return;
            long now = System.nanoTime();
            if (lastLoopPollNanos != 0L && now - lastLoopPollNanos < LOOP_MONITOR_INTERVAL_NS) return;
            pollTimeNs = now;
            lastLoopPollNanos = pollTimeNs;
            currentPlayer = player;
            currentSource = sourceId;
            currentGeneration = generation;
            durationMs = playbackDurationMs;
        }

        final int position;
        try {
            position = ((Number)invoke(currentPlayer,"getCurrentPosition",new Class<?>[0],new Object[0])).intValue();
        } catch (Throwable unavailable) {
            return;
        }

        boolean boundary = false;
        synchronized (this) {
            if (player != currentPlayer || generation != currentGeneration || sourceId != currentSource
                    || !active || !rendering || lastLoopPollNanos != pollTimeNs) return;
            int previous = lastPlaybackPositionMs;
            int tolerance = Math.min(LOOP_POSITION_WRAP_TOLERANCE_MS,
                    Math.max(40, durationMs / 10));
            if (previous >= durationMs - tolerance && position <= tolerance && position < previous) {
                boundary = true;
            }
            lastPlaybackPositionMs = position;
        }
        if (boundary && renderer != null) renderer.notifyVideoLoopBoundary(currentSource);
    }

    public synchronized void pause(){
        active=false;
        lastPlaybackPositionMs=-1; lastLoopPollNanos=0L;
        if(renderer!=null && sourceId!=0L) renderer.stopVideoFramePump(sourceId);
        if(player!=null&&prepared)try{
            if(Boolean.TRUE.equals(invoke(player,"isPlaying",new Class<?>[0],new Object[0])))
                invoke(player,"pause",new Class<?>[0],new Object[0]);
        }catch(Throwable ignored){}
        rendering=false;if(state!=RELEASED)state=PAUSED;
    }
    public synchronized boolean resume(){active=true;return start();}
    public synchronized void markError(){
        lastPlaybackPositionMs=-1; lastLoopPollNanos=0L;
        if(renderer!=null && sourceId!=0L) renderer.stopVideoFramePump(sourceId);
        rendering=false;prepared=false;state=ERROR;
    }
    public synchronized void release(){
        generation++;releaseObjects(false);prepared=false;rendering=false;active=false;state=RELEASED;
    }
    private void releaseObjects(boolean keepSource){
        lastPlaybackPositionMs=-1; playbackDurationMs=0; lastLoopPollNanos=0L;
        if(renderer!=null && sourceId!=0L) renderer.stopVideoFramePump(sourceId);
        Object old=player, oldSurface=surface, oldTexture=surfaceTexture;
        player=null;surface=null;
        if(!keepSource)surfaceTexture=null;
        Object oldHandler = surfaceTextureHandler;
        Object oldHandlerThread = frameHandlerThread;
        if(oldTexture!=null){
            try{
                Class<?> listenerClass=Class.forName("android.graphics.SurfaceTexture$OnFrameAvailableListener");
                Class<?> handlerClass=Class.forName("android.os.Handler");
                oldTexture.getClass().getMethod("setOnFrameAvailableListener",
                        listenerClass, handlerClass).invoke(oldTexture, new Object[]{null, oldHandler});
            }catch(Throwable ignored){}
        }
        frameListenerProxy=null;frameHandler=null;surfaceTextureHandler=null;frameHandlerThread=null;frameListener=null;
        quitHandlerThread(oldHandlerThread);
        if(old!=null){
            try{setListener(old,"setOnPreparedListener","android.media.MediaPlayer$OnPreparedListener",null);}catch(Throwable ignored){}
            try{setListener(old,"setOnVideoSizeChangedListener","android.media.MediaPlayer$OnVideoSizeChangedListener",null);}catch(Throwable ignored){}
            try{setListener(old,"setOnErrorListener","android.media.MediaPlayer$OnErrorListener",null);}catch(Throwable ignored){}
            try{invoke(old,"release",new Class<?>[0],new Object[0]);}catch(Throwable ignored){}
        }
        if(oldSurface!=null)try{invoke(oldSurface,"release",new Class<?>[0],new Object[0]);}catch(Throwable ignored){}
        if(!keepSource){
            long oldSource=sourceId;sourceId=0L;
            if(renderer!=null&&oldSource!=0L)try{renderer.deleteVideoSource(oldSource);}catch(Throwable ignored){}
        }
    }
    public synchronized boolean isPrepared(){return prepared;}
    public synchronized boolean isRendering(){return rendering;}
    public synchronized boolean isActive(){return active;}
    public synchronized int getState(){return state;}
    public synchronized int getVideoWidth(){return videoWidth;}
    public synchronized int getVideoHeight(){return videoHeight;}
    private static Object invoke(Object target,String name,Class<?>[] types,Object[] args)throws Exception{
        Method m=target.getClass().getMethod(name,types);return m.invoke(target,args);
    }
}
