package com.chatwallcore;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.ByteBuffer;
import java.util.concurrent.locks.LockSupport;

/**
 * Engine-owned, video-only MediaExtractor/MediaCodec playback session.
 *
 * One extractor and one decoder remain alive across loop boundaries. The extractor
 * seeks to the first sync sample; the decoder is never sent EOS and is never flushed.
 * Audio tracks are intentionally ignored because chat wallpapers are muted.
 */
public final class MediaCodecVideoEngine {
    private static final int SEEK_TO_PREVIOUS_SYNC = 0;
    private static final int SAMPLE_FLAG_SYNC = 1;
    private static final int BUFFER_FLAG_CODEC_CONFIG = 2;
    private static final long DEQUEUE_TIMEOUT_US = 10000L;
    private static final int IDLE = 0, PREPARING = 1, PLAYING = 2,
            PAUSED = 3, ERROR = 4, RELEASED = 5;

    private final NativeGraphics.Renderer renderer;
    private final Object lock = new Object();
    private volatile boolean cancelled;
    private volatile boolean active;
    private volatile boolean prepared;
    private volatile int state = IDLE;
    private volatile int videoWidth;
    private volatile int videoHeight;
    private volatile long durationUs;
    private volatile String lastError = "";
    private long sourceId;
    private Object extractor;
    private Object codec;
    private Object surface;
    private Object mainHandler;
    private Thread decoderThread;
    private Runnable preparedListener;
    private Runnable errorListener;
    private Runnable frameListener;
    private boolean threadStarted;
    private long loops, inputSamples, outputFrames, ptsRegressions;
    private long maxOutputGapNs, maxLoopGapNs, lastOutputPtsUs = -1L;
    private long lastOutputRealtimeNs, maxQueuedPtsUs = -1L;
    private long frameDurationUs = 33333L, framePumpFailures, pausedCount;
    private volatile long pausedAtNs, accumulatedPauseNs;

    public MediaCodecVideoEngine(NativeGraphics.Renderer renderer) {
        if (renderer == null) throw new IllegalArgumentException("Renderer is required");
        this.renderer = renderer;
    }

    public boolean isBoundToRenderer(NativeGraphics.Renderer candidate) {
        return renderer == candidate;
    }

    /** Configures one decoder synchronously, then starts its persistent decode worker. */
    public boolean createSessionFromSource(String path, long videoSourceId,
            Runnable onPrepared, Runnable onError, Runnable onFrame) {
        synchronized (lock) {
            if (path == null || path.length() == 0 || videoSourceId == 0L
                    || onPrepared == null || onError == null || onFrame == null) {
                lastError = "Invalid MediaCodec session arguments";
                state = ERROR;
                return false;
            }
            if (decoderThread != null || extractor != null || codec != null || surface != null) {
                lastError = "Existing MediaCodec session must be destroyed before rebinding";
                state = ERROR;
                return false;
            }
            Object texture = renderer.getVideoSourceSurfaceTexture(videoSourceId);
            if (texture == null) {
                lastError = "Engine video source SurfaceTexture is unavailable";
                state = ERROR;
                return false;
            }
            sourceId = videoSourceId;
            preparedListener = onPrepared;
            errorListener = onError;
            frameListener = onFrame;
            cancelled = false;
            active = true;
            prepared = false;
            state = PREPARING;
            lastError = "";
            loops = inputSamples = outputFrames = ptsRegressions = 0L;
            maxOutputGapNs = maxLoopGapNs = lastOutputRealtimeNs = 0L;
            lastOutputPtsUs = maxQueuedPtsUs = -1L;
            pausedCount = framePumpFailures = 0L;
            pausedAtNs = accumulatedPauseNs = 0L;
            try {
                Class<?> surfaceTextureClass = Class.forName("android.graphics.SurfaceTexture");
                Class<?> surfaceClass = Class.forName("android.view.Surface");
                surface = surfaceClass.getConstructor(surfaceTextureClass).newInstance(texture);

                Class<?> extractorClass = Class.forName("android.media.MediaExtractor");
                extractor = extractorClass.getConstructor().newInstance();
                call(extractor, "setDataSource", new Class<?>[] { String.class },
                        new Object[] { path });

                int track = -1;
                Object format = null;
                int tracks = ((Number) call(extractor, "getTrackCount",
                        new Class<?>[0], new Object[0])).intValue();
                for (int i = 0; i < tracks; i++) {
                    Object candidate = call(extractor, "getTrackFormat",
                            new Class<?>[] { int.class }, new Object[] { Integer.valueOf(i) });
                    String mime = String.valueOf(call(candidate, "getString",
                            new Class<?>[] { String.class }, new Object[] { "mime" }));
                    if (mime.startsWith("video/")) {
                        track = i;
                        format = candidate;
                        break;
                    }
                }
                if (track < 0 || format == null) {
                    throw new IllegalArgumentException("MP4 contains no video track");
                }
                final int selectedTrack = track;
                if (!containsKey(format, "durationUs")) {
                    throw new IllegalArgumentException("Video track has no durationUs metadata");
                }
                durationUs = ((Number) call(format, "getLong",
                        new Class<?>[] { String.class }, new Object[] { "durationUs" })).longValue();
                if (durationUs <= 0L) throw new IllegalArgumentException("Invalid video durationUs");

                if (containsKey(format, "frame-rate")) {
                    int fps = integer(format, "frame-rate", 0);
                    if (fps > 0 && fps <= 240) frameDurationUs = Math.max(1L, 1000000L / fps);
                }
                videoWidth = integer(format, "width", 0);
                videoHeight = integer(format, "height", 0);
                call(extractor, "selectTrack", new Class<?>[] { int.class },
                        new Object[] { Integer.valueOf(track) });
                final long firstSampleUs = ((Number) call(extractor, "getSampleTime",
                        new Class<?>[0], new Object[0])).longValue();
                int firstFlags = ((Number) call(extractor, "getSampleFlags",
                        new Class<?>[0], new Object[0])).intValue();
                if (firstSampleUs < 0L || (firstFlags & SAMPLE_FLAG_SYNC) == 0) {
                    throw new IllegalStateException("Video track does not begin at a sync sample");
                }

                String mime = String.valueOf(call(format, "getString",
                        new Class<?>[] { String.class }, new Object[] { "mime" }));
                Class<?> codecClass = Class.forName("android.media.MediaCodec");
                codec = callStatic(codecClass, "createDecoderByType",
                        new Class<?>[] { String.class }, new Object[] { mime });
                Class<?> formatClass = Class.forName("android.media.MediaFormat");
                Class<?> cryptoClass = Class.forName("android.media.MediaCrypto");
                call(codec, "configure",
                        new Class<?>[] { formatClass, surfaceClass, cryptoClass, int.class },
                        new Object[] { format, surface, null, Integer.valueOf(0) });
                call(codec, "start", new Class<?>[0], new Object[0]);

                Class<?> looperClass = Class.forName("android.os.Looper");
                Class<?> handlerClass = Class.forName("android.os.Handler");
                Object looper = callStatic(looperClass, "getMainLooper",
                        new Class<?>[0], new Object[0]);
                mainHandler = handlerClass.getConstructor(looperClass).newInstance(looper);
                if (!renderer.startVideoFramePump(sourceId, frameListener, mainHandler)) {
                    synchronized (lock) { framePumpFailures++; }
                    throw new IllegalStateException("Engine video frame pump could not start");
                }

                prepared = true;
                state = PLAYING;
                decoderThread = new Thread(new Runnable() {
                    @Override public void run() { decodeLoop(firstSampleUs, selectedTrack); }
                }, "ChatWallMediaCodecVideo");
                decoderThread.setDaemon(true);
                decoderThread.start();
                threadStarted = true;
                post(mainHandler, preparedListener);
                return true;
            } catch (Throwable failure) {
                lastError = describe(failure);
                state = ERROR;
                cancelled = true;
                active = false;
                try { renderer.stopVideoFramePump(sourceId); } catch (Throwable ignored) {}
                cleanupResources();
                return false;
            }
        }
    }

    private void decodeLoop(long firstSampleUs, int videoTrack) {
        Object localExtractor = extractor;
        Object localCodec = codec;
        long cycleBaseUs = 0L;
        long timelineOriginNs = Long.MIN_VALUE;
        long boundaryPtsUs = -1L;
        boolean boundaryPending = false;
        try {
            Class<?> infoClass = Class.forName("android.media.MediaCodec$BufferInfo");
            Object info = infoClass.getConstructor().newInstance();
            Field sizeField = infoClass.getField("size");
            Field ptsField = infoClass.getField("presentationTimeUs");
            Field flagsField = infoClass.getField("flags");
            Class<?> byteBufferClass = Class.forName("java.nio.ByteBuffer");

            while (!cancelled) {
                if (!active) {
                    drainWhilePaused(localCodec, info, infoClass, sizeField, flagsField);
                    Thread.sleep(2L);
                    continue;
                }

                int inputIndex = -1;
                long sampleTimeUs = ((Number) call(localExtractor, "getSampleTime",
                        new Class<?>[0], new Object[0])).longValue();
                int sampleTrack = ((Number) call(localExtractor, "getSampleTrackIndex",
                        new Class<?>[0], new Object[0])).intValue();
                if (sampleTrack < 0 || sampleTimeUs < 0L) {
                    // Rewind the same extractor. Never queue EOS and never flush this decoder.
                    call(localExtractor, "seekTo", new Class<?>[] { long.class, int.class },
                            new Object[] { Long.valueOf(0L), Integer.valueOf(SEEK_TO_PREVIOUS_SYNC) });
                    int flags = ((Number) call(localExtractor, "getSampleFlags",
                            new Class<?>[0], new Object[0])).intValue();
                    int track = ((Number) call(localExtractor, "getSampleTrackIndex",
                            new Class<?>[0], new Object[0])).intValue();
                    if (track != videoTrack || (flags & SAMPLE_FLAG_SYNC) == 0) {
                        throw new IllegalStateException("Loop seek did not land on a video sync sample");
                    }
                    cycleBaseUs = Math.max(cycleBaseUs + durationUs,
                            maxQueuedPtsUs < 0L ? cycleBaseUs + durationUs
                                    : maxQueuedPtsUs + frameDurationUs);
                    boundaryPtsUs = cycleBaseUs;
                    boundaryPending = true;
                    synchronized (lock) { loops++; }
                } else {
                    inputIndex = ((Number) call(localCodec, "dequeueInputBuffer",
                            new Class<?>[] { long.class },
                            new Object[] { Long.valueOf(DEQUEUE_TIMEOUT_US) })).intValue();
                    if (inputIndex >= 0) {
                        ByteBuffer input = (ByteBuffer) call(localCodec, "getInputBuffer",
                                new Class<?>[] { int.class }, new Object[] { Integer.valueOf(inputIndex) });
                        if (input == null) throw new IllegalStateException("MediaCodec returned a null input buffer");
                        input.clear();
                        int sampleSize = ((Number) call(localExtractor, "readSampleData",
                                new Class<?>[] { byteBufferClass, int.class },
                                new Object[] { input, Integer.valueOf(0) })).intValue();
                        if (sampleSize < 0) throw new IllegalStateException("Extractor sample read failed");
                        // Preserve extractor PTS within a pass (B-frame decode order may be non-monotonic).
                        long ptsUs = cycleBaseUs + sampleTimeUs - firstSampleUs;
                        int sampleFlags = ((Number) call(localExtractor, "getSampleFlags",
                                new Class<?>[0], new Object[0])).intValue();
                        call(localCodec, "queueInputBuffer",
                                new Class<?>[] { int.class, int.class, int.class, long.class, int.class },
                                new Object[] { Integer.valueOf(inputIndex), Integer.valueOf(0),
                                        Integer.valueOf(sampleSize), Long.valueOf(ptsUs),
                                        Integer.valueOf(sampleFlags) });
                        maxQueuedPtsUs = Math.max(maxQueuedPtsUs, ptsUs);
                        synchronized (lock) { inputSamples++; }
                        call(localExtractor, "advance", new Class<?>[0], new Object[0]);
                    }
                }

                int outputIndex = ((Number) call(localCodec, "dequeueOutputBuffer",
                        new Class<?>[] { infoClass, long.class },
                        new Object[] { info, Long.valueOf(DEQUEUE_TIMEOUT_US) })).intValue();
                if (outputIndex >= 0) {
                    int size = sizeField.getInt(info);
                    long ptsUs = ptsField.getLong(info);
                    int flags = flagsField.getInt(info);
                    if (size > 0 && (flags & BUFFER_FLAG_CODEC_CONFIG) == 0 && active) {
                        long now = System.nanoTime();
                        // Anchor the media clock to the first decoded output, not worker startup.
                        // Then explicitly pace buffer release: SurfaceTexture consumers do not
                        // consistently honor MediaCodec's requested render timestamp as a throttle.
                        if (timelineOriginNs == Long.MIN_VALUE) {
                            timelineOriginNs = now - accumulatedPauseNs - Math.max(0L, ptsUs) * 1000L;
                        }
                        if (!awaitPresentationTime(timelineOriginNs, ptsUs)) break;
                        long renderAt = timelineOriginNs + accumulatedPauseNs + Math.max(0L, ptsUs) * 1000L;
                        call(localCodec, "releaseOutputBuffer",
                                new Class<?>[] { int.class, long.class },
                                new Object[] { Integer.valueOf(outputIndex), Long.valueOf(renderAt) });
                        synchronized (lock) {
                            outputFrames++;
                            if (lastOutputPtsUs >= 0L && ptsUs < lastOutputPtsUs) ptsRegressions++;
                            if (lastOutputRealtimeNs > 0L) {
                                long gap = Math.max(0L, now - lastOutputRealtimeNs);
                                maxOutputGapNs = Math.max(maxOutputGapNs, gap);
                                if (boundaryPending && ptsUs >= boundaryPtsUs) {
                                    maxLoopGapNs = Math.max(maxLoopGapNs, gap);
                                    boundaryPending = false;
                                }
                            }
                            lastOutputRealtimeNs = now;
                            lastOutputPtsUs = ptsUs;
                        }
                    } else {
                        call(localCodec, "releaseOutputBuffer",
                                new Class<?>[] { int.class, boolean.class },
                                new Object[] { Integer.valueOf(outputIndex), Boolean.FALSE });
                    }
                } else if (outputIndex == -2) {
                    updateOutputFormat(localCodec);
                } else if (inputIndex < 0) {
                    Thread.sleep(1L);
                }
            }
        } catch (InterruptedException interrupted) {
            if (!cancelled) fail(interrupted);
            Thread.currentThread().interrupt();
        } catch (Throwable failure) {
            if (!cancelled) fail(failure);
        } finally {
            synchronized (lock) {
                active = false;
                prepared = false;
                if (state != ERROR) state = RELEASED;
            }
            cleanupResources();
        }
    }

    /** Waits for the source PTS deadline without blocking UI or renderer threads. */
    private boolean awaitPresentationTime(long timelineOriginNs, long ptsUs)
            throws InterruptedException {
        while (!cancelled) {
            if (!active) {
                Thread.sleep(2L);
                continue;
            }
            long renderAtNs = timelineOriginNs + accumulatedPauseNs
                    + Math.max(0L, ptsUs) * 1000L;
            long remainingNs = renderAtNs - System.nanoTime();
            if (remainingNs <= 0L) return true;
            LockSupport.parkNanos(Math.min(remainingNs, 5000000L));
            if (Thread.interrupted()) throw new InterruptedException();
        }
        return false;
    }

    private void drainWhilePaused(Object currentCodec, Object info, Class<?> infoClass,
            Field sizeField, Field flagsField) throws Exception {
        int output = ((Number) call(currentCodec, "dequeueOutputBuffer",
                new Class<?>[] { infoClass, long.class },
                new Object[] { info, Long.valueOf(DEQUEUE_TIMEOUT_US) })).intValue();
        if (output >= 0) {
            call(currentCodec, "releaseOutputBuffer",
                    new Class<?>[] { int.class, boolean.class },
                    new Object[] { Integer.valueOf(output), Boolean.FALSE });
        } else if (output == -2) {
            updateOutputFormat(currentCodec);
        }
    }

    private void updateOutputFormat(Object currentCodec) {
        try {
            Object format = call(currentCodec, "getOutputFormat", new Class<?>[0], new Object[0]);
            videoWidth = integer(format, "width", videoWidth);
            videoHeight = integer(format, "height", videoHeight);
        } catch (Throwable ignored) {}
    }

    private void fail(Throwable failure) {
        synchronized (lock) {
            if (cancelled) return;
            lastError = describe(failure);
            state = ERROR;
            active = false;
        }
        try { renderer.stopVideoFramePump(sourceId); } catch (Throwable ignored) {}
        post(mainHandler, errorListener);
    }

    public boolean pause() {
        synchronized (lock) {
            if (cancelled || !prepared) return false;
            if (!active) return true;
            active = false;
            pausedAtNs = System.nanoTime();
            pausedCount++;
            state = PAUSED;
        }
        try { renderer.stopVideoFramePump(sourceId); } catch (Throwable ignored) {}
        return true;
    }

    public boolean resume() {
        synchronized (lock) {
            if (cancelled || !prepared) return false;
            if (active) return true;
            if (!renderer.startVideoFramePump(sourceId, frameListener, mainHandler)) {
                framePumpFailures++;
                lastError = "Engine video frame pump could not resume";
                state = ERROR;
                active = false;
                post(mainHandler, errorListener);
                return false;
            }
            if (pausedAtNs > 0L) {
                accumulatedPauseNs += Math.max(0L, System.nanoTime() - pausedAtNs);
                pausedAtNs = 0L;
            }
            active = true;
            state = PLAYING;
            lock.notifyAll();
            return true;
        }
    }

    public void release() {
        synchronized (lock) {
            if (cancelled && !threadStarted) return;
            cancelled = true;
            active = false;
        }
        try { renderer.stopVideoFramePump(sourceId); } catch (Throwable ignored) {}
        Thread worker = decoderThread;
        if (worker != null && worker != Thread.currentThread()) {
            worker.interrupt();
            boolean interrupted = false;
            for (;;) {
                try { worker.join(); break; }
                catch (InterruptedException ignored) { interrupted = true; }
            }
            if (interrupted) Thread.currentThread().interrupt();
        } else if (!threadStarted) {
            cleanupResources();
        }
        synchronized (lock) {
            prepared = false;
            state = RELEASED;
            preparedListener = errorListener = frameListener = null;
            decoderThread = null;
            threadStarted = false;
        }
    }


    private void cleanupResources() {
        Object oldCodec, oldExtractor, oldSurface;
        synchronized (lock) {
            oldCodec = codec; codec = null;
            oldExtractor = extractor; extractor = null;
            oldSurface = surface; surface = null;
        }
        if (oldCodec != null) {
            try { call(oldCodec, "stop", new Class<?>[0], new Object[0]); } catch (Throwable ignored) {}
            try { call(oldCodec, "release", new Class<?>[0], new Object[0]); } catch (Throwable ignored) {}
        }
        if (oldExtractor != null) {
            try { call(oldExtractor, "release", new Class<?>[0], new Object[0]); } catch (Throwable ignored) {}
        }
        if (oldSurface != null) {
            try { call(oldSurface, "release", new Class<?>[0], new Object[0]); } catch (Throwable ignored) {}
        }
    }

    public int[] getVideoInfo() {
        return new int[] { videoWidth, videoHeight };
    }

    public long[] getStats() {
        synchronized (lock) {
            return new long[] { state, active ? 1L : 0L, prepared ? 1L : 0L,
                    videoWidth, videoHeight, durationUs, loops, inputSamples, outputFrames,
                    ptsRegressions, maxOutputGapNs, maxLoopGapNs, lastOutputPtsUs,
                    lastOutputRealtimeNs, framePumpFailures, pausedCount };
        }
    }

    public String getLastError() { return lastError; }
    public int getState() { return state; }

    private static boolean containsKey(Object format, String key) {
        try { return Boolean.TRUE.equals(call(format, "containsKey",
                new Class<?>[] { String.class }, new Object[] { key })); }
        catch (Throwable ignored) { return false; }
    }

    private static int integer(Object format, String key, int fallback) {
        try { return ((Number) call(format, "getInteger",
                new Class<?>[] { String.class }, new Object[] { key })).intValue(); }
        catch (Throwable ignored) { return fallback; }
    }

    private static void post(Object handler, Runnable callback) {
        if (handler == null || callback == null) return;
        try { call(handler, "post", new Class<?>[] { Runnable.class }, new Object[] { callback }); }
        catch (Throwable ignored) {}
    }

    private static String describe(Throwable failure) {
        Throwable current = failure;
        while (current.getCause() != null && current.getCause() != current) current = current.getCause();
        String message = current.getMessage();
        return current.getClass().getSimpleName() + (message == null ? "" : ": " + message);
    }

    private static Object call(Object target, String name, Class<?>[] types, Object[] args)
            throws Exception {
        Method method = target.getClass().getMethod(name, types);
        return method.invoke(target, args);
    }

    private static Object callStatic(Class<?> target, String name, Class<?>[] types, Object[] args)
            throws Exception {
        Method method = target.getMethod(name, types);
        return method.invoke(null, args);
    }
}
