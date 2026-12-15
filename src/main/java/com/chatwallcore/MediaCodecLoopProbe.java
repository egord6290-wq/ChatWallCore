package com.chatwallcore;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.ByteBuffer;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Diagnostic-only single-decoder MP4 loop probe.
 *
 * The extractor is rewound to a sync sample without queuing EOS or flushing
 * MediaCodec. Presentation timestamps are offset by the track duration so the
 * decoder sees a continuous presentation timeline. Audio is intentionally not
 * decoded by this probe.
 */
public final class MediaCodecLoopProbe {
    private static final int SEEK_TO_PREVIOUS_SYNC = 0;
    private static final int SAMPLE_FLAG_SYNC = 1;
    private static final long DEQUEUE_TIMEOUT_US = 10000L;
    private static final ConcurrentHashMap<Integer, ProbeSession> ACTIVE =
            new ConcurrentHashMap<Integer, ProbeSession>();
    private static final ConcurrentHashMap<Integer, Boolean> CLOSING =
            new ConcurrentHashMap<Integer, Boolean>();

    private static final class ProbeSession {
        final AtomicBoolean cancelled = new AtomicBoolean(false);
        final AtomicBoolean started = new AtomicBoolean(false);
        final CountDownLatch finished = new CountDownLatch(1);
    }

    private MediaCodecLoopProbe() {}

    /** Registers cancellation before renderer lookup so Surface teardown cannot race probe startup. */
    public static void prepare(int rendererId) {
        if (rendererId <= 0) throw new IllegalArgumentException("Invalid renderer ID");
        Integer key = Integer.valueOf(rendererId);
        if (CLOSING.containsKey(key)) throw new IllegalStateException("Renderer teardown has already started");
        ProbeSession session = new ProbeSession();
        ProbeSession previous = ACTIVE.putIfAbsent(key, session);
        if (previous != null) throw new IllegalStateException("A MediaCodec probe is already registered for this renderer");
        // Close the race where teardown starts between the first check and registration.
        if (CLOSING.containsKey(key)) {
            session.cancelled.set(true);
            finishBeforeStart(rendererId);
            throw new IllegalStateException("Renderer teardown started while preparing the MediaCodec probe");
        }
    }

    /** Marks the renderer unavailable for new probes, then drains any active probe. */
    public static void beginTeardown(int rendererId) {
        CLOSING.put(Integer.valueOf(rendererId), Boolean.TRUE);
        cancelAndWait(rendererId);
    }

    /** Cancels an active probe and waits until its codec, callback thread and Surface are released. */
    public static void cancelAndWait(int rendererId) {
        ProbeSession session = ACTIVE.get(Integer.valueOf(rendererId));
        if (session == null) return;
        session.cancelled.set(true);
        boolean interrupted = false;
        for (;;) {
            try {
                session.finished.await();
                break;
            } catch (InterruptedException ignored) {
                interrupted = true;
            }
        }
        if (interrupted) Thread.currentThread().interrupt();
    }

    /** Completes a prepared session if renderer lookup failed before run() took ownership. */
    public static void finishBeforeStart(int rendererId) {
        Integer key = Integer.valueOf(rendererId);
        ProbeSession session = ACTIVE.get(key);
        if (session != null && session.started.compareAndSet(false, true)) {
            ACTIVE.remove(key, session);
            session.finished.countDown();
        }
    }

    public static long[] run(int rendererId, NativeGraphics.Renderer renderer, long sourceId,
            String path, int durationSeconds) throws Exception {
        if (renderer == null || sourceId == 0L || path == null || path.length() == 0) {
            throw new IllegalArgumentException("Invalid MediaCodec loop probe arguments");
        }
        if (durationSeconds < 3 || durationSeconds > 300) {
            throw new IllegalArgumentException("Probe duration must be between 3 and 300 seconds");
        }
        Integer sessionKey = Integer.valueOf(rendererId);
        ProbeSession session = ACTIVE.get(sessionKey);
        if (session == null || !session.started.compareAndSet(false, true)) {
            throw new IllegalStateException("MediaCodec probe session was not prepared or was already started");
        }

        Object extractor = null;
        Object codec = null;
        Object surface = null;
        Object callbackThread = null;
        boolean pumpStarted = false;
        final long[] callbackStats = new long[] { 0L, 0L, 0L, 0L, 0L };
        final AtomicLong previewFrames = new AtomicLong();
        final AtomicLong previewFailures = new AtomicLong();
        final AtomicLong previewLastRealtimeNs = new AtomicLong();
        final AtomicLong previewMaxGapNs = new AtomicLong();

        long trackDurationUs = 0L;
        long firstSampleTimeUs = -1L;
        long cycleBaseUs = 0L;
        long loops = 0L;
        long inputSamples = 0L;
        long outputFrames = 0L;
        long outputPtsRegressions = 0L;
        long maxOutputGapNs = 0L;
        long maxLoopGapNs = 0L;
        long lastOutputPtsUs = -1L;
        long lastOutputRealtimeNs = 0L;
        long boundaryPresentationUs = -1L;
        final AtomicLong boundaryTimestampNs = new AtomicLong();

        try {
            if (session.cancelled.get()) throw new InterruptedException("MediaCodec probe cancelled before decoder setup");
            Object texture = renderer.getVideoSourceSurfaceTexture(sourceId);
            if (texture == null) throw new IllegalStateException("Engine SurfaceTexture is unavailable");

            Class<?> surfaceTextureClass = Class.forName("android.graphics.SurfaceTexture");
            Class<?> surfaceClass = Class.forName("android.view.Surface");
            surface = surfaceClass.getConstructor(surfaceTextureClass).newInstance(texture);

            Class<?> extractorClass = Class.forName("android.media.MediaExtractor");
            extractor = extractorClass.getConstructor().newInstance();
            call(extractor, "setDataSource", new Class<?>[] { String.class }, new Object[] { path });

            int videoTrack = -1;
            Object format = null;
            int trackCount = ((Number) call(extractor, "getTrackCount",
                    new Class<?>[0], new Object[0])).intValue();
            Class<?> formatClass = Class.forName("android.media.MediaFormat");
            for (int i = 0; i < trackCount; i++) {
                Object candidate = call(extractor, "getTrackFormat",
                        new Class<?>[] { int.class }, new Object[] { Integer.valueOf(i) });
                String mime = String.valueOf(call(candidate, "getString",
                        new Class<?>[] { String.class }, new Object[] { "mime" }));
                if (mime.startsWith("video/")) {
                    videoTrack = i;
                    format = candidate;
                    break;
                }
            }
            if (videoTrack < 0 || format == null) {
                throw new IllegalArgumentException("MP4 contains no supported video track");
            }
            boolean hasDuration = Boolean.TRUE.equals(call(format, "containsKey",
                    new Class<?>[] { String.class }, new Object[] { "durationUs" }));
            if (hasDuration) {
                trackDurationUs = ((Number) call(format, "getLong",
                        new Class<?>[] { String.class }, new Object[] { "durationUs" })).longValue();
            }
            if (trackDurationUs <= 0L) {
                throw new IllegalArgumentException("Video track has no valid durationUs metadata");
            }

            call(extractor, "selectTrack", new Class<?>[] { int.class },
                    new Object[] { Integer.valueOf(videoTrack) });
            firstSampleTimeUs = ((Number) call(extractor, "getSampleTime",
                    new Class<?>[0], new Object[0])).longValue();
            if (firstSampleTimeUs < 0L) {
                throw new IllegalArgumentException("Video track has no first sample");
            }
            int firstFlags = ((Number) call(extractor, "getSampleFlags",
                    new Class<?>[0], new Object[0])).intValue();
            if ((firstFlags & SAMPLE_FLAG_SYNC) == 0) {
                throw new IllegalStateException("Extractor did not begin at a sync sample");
            }

            String mime = String.valueOf(call(format, "getString",
                    new Class<?>[] { String.class }, new Object[] { "mime" }));
            Class<?> codecClass = Class.forName("android.media.MediaCodec");
            codec = callStatic(codecClass, "createDecoderByType",
                    new Class<?>[] { String.class }, new Object[] { mime });
            Class<?> mediaCryptoClass = Class.forName("android.media.MediaCrypto");
            call(codec, "configure",
                    new Class<?>[] { formatClass, surfaceClass, mediaCryptoClass, int.class },
                    new Object[] { format, surface, null, Integer.valueOf(0) });
            call(codec, "start", new Class<?>[0], new Object[0]);

            final long probeStartNs = System.nanoTime();
            Class<?> threadClass = Class.forName("android.os.HandlerThread");
            Class<?> looperClass = Class.forName("android.os.Looper");
            Class<?> handlerClass = Class.forName("android.os.Handler");
            callbackThread = threadClass.getConstructor(String.class)
                    .newInstance("ChatWallMediaCodecProbeFrames");
            call(callbackThread, "start", new Class<?>[0], new Object[0]);
            Object callbackLooper = call(callbackThread, "getLooper",
                    new Class<?>[0], new Object[0]);
            Object callbackHandler = handlerClass.getConstructor(looperClass)
                    .newInstance(callbackLooper);
            Runnable frameListener = new Runnable() {
                @Override public void run() {
                    long now = System.nanoTime();
                    long previous = callbackStats[1];
                    callbackStats[0]++;
                    if (previous > 0L) {
                        long gap = Math.max(0L, now - previous);
                        callbackStats[2] = Math.max(callbackStats[2], gap);
                        try {
                            long surfaceTimestamp = ((Number) texture.getClass()
                                    .getMethod("getTimestamp").invoke(texture)).longValue();
                            if (boundaryTimestampNs.get() > 0L
                                    && surfaceTimestamp >= boundaryTimestampNs.get()) {
                                callbackStats[3] = Math.max(callbackStats[3], gap);
                                boundaryTimestampNs.set(0L);
                            }
                            callbackStats[4] = surfaceTimestamp;
                        } catch (Throwable ignored) {}
                    }
                    callbackStats[1] = now;
                    // Display the converted Engine RGBA texture on the diagnostic EGL Surface.
                    // The preview uses the same renderer executor as OES latching/conversion.
                    try {
                        Boolean presented = renderer.presentVideoSource(sourceId).get();
                        if (Boolean.TRUE.equals(presented)) {
                            previewFrames.incrementAndGet();
                            long presentedAtNs = System.nanoTime();
                            long previousPresentedNs = previewLastRealtimeNs.getAndSet(presentedAtNs);
                            if (previousPresentedNs > 0L) {
                                long gap = Math.max(0L, presentedAtNs - previousPresentedNs);
                                long previousMax = previewMaxGapNs.get();
                                if (gap > previousMax) previewMaxGapNs.set(gap);
                            }
                        } else {
                            previewFailures.incrementAndGet();
                        }
                    } catch (Throwable previewFailure) {
                        previewFailures.incrementAndGet();
                    }
                }
            };
            if (!renderer.startVideoFramePump(sourceId, frameListener, callbackHandler)) {
                throw new IllegalStateException("Engine continuous video frame pump could not start");
            }
            pumpStarted = true;

            Class<?> infoClass = Class.forName("android.media.MediaCodec$BufferInfo");
            Object info = infoClass.getConstructor().newInstance();
            Field sizeField = infoClass.getField("size");
            Field ptsField = infoClass.getField("presentationTimeUs");
            Field flagsField = infoClass.getField("flags");
            Class<?> byteBufferClass = Class.forName("java.nio.ByteBuffer");
            long deadlineNs = System.nanoTime() + durationSeconds * 1000000000L;
            boolean loopBoundaryPending = false;

            while (System.nanoTime() < deadlineNs) {
                if (session.cancelled.get()) {
                    throw new InterruptedException("MediaCodec loop probe cancelled by Surface teardown");
                }
                int inputIndex = -1;
                long sampleTimeUs = ((Number) call(extractor, "getSampleTime",
                        new Class<?>[0], new Object[0])).longValue();
                int sampleTrack = ((Number) call(extractor, "getSampleTrackIndex",
                        new Class<?>[0], new Object[0])).intValue();
                if (sampleTrack < 0 || sampleTimeUs < 0L) {
                    // Rewind before acquiring an input buffer: no codec buffer is
                    // held across the extractor boundary and no EOS/flush is sent.
                    call(extractor, "seekTo",
                            new Class<?>[] { long.class, int.class },
                            new Object[] { Long.valueOf(0L), Integer.valueOf(SEEK_TO_PREVIOUS_SYNC) });
                    int syncFlags = ((Number) call(extractor, "getSampleFlags",
                            new Class<?>[0], new Object[0])).intValue();
                    int syncTrack = ((Number) call(extractor, "getSampleTrackIndex",
                            new Class<?>[0], new Object[0])).intValue();
                    if (syncTrack != videoTrack || (syncFlags & SAMPLE_FLAG_SYNC) == 0) {
                        throw new IllegalStateException("Loop seek did not land on a video sync sample");
                    }
                    cycleBaseUs += trackDurationUs;
                    loops++;
                    boundaryPresentationUs = cycleBaseUs;
                    boundaryTimestampNs.set(probeStartNs + cycleBaseUs * 1000L);
                    loopBoundaryPending = true;
                } else {
                    inputIndex = ((Number) call(codec, "dequeueInputBuffer",
                            new Class<?>[] { long.class },
                            new Object[] { Long.valueOf(DEQUEUE_TIMEOUT_US) })).intValue();
                    if (inputIndex >= 0) {
                        ByteBuffer input = (ByteBuffer) call(codec, "getInputBuffer",
                                new Class<?>[] { int.class }, new Object[] { Integer.valueOf(inputIndex) });
                        if (input == null) throw new IllegalStateException("MediaCodec returned a null input buffer");
                        input.clear();
                        int sampleSize = ((Number) call(extractor, "readSampleData",
                                new Class<?>[] { byteBufferClass, int.class },
                                new Object[] { input, Integer.valueOf(0) })).intValue();
                        if (sampleSize < 0) {
                            throw new IllegalStateException("Extractor sample disappeared before loop boundary");
                        }
                        long presentationUs = cycleBaseUs + sampleTimeUs - firstSampleTimeUs;
                        call(codec, "queueInputBuffer",
                                new Class<?>[] { int.class, int.class, int.class, long.class, int.class },
                                new Object[] { Integer.valueOf(inputIndex), Integer.valueOf(0),
                                        Integer.valueOf(sampleSize), Long.valueOf(presentationUs),
                                        Integer.valueOf(((Number) call(extractor, "getSampleFlags",
                                                new Class<?>[0], new Object[0])).intValue()) });
                        inputSamples++;
                        call(extractor, "advance", new Class<?>[0], new Object[0]);
                    }
                }

                int outputIndex = ((Number) call(codec, "dequeueOutputBuffer",
                        new Class<?>[] { infoClass, long.class },
                        new Object[] { info, Long.valueOf(DEQUEUE_TIMEOUT_US) })).intValue();
                if (outputIndex >= 0) {
                    int outputSize = sizeField.getInt(info);
                    long outputPtsUs = ptsField.getLong(info);
                    int outputFlags = flagsField.getInt(info);
                    if (outputSize > 0 && (outputFlags & 2) == 0) {
                        long nowNs = System.nanoTime();
                        long renderTimeNs = probeStartNs
                                + Math.max(0L, outputPtsUs) * 1000L;
                        call(codec, "releaseOutputBuffer",
                                new Class<?>[] { int.class, long.class },
                                new Object[] { Integer.valueOf(outputIndex), Long.valueOf(renderTimeNs) });
                        outputFrames++;
                        if (lastOutputPtsUs >= 0L && outputPtsUs < lastOutputPtsUs) {
                            outputPtsRegressions++;
                        }
                        if (lastOutputRealtimeNs > 0L) {
                            long gap = Math.max(0L, nowNs - lastOutputRealtimeNs);
                            maxOutputGapNs = Math.max(maxOutputGapNs, gap);
                            if (loopBoundaryPending && outputPtsUs >= boundaryPresentationUs) {
                                maxLoopGapNs = Math.max(maxLoopGapNs, gap);
                                loopBoundaryPending = false;
                            }
                        }
                        lastOutputRealtimeNs = nowNs;
                        lastOutputPtsUs = outputPtsUs;
                    } else {
                        call(codec, "releaseOutputBuffer",
                                new Class<?>[] { int.class, boolean.class },
                                new Object[] { Integer.valueOf(outputIndex), Boolean.FALSE });
                    }
                } else if (inputIndex < 0) {
                    Thread.sleep(1L);
                }
            }
        } finally {
            if (pumpStarted) {
                try { renderer.stopVideoFramePump(sourceId); } catch (Throwable ignored) {}
            }
            if (codec != null) {
                try { call(codec, "stop", new Class<?>[0], new Object[0]); } catch (Throwable ignored) {}
                try { call(codec, "release", new Class<?>[0], new Object[0]); } catch (Throwable ignored) {}
            }
            if (extractor != null) {
                try { call(extractor, "release", new Class<?>[0], new Object[0]); } catch (Throwable ignored) {}
            }
            if (callbackThread != null) {
                try { call(callbackThread, "quitSafely", new Class<?>[0], new Object[0]); }
                catch (Throwable ignored) {
                    try { call(callbackThread, "quit", new Class<?>[0], new Object[0]); }
                    catch (Throwable ignoredAgain) {}
                }
                // quitSafely drains callbacks already posted by the frame pump.
                // Join without a timeout: a timed join can return while queued
                // callbacks still touch the SurfaceTexture during EGL teardown.
                boolean interrupted = false;
                for (;;) {
                    try {
                        ((Thread) callbackThread).join();
                        break;
                    } catch (InterruptedException ignored) {
                        interrupted = true;
                    }
                }
                if (interrupted) Thread.currentThread().interrupt();
            }
            if (surface != null) {
                try { call(surface, "release", new Class<?>[0], new Object[0]); } catch (Throwable ignored) {}
            }
            ACTIVE.remove(sessionKey, session);
            session.finished.countDown();
        }

        return new long[] {
            trackDurationUs, loops, inputSamples, outputFrames, outputPtsRegressions,
            maxOutputGapNs, maxLoopGapNs, lastOutputPtsUs, firstSampleTimeUs,
            0L, 0L, callbackStats[0], callbackStats[2], callbackStats[1],
            callbackStats[3], callbackStats[4], previewFrames.get(),
            previewFailures.get(), previewMaxGapNs.get()
        };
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
