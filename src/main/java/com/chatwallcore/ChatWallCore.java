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
    public static final String VERSION = "0.30.14-mediacodec-production-loop-backend-build1";
    private static volatile boolean initialized;
    private static final Map<Integer, VideoEngine> VIDEO_ENGINES = new HashMap<Integer, VideoEngine>();
    private static final Map<Integer, MediaCodecVideoEngine> MEDIA_CODEC_VIDEO_ENGINES =
            new HashMap<Integer, MediaCodecVideoEngine>();
    private static int nextVideoId = 1;
    private static final Map<Integer, NativeGraphics.Renderer> NATIVE_RENDERERS =
            new HashMap<Integer, NativeGraphics.Renderer>();
    private static int nextNativeRendererId = 1;
    private static final Map<Integer, Integer> NATIVE_RENDERER_OWNERS = new HashMap<Integer, Integer>();
    private static final Map<Integer, ArrayList<Integer>> RUNTIME_LEASE_RENDERERS = new HashMap<Integer, ArrayList<Integer>>();
    private static final Map<Integer, String> RUNTIME_LEASE_OWNERS = new HashMap<Integer, String>();
    private static final Map<String, Integer> RUNTIME_LEASES_BY_OWNER = new HashMap<String, Integer>();
    private static int nextRuntimeLeaseId = 1;
    private static final Map<Integer, ArrayList<SceneLayer>> SCENE_LAYERS =
            new HashMap<Integer, ArrayList<SceneLayer>>();
    private static final Map<Integer, ArrayList<SceneGroup>> SCENE_GROUPS =
            new HashMap<Integer, ArrayList<SceneGroup>>();
    private static int nextSceneLayerId = 1;
    private static int nextSceneGroupId = 1;
    private static AssetCacheManager ASSET_CACHE = new AssetCacheManager();

    private static final class SceneLayer {
        final int id;
        final long textureId;
        float x, y, width, height, rotation, opacity;
        int fitMode, order, groupId;
        SceneLayer(int id, long textureId, float x, float y, float width, float height,
                float rotation, float opacity, int fitMode, int order) {
            this.id = id; this.textureId = textureId; this.x = x; this.y = y;
            this.width = width; this.height = height; this.rotation = rotation;
            this.opacity = opacity; this.fitMode = fitMode; this.order = order;
        }
    }

    private static final class SceneGroup {
        final int id;
        int parentId, order;
        float opacity;
        boolean visible;
        SceneGroup(int id, int parentId, int order, float opacity, boolean visible) {
            this.id = id; this.parentId = parentId; this.order = order;
            this.opacity = opacity; this.visible = visible;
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

    private static ArrayList<SceneGroup> groupsFor(int rendererId, boolean create) {
        Integer key = Integer.valueOf(rendererId);
        ArrayList<SceneGroup> groups = SCENE_GROUPS.get(key);
        if (groups == null && create) {
            groups = new ArrayList<SceneGroup>();
            SCENE_GROUPS.put(key, groups);
        }
        return groups;
    }

    private static SceneGroup findSceneGroup(ArrayList<SceneGroup> groups, int id) {
        if (groups == null || id == 0) return null;
        for (SceneGroup group : groups) if (group.id == id) return group;
        return null;
    }

    private static int sceneGroupDepth(ArrayList<SceneGroup> groups, int id) {
        int depth = 0;
        int current = id;
        while (current != 0) {
            SceneGroup group = findSceneGroup(groups, current);
            if (group == null || ++depth > 4) return -1;
            current = group.parentId;
        }
        return depth;
    }

    private static boolean sceneGroupHasChild(ArrayList<SceneGroup> groups, int id) {
        if (groups == null) return false;
        for (SceneGroup group : groups) if (group.parentId == id) return true;
        return false;
    }

    private static boolean sceneGroupSubtreeContains(ArrayList<SceneGroup> groups, int root, int target) {
        if (root == target) return true;
        if (groups == null) return false;
        for (SceneGroup group : groups) {
            if (group.parentId == root && sceneGroupSubtreeContains(groups, group.id, target)) return true;
        }
        return false;
    }

    private static int sceneGroupSubtreeDepth(ArrayList<SceneGroup> groups, int root) {
        int max = 1;
        if (groups != null) for (SceneGroup group : groups) {
            if (group.parentId == root) max = Math.max(max, 1 + sceneGroupSubtreeDepth(groups, group.id));
        }
        return max;
    }

    private static boolean resolveSceneLayerState(SceneLayer layer, ArrayList<SceneGroup> groups,
            float[] opacityOut) {
        float opacity = layer.opacity;
        int current = layer.groupId;
        int depth = 0;
        while (current != 0) {
            SceneGroup group = findSceneGroup(groups, current);
            if (group == null || ++depth > 4 || !group.visible) return false;
            opacity *= group.opacity;
            current = group.parentId;
        }
        opacityOut[0] = opacity;
        return opacity > 0.0f;
    }

    private static int[] sceneLayerOrderPath(SceneLayer layer, ArrayList<SceneGroup> groups) {
        int[] reversed = new int[5];
        int count = 0;
        int current = layer.groupId;
        while (current != 0) {
            SceneGroup group = findSceneGroup(groups, current);
            if (group == null || count >= 4) return null;
            reversed[count++] = group.order;
            current = group.parentId;
        }
        int[] path = new int[count + 1];
        for (int i = 0; i < count; i++) path[i] = reversed[count - i - 1];
        path[count] = layer.order;
        return path;
    }

    private static int compareSceneLayerOrder(SceneLayer a, SceneLayer b, ArrayList<SceneGroup> groups) {
        int[] pa = sceneLayerOrderPath(a, groups);
        int[] pb = sceneLayerOrderPath(b, groups);
        if (pa == null || pb == null) return a.id < b.id ? -1 : (a.id == b.id ? 0 : 1);
        int length = Math.min(pa.length, pb.length);
        for (int i = 0; i < length; i++) if (pa[i] != pb[i]) return pa[i] < pb[i] ? -1 : 1;
        if (pa.length != pb.length) return pa.length < pb.length ? -1 : 1;
        return a.id < b.id ? -1 : (a.id == b.id ? 0 : 1);
    }

    /** Assigns a prepared-asset cache key to a chat and returns its generation token. */
    public static long assetAssign(String chatId, String cacheKey) {
        return ASSET_CACHE.assign(chatId, cacheKey);
    }

    /** Pins a chat's current prepared asset while that chat is actively displayed. */
    public static long assetActivate(String chatId, long generation) {
        return ASSET_CACHE.activate(chatId, generation);
    }

    /** Releases only the exact active display lease. */
    public static boolean assetDeactivate(String chatId, long generation, long leaseToken) {
        return ASSET_CACHE.deactivate(chatId, generation, leaseToken);
    }

    /** Removes one chat assignment without forcibly evicting shared prepared assets. */
    public static void assetRemoveAssignment(String chatId) {
        ASSET_CACHE.removeAssignment(chatId);
    }

    /** Schedules host-provided URI resolution/Bitmap decoding on bounded worker threads. */
    public static boolean assetPreload(String chatId, String cacheKey, long generation,
            int priority, java.util.concurrent.Callable<?> decoder) {
        return ASSET_CACHE.preload(chatId, cacheKey, generation, priority, decoder);
    }

    /** Returns a cached prepared object, or null when it is not ready. */
    public static Object assetGet(String cacheKey) {
        return ASSET_CACHE.get(cacheKey);
    }

    /** 0=missing, 1=queued, 2=decoding, 3=prepared, 4=failed. */
    public static int assetState(String cacheKey) {
        return ASSET_CACHE.state(cacheKey);
    }

    /** Returns bounded diagnostic details for the most recent failed preload, or null. */
    public static String assetFailure(String cacheKey) {
        return ASSET_CACHE.failure(cacheKey);
    }

    public static void assetInvalidate(String cacheKey) {
        ASSET_CACHE.invalidate(cacheKey);
    }

    public static void assetSetCpuBudget(long bytes) {
        ASSET_CACHE.setBudget(bytes);
    }

    /** Applies Android ComponentCallbacks2 memory pressure to inactive CPU assets. */
    public static long assetTrimMemory(int level) {
        return ASSET_CACHE.trimMemory(level);
    }

    /** Begins gradual CPU cache budget recovery when the host returns to foreground. */
    public static void assetOnForeground() {
        ASSET_CACHE.onForeground();
    }

    /** Pauses cache budget recovery while the host is backgrounded. */
    public static void assetOnBackground() {
        ASSET_CACHE.onBackground();
    }

    public static String assetCacheStats() {
        return ASSET_CACHE.stats();
    }

    private ChatWallCore() {}

    public static synchronized boolean initialize() {
        if (ASSET_CACHE == null || ASSET_CACHE.isShutdown()) ASSET_CACHE = new AssetCacheManager();
        initialized = true;
        return true;
    }

    public static boolean isInitialized() { return initialized; }

    private static synchronized VideoEngine findVideoEngine(int id) {
        return VIDEO_ENGINES.get(Integer.valueOf(id));
    }

    private static synchronized MediaCodecVideoEngine findMediaCodecVideoEngine(int id) {
        return MEDIA_CODEC_VIDEO_ENGINES.get(Integer.valueOf(id));
    }

    /** Creates the separate MediaCodec backend without changing the legacy MediaPlayer API. */
    public static synchronized int createMediaCodecVideoEngineForLease(int leaseId, int rendererId) {
        if (!nativeRendererBelongsToLease(leaseId, rendererId)) return 0;
        return createMediaCodecVideoEngineForRenderer(rendererId);
    }

    public static synchronized int createMediaCodecVideoEngineForRenderer(int rendererId) {
        if (!initialized) initialize();
        NativeGraphics.Renderer renderer = findNativeRenderer(rendererId);
        if (renderer == null) return 0;
        int id = nextVideoId++;
        if (nextVideoId <= 0) nextVideoId = 1;
        MEDIA_CODEC_VIDEO_ENGINES.put(Integer.valueOf(id), new MediaCodecVideoEngine(renderer));
        return id;
    }

    public static boolean videoCodecCreateSessionFromSource(int id, String path, long sourceId,
            Runnable preparedListener, Runnable errorListener, Runnable frameListener) {
        MediaCodecVideoEngine engine = findMediaCodecVideoEngine(id);
        return engine != null && engine.createSessionFromSource(
                path, sourceId, preparedListener, errorListener, frameListener);
    }

    public static boolean videoCodecPause(int id) {
        MediaCodecVideoEngine engine = findMediaCodecVideoEngine(id);
        return engine != null && engine.pause();
    }

    public static boolean videoCodecResume(int id) {
        MediaCodecVideoEngine engine = findMediaCodecVideoEngine(id);
        return engine != null && engine.resume();
    }

    public static int[] videoCodecInfo(int id) {
        MediaCodecVideoEngine engine = findMediaCodecVideoEngine(id);
        return engine == null ? new int[] { 0, 0 } : engine.getVideoInfo();
    }

    public static long[] videoCodecStats(int id) {
        MediaCodecVideoEngine engine = findMediaCodecVideoEngine(id);
        return engine == null ? new long[16] : engine.getStats();
    }

    public static String videoCodecError(int id) {
        MediaCodecVideoEngine engine = findMediaCodecVideoEngine(id);
        return engine == null ? "MediaCodec video engine is unavailable" : engine.getLastError();
    }

    public static synchronized void videoCodecDestroy(int id) {
        MediaCodecVideoEngine engine = MEDIA_CODEC_VIDEO_ENGINES.remove(Integer.valueOf(id));
        if (engine != null) engine.release();
    }

    /** Creates a VideoEngine bound to one Engine renderer session. */
    public static synchronized int createVideoEngineForLease(int leaseId, int rendererId) {
        if (!nativeRendererBelongsToLease(leaseId, rendererId)) return 0;
        return createVideoEngineForRenderer(rendererId);
    }

    public static synchronized int createVideoEngineForRenderer(int rendererId) {
        if (!initialized) initialize();
        NativeGraphics.Renderer renderer = findNativeRenderer(rendererId);
        if (renderer == null) return 0;
        int id = nextVideoId++;
        if (nextVideoId <= 0) nextVideoId = 1;
        VIDEO_ENGINES.put(Integer.valueOf(id), new VideoEngine(renderer));
        return id;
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
    /** Creates a MediaPlayer session using an Engine-owned video source. */
    public static boolean videoCreateSessionFromSource(int id, String path, long sourceId,
            Object preparedListener, Object sizeListener, Object errorListener,
            Runnable frameListener, double volume) {
        VideoEngine engine = findVideoEngine(id);
        return engine != null && engine.createSessionFromSource(path, sourceId,
                preparedListener, sizeListener, errorListener, frameListener, (float) volume);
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
    /** Diagnostic snapshot of SurfaceTexture callbacks before NativeGraphics scheduling. */
    public static synchronized long[] videoFrameListenerStats(int id) {
        VideoEngine engine = VIDEO_ENGINES.get(Integer.valueOf(id));
        return engine == null ? new long[26] : engine.getFrameListenerStats();
    }
    /** Diagnostic-only re-registration of the same SurfaceTexture listener and Handler. */
    public static synchronized boolean videoDiagnosticReinstallFrameListener(int id) {
        VideoEngine engine = VIDEO_ENGINES.get(Integer.valueOf(id));
        return engine != null && engine.diagnosticReinstallFrameListener();
    }
    /** Diagnostic-only: rebinds the existing listener to an isolated HandlerThread. */
    public static synchronized boolean videoDiagnosticReinstallFrameListenerOnDedicatedThread(int id) {
        VideoEngine engine = VIDEO_ENGINES.get(Integer.valueOf(id));
        return engine != null && engine.diagnosticReinstallFrameListenerOnDedicatedThread();
    }
    /** Returns the thread name that most recently received a SurfaceTexture callback. */
    public static synchronized String videoFrameCallbackThreadName(int id) {
        VideoEngine engine = VIDEO_ENGINES.get(Integer.valueOf(id));
        return engine == null ? "unavailable" : engine.getFrameCallbackThreadName();
    }
    public static synchronized void videoDestroy(int id) {
        VideoEngine engine = VIDEO_ENGINES.remove(Integer.valueOf(id));
        if (engine != null) engine.release();
    }
    private static synchronized NativeGraphics.Renderer findNativeRenderer(int id) {
        return NATIVE_RENDERERS.get(Integer.valueOf(id));
    }

    /** Acquires an idempotent resource lease for one stable Consumer plugin ID. */
    public static synchronized int acquireRuntimeLease(String ownerId) {
        if (ownerId == null) return 0;
        String owner = ownerId.trim();
        if (owner.length() == 0 || owner.length() > 128) return 0;
        Integer existing = RUNTIME_LEASES_BY_OWNER.get(owner);
        if (existing != null && RUNTIME_LEASE_RENDERERS.containsKey(existing)) return existing.intValue();
        int id = nextRuntimeLeaseId++;
        if (nextRuntimeLeaseId <= 0) nextRuntimeLeaseId = 1;
        while (id <= 0 || RUNTIME_LEASE_RENDERERS.containsKey(Integer.valueOf(id))) {
            id = nextRuntimeLeaseId++;
            if (nextRuntimeLeaseId <= 0) nextRuntimeLeaseId = 1;
        }
        RUNTIME_LEASE_RENDERERS.put(Integer.valueOf(id), new ArrayList<Integer>());
        RUNTIME_LEASE_OWNERS.put(Integer.valueOf(id), owner);
        RUNTIME_LEASES_BY_OWNER.put(owner, Integer.valueOf(id));
        return id;
    }

    /** Creates a renderer whose complete GPU/session resource tree belongs to this lease. */
    public static synchronized int createNativeRendererForLease(int leaseId) {
        ArrayList<Integer> renderers = RUNTIME_LEASE_RENDERERS.get(Integer.valueOf(leaseId));
        if (renderers == null) return 0;
        int rendererId = createNativeRenderer();
        if (rendererId <= 0) return 0;
        NATIVE_RENDERER_OWNERS.put(Integer.valueOf(rendererId), Integer.valueOf(leaseId));
        renderers.add(Integer.valueOf(rendererId));
        return rendererId;
    }

    public static synchronized boolean nativeRendererBelongsToLease(int leaseId, int rendererId) {
        Integer owner = NATIVE_RENDERER_OWNERS.get(Integer.valueOf(rendererId));
        return owner != null && owner.intValue() == leaseId
                && RUNTIME_LEASE_RENDERERS.containsKey(Integer.valueOf(leaseId));
    }

    public static synchronized boolean destroyNativeRendererForLease(int leaseId, int rendererId) {
        if (!nativeRendererBelongsToLease(leaseId, rendererId)) return false;
        nativeDestroyRenderer(rendererId);
        return true;
    }

    /** Releases all renderers and their video/scene/GPU resources owned by a Consumer lease. */
    public static synchronized boolean releaseRuntimeLease(int leaseId) {
        Integer key = Integer.valueOf(leaseId);
        ArrayList<Integer> owned = RUNTIME_LEASE_RENDERERS.remove(key);
        if (owned == null) return false;
        String owner = RUNTIME_LEASE_OWNERS.remove(key);
        if (owner != null) RUNTIME_LEASES_BY_OWNER.remove(owner);
        ArrayList<Integer> snapshot = new ArrayList<Integer>(owned);
        for (Integer rendererId : snapshot) nativeDestroyRenderer(rendererId.intValue());
        return true;
    }

    public static synchronized int runtimeLeaseRendererCount(int leaseId) {
        ArrayList<Integer> owned = RUNTIME_LEASE_RENDERERS.get(Integer.valueOf(leaseId));
        return owned == null ? 0 : owned.size();
    }

    /** Bounded diagnostic snapshot of Consumer lease ownership. */
    public static synchronized String runtimeLeaseStats() {
        StringBuilder result = new StringBuilder();
        result.append("leases=").append(RUNTIME_LEASE_RENDERERS.size());
        int rendererCount = 0;
        for (Map.Entry<Integer, ArrayList<Integer>> entry : RUNTIME_LEASE_RENDERERS.entrySet()) {
            String owner = RUNTIME_LEASE_OWNERS.get(entry.getKey());
            int count = entry.getValue().size();
            rendererCount += count;
            result.append(" [owner=").append(owner == null ? "unknown" : owner)
                    .append(",lease=").append(entry.getKey())
                    .append(",renderers=").append(count).append(']');
        }
        result.append(" owned_renderers=").append(rendererCount);
        return result.toString();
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
    /** Creates an Engine-owned external video source and RGBA output texture. */
    public static synchronized Future<long[]> nativeVideoSourceCreate(
            int id, int width, int height) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.createVideoSource(width, height);
    }

    /**
     * Runs the isolated, video-only MediaExtractor/MediaCodec loop experiment.
     * This diagnostic does not alter the production VideoEngine/MediaPlayer path.
     */
    public static long[] nativeMediaCodecLoopProbe(int rendererId, long sourceId,
            String path, int durationSeconds) throws Exception {
        MediaCodecLoopProbe.prepare(rendererId);
        try {
            NativeGraphics.Renderer renderer = findNativeRenderer(rendererId);
            if (renderer == null) throw new IllegalStateException("Renderer is unavailable");
            return MediaCodecLoopProbe.run(rendererId, renderer, sourceId, path, durationSeconds);
        } finally {
            MediaCodecLoopProbe.finishBeforeStart(rendererId);
        }
    }

    /** Updates the SurfaceTexture and converts the newest frame on the owning render thread. */
    public static synchronized Future<Boolean> nativeVideoSourceUpdate(
            int id, long sourceId) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.updateVideoSource(sourceId);
    }

    /** Releases the OES source and its ordinary RGBA output texture. */
    public static synchronized Future<Boolean> nativeVideoSourceDelete(int id, long sourceId) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.deleteVideoSource(sourceId);
    }
    /** Atomic diagnostic presentation and renderer-thread video-source counters. */
    public static synchronized Future<Boolean> nativeVideoSourcePresent(int id, long sourceId) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.presentVideoSource(sourceId);
    }
    public static synchronized Future<long[]> nativeVideoSourceStats(int id, long sourceId) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.getVideoSourceStats(sourceId);
    }

    public static synchronized Future<Long> nativeAttachSurface(int id, Object surface) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.attachSurface(surface);
    }

    /** Diagnostic-only GLES2 attach. Does not change the default renderer path. */
    public static synchronized Future<Long> nativeAttachSurfaceGles2Diagnostic(int id, Object surface) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.attachSurfaceGles2Diagnostic(surface);
    }

    public static synchronized Future<Integer> nativeGetSessionState(int id) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.getSessionState();
    }

    /** Returns the captured GL/GLSL strings and the Shader Manager's selected profile. */
    public static synchronized Future<String> nativeGetGlesContextInfo(int id) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.getGlesContextInfo();
    }

    public static synchronized Future<Long> nativeRecoverSurface(int id, Object surface) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.recoverSurface(surface);
    }

    public static synchronized Future<Long> nativeRenderTargetCreate(int id, int width, int height) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.createRenderTarget(width, height);
    }

    public static synchronized Future<Boolean> nativeRenderTargetBegin(int id, long targetId,
            float red, float green, float blue, float alpha) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.beginRenderTarget(targetId, red, green, blue, alpha);
    }

    public static synchronized Future<Boolean> nativeRenderTargetEnd(int id) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.endRenderTarget();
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

    /** Creates a scene group. Parent 0 means the scene root; nesting is limited to four levels. */
    public static synchronized int nativeSceneGroupAdd(int rendererId, int parentGroupId,
            int order, double opacity, int visible) {
        if (findNativeRenderer(rendererId) == null || !validUnit(opacity)
                || (visible != 0 && visible != 1)) return 0;
        ArrayList<SceneGroup> groups = groupsFor(rendererId, true);
        if (groups.size() >= 16) return 0;
        if (parentGroupId != 0 && findSceneGroup(groups, parentGroupId) == null) return 0;
        int parentDepth = parentGroupId == 0 ? 0 : sceneGroupDepth(groups, parentGroupId);
        if (parentDepth < 0 || parentDepth >= 4) return 0;
        int id = nextSceneGroupId++;
        if (nextSceneGroupId <= 0) nextSceneGroupId = 1;
        groups.add(new SceneGroup(id, parentGroupId, order, (float)opacity, visible != 0));
        return id;
    }

    /** Updates group order, inherited opacity and visibility without changing its children. */
    public static synchronized boolean nativeSceneGroupUpdate(int rendererId, int groupId,
            int order, double opacity, int visible) {
        ArrayList<SceneGroup> groups = groupsFor(rendererId, false);
        if (!validUnit(opacity) || (visible != 0 && visible != 1)) return false;
        SceneGroup group = findSceneGroup(groups, groupId);
        if (group == null) return false;
        group.order = order; group.opacity = (float)opacity; group.visible = visible != 0;
        return true;
    }

    /** Reparents a group while rejecting cycles and hierarchies deeper than four levels. */
    public static synchronized boolean nativeSceneGroupSetParent(int rendererId, int groupId, int parentGroupId) {
        ArrayList<SceneGroup> groups = groupsFor(rendererId, false);
        SceneGroup group = findSceneGroup(groups, groupId);
        if (group == null || groupId == parentGroupId) return false;
        if (parentGroupId != 0 && findSceneGroup(groups, parentGroupId) == null) return false;
        if (parentGroupId != 0 && sceneGroupSubtreeContains(groups, groupId, parentGroupId)) return false;
        int parentDepth = parentGroupId == 0 ? 0 : sceneGroupDepth(groups, parentGroupId);
        int subtreeDepth = sceneGroupSubtreeDepth(groups, groupId);
        if (parentDepth < 0 || parentDepth + subtreeDepth > 4) return false;
        group.parentId = parentGroupId;
        return true;
    }

    /** Assigns a layer to a group; group 0 means the scene root. */
    public static synchronized boolean nativeSceneLayerSetGroup(int rendererId, int layerId, int groupId) {
        ArrayList<SceneLayer> layers = sceneFor(rendererId, false);
        ArrayList<SceneGroup> groups = groupsFor(rendererId, false);
        if (layers == null || (groupId != 0 && findSceneGroup(groups, groupId) == null)) return false;
        for (SceneLayer layer : layers) if (layer.id == layerId) {
            layer.groupId = groupId;
            return true;
        }
        return false;
    }

    /** Removes an empty leaf group; groups containing layers or child groups are retained. */
    public static synchronized boolean nativeSceneGroupRemove(int rendererId, int groupId) {
        ArrayList<SceneGroup> groups = groupsFor(rendererId, false);
        ArrayList<SceneLayer> layers = sceneFor(rendererId, false);
        if (groups == null || sceneGroupHasChild(groups, groupId)) return false;
        if (layers != null) for (SceneLayer layer : layers) if (layer.groupId == groupId) return false;
        for (int i = 0; i < groups.size(); i++) if (groups.get(i).id == groupId) {
            groups.remove(i);
            if (groups.isEmpty()) SCENE_GROUPS.remove(Integer.valueOf(rendererId));
            return true;
        }
        return false;
    }

    public static synchronized int nativeSceneGroupCount(int rendererId) {
        ArrayList<SceneGroup> groups = groupsFor(rendererId, false);
        return groups == null ? 0 : groups.size();
    }

    public static synchronized int nativeSceneLayerCount(int rendererId) {
        ArrayList<SceneLayer> layers = sceneFor(rendererId, false);
        return layers == null ? 0 : layers.size();
    }

    /** Clears scene entries but deliberately leaves all GPU texture handles alive. */
    public static synchronized int nativeSceneClear(int rendererId) {
        ArrayList<SceneLayer> layers = SCENE_LAYERS.remove(Integer.valueOf(rendererId));
        SCENE_GROUPS.remove(Integer.valueOf(rendererId));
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
        ArrayList<SceneGroup> groups = groupsFor(rendererId, false);
        ArrayList<SceneLayer> snapshot = new ArrayList<SceneLayer>();
        final Map<Integer, Float> effectiveOpacity = new HashMap<Integer, Float>();
        for (SceneLayer layer : layers) {
            float[] opacity = new float[] { layer.opacity };
            if (resolveSceneLayerState(layer, groups, opacity)) {
                snapshot.add(layer);
                effectiveOpacity.put(Integer.valueOf(layer.id), Float.valueOf(opacity[0]));
            }
        }
        if (snapshot.isEmpty()) return null;
        // Hierarchical order path: ancestor group orders followed by the layer order.
        for (int i = 1; i < snapshot.size(); i++) {
            SceneLayer value = snapshot.get(i);
            int j = i - 1;
            while (j >= 0 && compareSceneLayerOrder(snapshot.get(j), value, groups) > 0) {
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
            data[offset + 4] = layer.rotation;
            data[offset + 5] = effectiveOpacity.get(Integer.valueOf(layer.id)).floatValue();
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

    /** Creates independent GPU texture handles in one render-thread batch. */
    public static synchronized Future<long[]> nativeCreateTextures(int id, int count) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.createTextures(count);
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

    /** Returns the most recent CPU Bitmap-to-RGBA preparation stage timings. */
    public static String nativeGetBitmapUploadStats() {
        return NativeGraphics.getLastBitmapUploadStats();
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

    /** Applies a GPU Gaussian blur to an uploaded texture before presentation. */
    public static synchronized Future<Boolean> nativeBlurTexture(int id, long textureId, int radius) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.blurTexture(textureId, radius);
    }

    /** Executes a validated built-in Effects chain into a caller-owned render target. */
    public static synchronized Future<Boolean> nativeExecuteEffects(int id,
            long sourceTexture, long outputTarget, int[] passTypes, float[] parameters) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.executeEffects(
                sourceTexture, outputTarget, passTypes, parameters);
    }

    /** Registers a trusted custom GLSL descriptor in this renderer session. */
    public static synchronized Future<Long> nativeRegisterCustomShader(int id,
            String shaderId, int revision, String gles2Source, String gles3Source,
            String[] parameterNames, int[] parameterTypes, float[] defaults,
            float[] minimums, float[] maximums, int[] integerDefaults,
            int[] integerMinimums, int[] integerMaximums, int[] parameterFlags) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.registerCustomShader(
                shaderId, revision, gles2Source, gles3Source, parameterNames,
                parameterTypes, defaults, minimums, maximums, integerDefaults,
                integerMinimums, integerMaximums, parameterFlags);
    }

    /** Looks up a session-scoped custom shader ID and exact descriptor revision. */
    public static synchronized Future<Boolean> nativeHasCustomShader(
            int id, long shaderId, int revision) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.hasCustomShader(shaderId, revision);
    }

    /** Unregisters a custom shader and releases cached GLES programs. */
    public static synchronized Future<Boolean> nativeUnregisterCustomShader(
            int id, long shaderId) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.unregisterCustomShader(shaderId);
    }

    /** Executes one custom fragment pass into a caller-owned Render Target. */
    public static synchronized Future<Boolean> nativeExecuteCustomShader(int id,
            long sourceTexture, long outputTarget, long shaderId, int revision,
            int[] parameterTypes, float[] floatValues, int[] integerValues) {
        NativeGraphics.Renderer renderer = findNativeRenderer(id);
        return renderer == null ? null : renderer.executeCustomShader(
                sourceTexture, outputTarget, shaderId, revision,
                parameterTypes, floatValues, integerValues);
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
    public static Future<Boolean> nativeDetachSurface(int id) {
        // Do not hold ChatWallCore.class while waiting: probe startup resolves the renderer under that monitor.
        MediaCodecLoopProbe.beginTeardown(id);
        synchronized (ChatWallCore.class) {
            NativeGraphics.Renderer renderer = findNativeRenderer(id);
            return renderer == null ? null : renderer.detachSurface();
        }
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
        NATIVE_RENDERER_OWNERS.remove(Integer.valueOf(id));
        for (ArrayList<Integer> owned : RUNTIME_LEASE_RENDERERS.values()) owned.remove(Integer.valueOf(id));
        NativeGraphics.Renderer renderer =
                NATIVE_RENDERERS.remove(Integer.valueOf(id));
        SCENE_LAYERS.remove(Integer.valueOf(id));
        SCENE_GROUPS.remove(Integer.valueOf(id));
        if (renderer != null) {
            ArrayList<Integer> boundVideoEngines = new ArrayList<Integer>();
            for (Map.Entry<Integer, VideoEngine> entry : VIDEO_ENGINES.entrySet()) {
                if (entry.getValue().isBoundToRenderer(renderer)) {
                    entry.getValue().release();
                    boundVideoEngines.add(entry.getKey());
                }
            }
            for (Integer videoId : boundVideoEngines) VIDEO_ENGINES.remove(videoId);
            ArrayList<Integer> boundCodecVideoEngines = new ArrayList<Integer>();
            for (Map.Entry<Integer, MediaCodecVideoEngine> entry : MEDIA_CODEC_VIDEO_ENGINES.entrySet()) {
                if (entry.getValue().isBoundToRenderer(renderer)) {
                    entry.getValue().release();
                    boundCodecVideoEngines.add(entry.getKey());
                }
            }
            for (Integer videoId : boundCodecVideoEngines) MEDIA_CODEC_VIDEO_ENGINES.remove(videoId);
            renderer.close();
        }
    }

    public static synchronized void shutdown() {
        for (VideoEngine engine : VIDEO_ENGINES.values()) engine.release();
        VIDEO_ENGINES.clear();
        for (MediaCodecVideoEngine engine : MEDIA_CODEC_VIDEO_ENGINES.values()) engine.release();
        MEDIA_CODEC_VIDEO_ENGINES.clear();
        for (NativeGraphics.Renderer renderer : NATIVE_RENDERERS.values()) {
            renderer.close();
        }
        NATIVE_RENDERERS.clear();
        NATIVE_RENDERER_OWNERS.clear();
        RUNTIME_LEASE_RENDERERS.clear();
        RUNTIME_LEASE_OWNERS.clear();
        RUNTIME_LEASES_BY_OWNER.clear();
        SCENE_LAYERS.clear();
        SCENE_GROUPS.clear();
        ASSET_CACHE.shutdown();
        initialized = false;
    }
}