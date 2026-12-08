package com.chatwallcore;

import java.nio.ByteBuffer;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.Future;
import java.util.concurrent.ExecutionException;

/**
 * Static integer-handle bridge for embedded Python runtimes.
 * No object whose class was loaded by the secondary DexClassLoader crosses
 * the Python/Java boundary.
 */
public final class ChatWallCore {
    public static final String VERSION = "0.14.0";
    private static volatile boolean initialized;
    private static final Map<Integer, VideoEngine> VIDEO_ENGINES = new HashMap<Integer, VideoEngine>();
    private static int nextVideoId = 1;
    private static final Map<Integer, NativeGraphics.Renderer> NATIVE_RENDERERS =
            new HashMap<Integer, NativeGraphics.Renderer>();
    private static int nextNativeRendererId = 1;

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
    private static synchronized NativeGraphics.Renderer findNativeRenderer(int id) {
        return NATIVE_RENDERERS.get(Integer.valueOf(id));
    }

    /** Returns zero when the optional native library is unavailable. */
    public static synchronized int createNativeRenderer() {
        if (!initialized) initialize();
        NativeGraphics.Renderer renderer = NativeGraphics.createRenderer();
        if (renderer == null) return 0;
        int id = nextNativeRendererId++;
        if (nextNativeRendererId <= 0) nextNativeRendererId = 1;
        NATIVE_RENDERERS.put(Integer.valueOf(id), renderer);
        return id;
    }

    public static boolean nativeGraphicsAvailable() {
        return NativeGraphics.isAvailable();
    }

    public static String nativeGraphicsVersion() {
        return NativeGraphics.getVersion();
    }

    public static String nativeGraphicsLastError() {
        return NativeGraphics.getLastError();
    }

    public static int nativeGraphicsActiveSessionCount() {
        return NativeGraphics.getActiveSessionCount();
    }

    public static String nativeGraphicsLoadError() {
        return NativeGraphics.getLoadError();
    }

    public static boolean nativeGraphicsLoadFromPath(String absolutePath) {
        return NativeGraphics.loadFromPath(absolutePath);
    }

    // Future is a platform class, so no object loaded by this secondary DEX
    // crosses the embedded-Python bridge.
    public static synchronized Future<Long> nativeAttachSurface(int id, Object surface) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.attachSurface(surface);
    }

    public static synchronized Future<Boolean> nativeRenderTestFrame(
            int id, float red, float green, float blue, float alpha) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null
                : renderer.renderTestFrame(red, green, blue, alpha);
    }

    public static synchronized Future<Boolean> nativeRenderTestTexture(int id) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.renderTestTexture();
    }

    /** Exercises Java direct ByteBuffer -> JNI -> C ABI -> GLES texture upload. */
    public static synchronized Future<Boolean> nativeRenderTestBuffer(int id) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.renderTestBuffer();
    }

    /** Populates a diagnostic Bitmap using an exact Java reflection signature. */
    public static void nativePrepareTestBitmap(Object bitmap) {
        NativeGraphics.prepareTestBitmap(bitmap);
    }

    /** Creates a visibly different pixel pattern for same-size texture update tests. */
    public static void nativePrepareTestBitmap(Object bitmap, int variant) {
        NativeGraphics.prepareTestBitmap(bitmap, variant);
    }

    /** Converts an Android Bitmap to RGBA8 and uploads it through JNI to GLES. */
    public static synchronized Future<Boolean> nativeRenderBitmap(int id, Object bitmap) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.renderBitmap(bitmap);
    }

    /** Returns GPU texture allocation/update counters on the renderer thread. */
    public static synchronized Future<String> nativeTextureStats(int id) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.getTextureStats();
    }

    /** Creates direct RGBA8 diagnostic pixels without exposing native pointers. */
    public static ByteBuffer nativeCreateTestRgbaBuffer(int width, int height, int variant) {
        return NativeGraphics.createTestRgbaBuffer(width, height, variant);
    }

    public static synchronized Future<Boolean> nativeFrameBegin(int id, float red, float green, float blue, float alpha) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.frameBegin(red, green, blue, alpha);
    }

    public static synchronized Future<Boolean> nativeDrawTextureRegion(int id, long textureId,
            float x, float y, float width, float height, float rotationRadians, float opacity) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.drawTextureRegion(textureId, x, y, width, height, rotationRadians, opacity);
    }

    /** Draws a selected normalized UV cell from a shared texture atlas. */
    public static synchronized Future<Boolean> nativeDrawTextureRegionUv(int id, long textureId,
            float x, float y, float width, float height, float rotationRadians, float opacity,
            float u0, float v0, float u1, float v1) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.drawTextureRegionUv(textureId, x, y, width, height,
                rotationRadians, opacity, u0, v0, u1, v1);
    }

    /** Queues per-layer RGBA modulation in the native GPU shader. */
    public static synchronized Future<Boolean> nativeDrawTextureRegionTint(int id, long textureId,
            float x, float y, float width, float height, float rotationRadians, float opacity,
            float red, float green, float blue, float tintAlpha) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.drawTextureRegionTint(textureId, x, y, width, height,
                rotationRadians, opacity, red, green, blue, tintAlpha);
    }

    /** Queues GPU alpha (0) or luminance (1) masking for one compositor layer. */
    public static synchronized Future<Boolean> nativeDrawTextureRegionMask(int id, long textureId, long maskTextureId,
            float x, float y, float width, float height, float rotationRadians, float opacity,
            float u0, float v0, float u1, float v1, int maskMode) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.drawTextureRegionMask(textureId, maskTextureId,
                x, y, width, height, rotationRadians, opacity, u0, v0, u1, v1, maskMode);
    }

    public static synchronized Future<Boolean> nativeDrawTextureRegionPivot(int id, long textureId,
            float x, float y, float width, float height, float rotationRadians, float opacity,
            float pivotX, float pivotY) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.drawTextureRegionPivot(textureId,
                x, y, width, height, rotationRadians, opacity, pivotX, pivotY);
    }

    public static synchronized Future<Boolean> nativeDrawTextureRegionFit(int id, long textureId,
            float x, float y, float width, float height, float rotationRadians, float opacity, int fitMode) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.drawTextureRegionFit(textureId, x, y, width, height, rotationRadians, opacity, fitMode);
    }

    /**
     * Renders an ordered scene in one render-executor task.
     * Each layer has six floats: x, y, width, height, rotationRadians, opacity.
     * fitModes: 0=stretch, 1=contain, 2=cover. Layers are drawn back-to-front.
     */
    public static synchronized Future<Boolean> nativeRenderScene(int id,
            float clearRed, float clearGreen, float clearBlue, float clearAlpha,
            long[] textureIds, float[] layerData, int[] fitModes) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.renderScene(clearRed, clearGreen, clearBlue,
                clearAlpha, textureIds, layerData, fitModes);
    }

    /** Device diagnostic: three overlapping image layers with distinct fit policies. */
    public static synchronized Future<Boolean> nativeRenderSceneDiagnostic(
            int id, long textureA, long textureB, long textureC) {
        long[] textures = new long[] { textureA, textureB, textureC };
        float[] layers = new float[] {
                0.04f, 0.12f, 0.52f, 0.52f, 0.0f, 0.96f,
                0.24f, 0.25f, 0.52f, 0.52f, 0.0f, 0.88f,
                0.48f, 0.38f, 0.46f, 0.46f, 0.0f, 0.94f
        };
        int[] fitModes = new int[] { 0, 1, 2 };
        return nativeRenderScene(id, 0.025f, 0.035f, 0.055f, 1.0f,
                textures, layers, fitModes);
    }

    public static synchronized Future<Boolean> nativeFrameEnd(int id) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.frameEnd();
    }

    /** Creates an independently owned GPU texture and returns its opaque handle. */
    public static synchronized Future<Long> nativeCreateTexture(int id) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.createTexture();
    }

    /** Configures filtering and wrapping for an independent GPU texture. */
    public static synchronized Future<Boolean> nativeSetTextureSampling(int id, long textureId,
            int minFilter, int magFilter, int wrapS, int wrapT) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.setTextureSampling(textureId, minFilter, magFilter, wrapS, wrapT);
    }

    /** Uploads RGBA8 pixels to one independent texture handle. */
    public static synchronized Future<Boolean> nativeUploadTexture(int id, long textureId, ByteBuffer pixels, int width, int height) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.uploadTexture(textureId, pixels, width, height);
    }

    public static synchronized Future<Boolean> nativeDrawTexture(int id, long textureId) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.drawTexture(textureId);
    }

    public static synchronized Future<Boolean> nativeDeleteTexture(int id, long textureId) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.deleteTexture(textureId);
    }

    public static synchronized Future<Integer> nativeTextureCount(int id) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.getTextureCount();
    }

    /** Global native texture count, including after EGL detach, for leak diagnostics. */
    public static synchronized Future<Long> nativeLiveTextureCount(int id) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.getLiveTextureCount();
    }

    public static synchronized Future<String> nativeTextureResourceStats(int id, long textureId) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.getTextureResourceStats(textureId);
    }
    public static synchronized Future<Boolean> nativeDetachSurface(int id) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.detachSurface();
    }

    public static boolean nativeFutureIsDone(Future<?> future) {
        return future != null && future.isDone();
    }

    /**
     * Returns the completed Future value, or null while pending/on failure.
     * This never blocks the calling thread.
     */
    public static Object nativeFutureGet(Future<?> future) {
        if (future == null || !future.isDone()) return null;
        try {
            return future.get();
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            return null;
        } catch (ExecutionException | RuntimeException failure) {
            return null;
        }
    }

    public static synchronized void nativeDestroyRenderer(int id) {
        NativeGraphics.Renderer renderer =
                NATIVE_RENDERERS.remove(Integer.valueOf(id));
        if (renderer != null) renderer.close();
    }

    public static synchronized void shutdown() {
        for (VideoEngine engine : VIDEO_ENGINES.values()) engine.release();
        VIDEO_ENGINES.clear();
        for (NativeGraphics.Renderer renderer : NATIVE_RENDERERS.values()) {
            renderer.close();
        }
        NATIVE_RENDERERS.clear();
        initialized = false;
    }
}