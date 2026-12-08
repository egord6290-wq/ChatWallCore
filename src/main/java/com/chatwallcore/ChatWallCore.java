package com.chatwallcore;

import java.nio.ByteBuffer;
import java.util.ArrayList;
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
    public static final String VERSION = "0.19.0";
    private static volatile boolean initialized;
    private static final Map<Integer, VideoEngine> VIDEO_ENGINES = new HashMap<Integer, VideoEngine>();
    private static int nextVideoId = 1;
    private static final Map<Integer, NativeGraphics.Renderer> NATIVE_RENDERERS =
            new HashMap<Integer, NativeGraphics.Renderer>();
    private static int nextNativeRendererId = 1;
    private static final Map<Integer, ArrayList<SceneLayer>> SCENE_LAYERS =
            new HashMap<Integer, ArrayList<SceneLayer>>();
    private static int nextSceneLayerId = 1;

    private static final class SceneLayer {
        final int id;
        final long textureId;
        float x, y, width, height, rotation, opacity;
        int fitMode, order;
        SceneLayer(int id, long textureId, float x, float y, float width, float height,
                float rotation, float opacity, int fitMode, int order) {
            this.id = id; this.textureId = textureId; this.x = x; this.y = y;
            this.width = width; this.height = height; this.rotation = rotation;
            this.opacity = opacity; this.fitMode = fitMode; this.order = order;
        }
    }

    private static boolean validSceneLayer(long textureId, double x, double y,
            double width, double height, double rotation, double opacity, int fitMode) {
        return textureId != 0L && !Double.isNaN(x) && !Double.isInfinite(x)
                && !Double.isNaN(y) && !Double.isInfinite(y)
                && !Double.isNaN(width) && !Double.isInfinite(width)
                && !Double.isNaN(height) && !Double.isInfinite(height)
                && !Double.isNaN(rotation) && !Double.isInfinite(rotation)
                && !Double.isNaN(opacity) && !Double.isInfinite(opacity)
                && x >= 0.0 && y >= 0.0 && width > 0.0 && height > 0.0
                && x + width <= 1.0 && y + height <= 1.0
                && opacity >= 0.0 && opacity <= 1.0
                && fitMode >= 0 && fitMode <= 2;
    }

    private static ArrayList<SceneLayer> sceneFor(int rendererId, boolean create) {
        Integer key = Integer.valueOf(rendererId);
        ArrayList<SceneLayer> layers = SCENE_LAYERS.get(key);
        if (layers == null && create) {
            layers = new ArrayList<SceneLayer>();
            SCENE_LAYERS.put(key, layers);
        }
        return layers;
    }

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

    /** Draws a layer with explicit R/RG sampling and selectable alpha/luminance/red/green mask channel. */
    public static synchronized Future<Boolean> nativeDrawTextureRegionChannels(int id, long textureId,
            long maskTextureId, int channelMode, int maskChannel,
            float x, float y, float width, float height, float rotationRadians, float opacity,
            float u0, float v0, float u1, float v1) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.drawTextureRegionChannels(textureId, maskTextureId,
                channelMode, maskChannel, x, y, width, height, rotationRadians, opacity,
                u0, v0, u1, v1);
    }

    /** Queues one layer through two masks; combineMode: multiply, min, max, or clamped add. */
    public static synchronized Future<Boolean> nativeDrawTextureRegionMultiMask(int id, long textureId,
            long mask1Id, long mask2Id, int mask1Channel, int mask2Channel, int combineMode, int channelMode,
            float x, float y, float width, float height, float rotationRadians, float opacity,
            float u0, float v0, float u1, float v1) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.drawTextureRegionMultiMask(textureId, mask1Id, mask2Id,
                mask1Channel, mask2Channel, combineMode, channelMode, x, y, width, height,
                rotationRadians, opacity, u0, v0, u1, v1);
    }

    /** Queues a layer using blend mode: 0 normal, 1 additive, 2 multiply, 3 screen. */
    public static synchronized Future<Boolean> nativeDrawTextureRegionBlend(int id, long textureId, int blendMode,
            float x, float y, float width, float height, float rotationRadians, float opacity) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.drawTextureRegionBlend(textureId, blendMode,
                x, y, width, height, rotationRadians, opacity);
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
     * Adds a persistent scene layer. Returns a stable positive layer ID, or zero on rejection.
     * Coordinates and dimensions are normalized to [0,1]; fitMode: 0=stretch, 1=contain, 2=cover.
     */
    public static synchronized int nativeSceneLayerAdd(int rendererId, long textureId,
            double x, double y, double width, double height, double rotation,
            double opacity, int fitMode) {
        if (findNativeRenderer(rendererId) == null
                || !validSceneLayer(textureId, x, y, width, height, rotation, opacity, fitMode)) return 0;
        ArrayList<SceneLayer> layers = sceneFor(rendererId, true);
        if (layers.size() >= 16) return 0;
        int id = nextSceneLayerId++;
        if (nextSceneLayerId <= 0) nextSceneLayerId = 1;
        layers.add(new SceneLayer(id, textureId, (float)x, (float)y, (float)width,
                (float)height, (float)rotation, (float)opacity, fitMode, layers.size()));
        return id;
    }

    /** Updates transform, opacity and fit mode without touching the GPU texture. */
    public static synchronized boolean nativeSceneLayerUpdate(int rendererId, int layerId,
            double x, double y, double width, double height, double rotation,
            double opacity, int fitMode) {
        ArrayList<SceneLayer> layers = sceneFor(rendererId, false);
        if (layers == null || !validSceneLayer(1L, x, y, width, height, rotation, opacity, fitMode)) return false;
        for (SceneLayer layer : layers) if (layer.id == layerId) {
            layer.x = (float)x; layer.y = (float)y; layer.width = (float)width;
            layer.height = (float)height; layer.rotation = (float)rotation;
            layer.opacity = (float)opacity; layer.fitMode = fitMode;
            return true;
        }
        return false;
    }

    /** Changes back-to-front order; lower values are drawn first. */
    public static synchronized boolean nativeSceneLayerSetOrder(int rendererId, int layerId, int order) {
        ArrayList<SceneLayer> layers = sceneFor(rendererId, false);
        if (layers == null) return false;
        for (SceneLayer layer : layers) if (layer.id == layerId) {
            layer.order = order;
            return true;
        }
        return false;
    }

    /** Removes only the scene entry; the caller retains ownership of its GPU texture. */
    public static synchronized boolean nativeSceneLayerRemove(int rendererId, int layerId) {
        ArrayList<SceneLayer> layers = sceneFor(rendererId, false);
        if (layers == null) return false;
        for (int i = 0; i < layers.size(); i++) if (layers.get(i).id == layerId) {
            layers.remove(i);
            if (layers.isEmpty()) SCENE_LAYERS.remove(Integer.valueOf(rendererId));
            return true;
        }
        return false;
    }

    public static synchronized int nativeSceneLayerCount(int rendererId) {
        ArrayList<SceneLayer> layers = sceneFor(rendererId, false);
        return layers == null ? 0 : layers.size();
    }

    /** Clears scene entries but deliberately leaves all GPU texture handles alive. */
    public static synchronized int nativeSceneClear(int rendererId) {
        ArrayList<SceneLayer> layers = SCENE_LAYERS.remove(Integer.valueOf(rendererId));
        return layers == null ? 0 : layers.size();
    }

    /** Renders the current scene snapshot; layer edits made afterward affect the next frame. */
    public static synchronized Future<Boolean> nativeSceneRender(int rendererId,
            double clearRed, double clearGreen, double clearBlue, double clearAlpha) {
        NativeGraphics.Renderer renderer = findNativeRenderer(rendererId);
        ArrayList<SceneLayer> layers = sceneFor(rendererId, false);
        if (renderer == null || layers == null || layers.isEmpty()
                || !validUnit(clearRed) || !validUnit(clearGreen)
                || !validUnit(clearBlue) || !validUnit(clearAlpha)) return null;
        ArrayList<SceneLayer> snapshot = new ArrayList<SceneLayer>(layers);
        // Stable insertion sort: explicit order first, then stable layer ID.
        for (int i = 1; i < snapshot.size(); i++) {
            SceneLayer value = snapshot.get(i);
            int j = i - 1;
            while (j >= 0 && (snapshot.get(j).order > value.order
                    || (snapshot.get(j).order == value.order && snapshot.get(j).id > value.id))) {
                snapshot.set(j + 1, snapshot.get(j));
                j--;
            }
            snapshot.set(j + 1, value);
        }
        long[] textures = new long[snapshot.size()];
        float[] data = new float[snapshot.size() * 6];
        int[] fits = new int[snapshot.size()];
        for (int i = 0; i < snapshot.size(); i++) {
            SceneLayer layer = snapshot.get(i);
            textures[i] = layer.textureId;
            int offset = i * 6;
            data[offset] = layer.x; data[offset + 1] = layer.y;
            data[offset + 2] = layer.width; data[offset + 3] = layer.height;
            data[offset + 4] = layer.rotation; data[offset + 5] = layer.opacity;
            fits[i] = layer.fitMode;
        }
        return renderer.renderScene((float)clearRed, (float)clearGreen, (float)clearBlue,
                (float)clearAlpha, textures, data, fits);
    }

    private static boolean validUnit(double value) {
        return !Double.isNaN(value) && !Double.isInfinite(value) && value >= 0.0 && value <= 1.0;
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

    /** Decodes a content URI into a bounded software ARGB_8888 Bitmap. */
    public static Object nativeDecodeImageUri(Object context, Object uri, int maxDimension) {
        return NativeGraphics.Renderer.decodeImageUri(context, uri, maxDimension);
    }

    /** Converts an Android Bitmap to RGBA8 and uploads it to an independent GPU texture. */
    public static synchronized Future<Boolean> nativeUploadBitmapTexture(
            int id, long textureId, Object bitmap) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.uploadBitmapTexture(textureId, bitmap);
    }

    /** Uploads RGBA8 pixels to one independent texture handle. */
    public static synchronized Future<Boolean> nativeUploadTexture(int id, long textureId, ByteBuffer pixels, int width, int height) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.uploadTexture(textureId, pixels, width, height);
    }
    public static synchronized Future<Boolean> nativeUploadTextureFormat(int id, long textureId, ByteBuffer pixels, int width, int height, int format) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.uploadTextureFormat(textureId, pixels, width, height, format);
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
        SCENE_LAYERS.remove(Integer.valueOf(id));
        if (renderer != null) renderer.close();
    }

    public static synchronized void shutdown() {
        for (VideoEngine engine : VIDEO_ENGINES.values()) engine.release();
        VIDEO_ENGINES.clear();
        for (NativeGraphics.Renderer renderer : NATIVE_RENDERERS.values()) {
            renderer.close();
        }
        NATIVE_RENDERERS.clear();
        SCENE_LAYERS.clear();
        initialized = false;
    }
}