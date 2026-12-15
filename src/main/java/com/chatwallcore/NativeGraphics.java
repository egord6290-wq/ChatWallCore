package com.chatwallcore;

import java.nio.ByteBuffer;
import java.lang.reflect.Method;
import java.lang.reflect.Constructor;
import java.io.InputStream;
import java.util.concurrent.Callable;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.ThreadFactory;
import java.util.Locale;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Optional JNI entry point for the standalone ChatWall native graphics engine.
 *
 * Surface attach/render/detach calls must all be made on the same caller
 * thread. The caller is responsible for using a dedicated render thread.
 * The Surface argument is Object so this core keeps compiling
 * without an Android SDK dependency; Android's native bridge validates it.
 */
public final class NativeGraphics {
    public static final int PIXEL_FORMAT_RGBA8 = 0;
    public static final int PIXEL_FORMAT_RGB8 = 1;
    public static final int PIXEL_FORMAT_R8 = 2;
    public static final int PIXEL_FORMAT_RG8 = 3;
    public static final int EFFECT_PASS_NORMAL = 0;
    public static final int EFFECT_PASS_TINT = 1;
    public static final int EFFECT_PASS_GAUSSIAN_BLUR = 2;
    public static final int EFFECT_PASS_COLOR_ADJUST = 3;
    public static final int CUSTOM_PARAMETER_FLOAT = 0;
    public static final int CUSTOM_PARAMETER_INT = 1;
    public static final int CUSTOM_PARAMETER_VEC2 = 2;
    public static final int CUSTOM_PARAMETER_VEC4 = 3;
    public static final int CUSTOM_PARAMETER_HAS_MINIMUM = 1;
    public static final int CUSTOM_PARAMETER_HAS_MAXIMUM = 2;
    public static final int CUSTOM_PARAMETER_HAS_INT_MINIMUM = 4;
    public static final int CUSTOM_PARAMETER_HAS_INT_MAXIMUM = 8;
    private static volatile boolean AVAILABLE;
    private static volatile String VERSION = "unavailable";
    private static volatile String LOAD_ERROR = "Native library has not been loaded";
    private static volatile String LAST_BITMAP_UPLOAD_STATS = "bitmap_stages=unavailable";
    public static final int SESSION_READY = 0;
    public static final int SESSION_SURFACE_LOST = 1;
    public static final int SESSION_CONTEXT_LOST = 2;
    public static final int SESSION_UNKNOWN = 3;

    public static String getLastBitmapUploadStats() { return LAST_BITMAP_UPLOAD_STATS; }

    static {
        try {
            System.loadLibrary("wlc_graphics");
            VERSION = nativeGetVersion();
            AVAILABLE = true;
        } catch (UnsatisfiedLinkError | SecurityException failure) {
            LOAD_ERROR = failure.toString();
            // The plugin may load an extracted .so later through loadFromPath.
        }
    }

    private NativeGraphics() {
    }

    // Source channel interpretation modes 0..4; mask-channel selectors remain 0..3.
    static boolean isValidTextureChannelMode(int channelMode) {
        return channelMode >= 0 && channelMode <= 4;
    }

    public static boolean isAvailable() {
        return AVAILABLE;
    }

    public static String getVersion() {
        return VERSION;
    }

    public static String getLastError() {
        return AVAILABLE ? nativeGetLastError() : LOAD_ERROR;
    }

    /** Returns the number of EGL sessions currently registered in native code. */
    public static int getActiveSessionCount() {
        return AVAILABLE ? nativeGetActiveSessionCount() : -1;
    }

    /** Returns the exact Android linker failure from the most recent load attempt. */
    public static String getLoadError() {
        return LOAD_ERROR;
    }

    /**
     * Loads a native library extracted to an absolute filesystem path.
     * This supports plugin bundles that cannot use Android's library search path.
     */
    public static synchronized boolean loadFromPath(String absolutePath) {
        if (AVAILABLE) return true;
        if (absolutePath == null || absolutePath.length() == 0) return false;
        try {
            System.load(absolutePath);
            VERSION = nativeGetVersion();
            AVAILABLE = true;
            return true;
        } catch (UnsatisfiedLinkError | SecurityException failure) {
            LOAD_ERROR = failure.toString();
            return false;
        }
    }

    /**
     * Creates an EGL context and window surface for an Android Surface.
     * Returns zero on failure. Must be called on the dedicated caller thread.
     */
    public static long attachSurface(Object surface) {
        if (!AVAILABLE || surface == null) return 0L;
        return nativeAttachSurface(surface);
    }

    /** Diagnostic-only: creates a GLES2 context without ES3 fallback. */
    public static long attachSurfaceGles2Diagnostic(Object surface) {
        if (!AVAILABLE || surface == null) return 0L;
        return nativeAttachSurfaceGles2Diagnostic(surface);
    }

    /**
     * Clears and presents one diagnostic frame.
     * All color channels must be in the inclusive range [0, 1].
     */
    public static boolean renderTestFrame(
            long sessionId, float red, float green, float blue, float alpha) {
        if (!AVAILABLE || sessionId == 0L
                || !isUnit(red) || !isUnit(green)
                || !isUnit(blue) || !isUnit(alpha)) {
            return false;
        }
        return nativeRenderTestFrame(sessionId, red, green, blue, alpha);
    }

    /** Draws a generated RGBA checkerboard through the GLES texture pipeline. */
    public static boolean renderTestTexture(long sessionId) {
        return AVAILABLE && sessionId != 0L && nativeRenderTestTexture(sessionId);
    }

    /**
     * Uploads caller-provided RGBA8 pixels from a direct ByteBuffer and draws them.
     * Must be called on the thread that attached the EGL Surface. The buffer is
     * copied before the synchronous JNI upload begins.
     */
    public static boolean renderRgba(long sessionId, ByteBuffer pixels,
            int width, int height) {
        if (!AVAILABLE || sessionId == 0L || pixels == null || !pixels.isDirect()
                || width <= 0 || height <= 0 || width > 8192 || height > 8192) {
            return false;
        }
        long required = (long) width * (long) height * 4L;
        if (required > 64L * 1024L * 1024L || pixels.remaining() < required) return false;
        ByteBuffer source = pixels.slice();
        source.limit((int) required);
        ByteBuffer stableCopy = ByteBuffer.allocateDirect((int) required);
        stableCopy.put(source);
        stableCopy.flip();
        return nativeRenderRgba(sessionId, stableCopy, width, height);
    }


    /** Creates an RGBA8 framebuffer-backed texture, available as a normal sampleable texture. */
    public static long renderTargetCreate(long sessionId, int width, int height) {
        if (!AVAILABLE || sessionId == 0L || width <= 0 || height <= 0
                || width > 4096 || height > 4096
                || (long) width * (long) height * 4L > 64L * 1024L * 1024L) return 0L;
        return nativeRenderTargetCreate(sessionId, width, height);
    }

    /** Begins rendering into a target within an active frame; nested passes restore their parent on end. */
    public static boolean renderTargetBegin(long sessionId, long targetId,
            float red, float green, float blue, float alpha) {
        return AVAILABLE && sessionId != 0L && targetId != 0L
                && isUnit(red) && isUnit(green) && isUnit(blue) && isUnit(alpha)
                && nativeRenderTargetBegin(sessionId, targetId, red, green, blue, alpha);
    }

    /** Ends the current offscreen render pass. */
    public static boolean renderTargetEnd(long sessionId) {
        return AVAILABLE && sessionId != 0L && nativeRenderTargetEnd(sessionId);
    }

    /** Begins a composited frame and clears its background. */
    public static boolean frameBegin(long sessionId, float red, float green, float blue, float alpha) {
        return AVAILABLE && sessionId != 0L && isUnit(red) && isUnit(green) && isUnit(blue) && isUnit(alpha)
                && nativeFrameBegin(sessionId, red, green, blue, alpha);
    }

    /** Draws a texture in a normalized rectangle; rotation is radians, opacity is [0,1]. */
    public static boolean textureDrawRegion(long sessionId, long textureId, float x, float y,
            float width, float height, float rotationRadians, float opacity) {
        return AVAILABLE && sessionId != 0L && textureId != 0L && isFinite(x)
                && isFinite(y) && isFinite(width) && isFinite(height)
                && isFinite(rotationRadians) && isUnit(opacity)
                && x >= 0.0f && y >= 0.0f && width > 0.0f && height > 0.0f
                && x + width <= 1.0f && y + height <= 1.0f
                && nativeTextureDrawRegion(sessionId, textureId, x, y, width, height, rotationRadians, opacity);
    }

    /** Draws a normalized atlas UV rectangle into a compositor layer. UV origin is top-left. */
    public static boolean textureDrawRegionUv(long sessionId, long textureId, float x, float y,
            float width, float height, float rotationRadians, float opacity,
            float u0, float v0, float u1, float v1) {
        return AVAILABLE && sessionId != 0L && textureId != 0L
                && isFinite(x) && isFinite(y) && isFinite(width) && isFinite(height)
                && isFinite(rotationRadians) && isUnit(opacity)
                && isFinite(u0) && isFinite(v0) && isFinite(u1) && isFinite(v1)
                && x >= 0.0f && y >= 0.0f && width > 0.0f && height > 0.0f
                && x + width <= 1.0f && y + height <= 1.0f
                && u0 >= 0.0f && v0 >= 0.0f && u1 <= 1.0f && v1 <= 1.0f
                && u1 > u0 && v1 > v0
                && nativeTextureDrawRegionUv(sessionId, textureId, x, y, width, height,
                        rotationRadians, opacity, u0, v0, u1, v1);
    }

    /** Draws a full texture layer with GPU-side RGBA tint modulation. */
    public static boolean textureDrawRegionTint(long sessionId, long textureId, float x, float y,
            float width, float height, float rotationRadians, float opacity,
            float red, float green, float blue, float tintAlpha) {
        return AVAILABLE && sessionId != 0L && textureId != 0L
                && isFinite(x) && isFinite(y) && isFinite(width) && isFinite(height)
                && isFinite(rotationRadians) && isUnit(opacity)
                && isUnit(red) && isUnit(green) && isUnit(blue) && isUnit(tintAlpha)
                && x >= 0.0f && y >= 0.0f && width > 0.0f && height > 0.0f
                && x + width <= 1.0f && y + height <= 1.0f
                && nativeTextureDrawRegionTint(sessionId, textureId, x, y, width, height,
                        rotationRadians, opacity, red, green, blue, tintAlpha);
    }

    /** Draws a texture through a GPU alpha (0) or luminance (1) mask. */
    public static boolean textureDrawRegionMask(long sessionId, long textureId, long maskTextureId,
            float x, float y, float width, float height, float rotationRadians, float opacity,
            float u0, float v0, float u1, float v1, int maskMode) {
        return AVAILABLE && sessionId != 0L && textureId != 0L && maskTextureId != 0L
                && isFinite(x) && isFinite(y) && isFinite(width) && isFinite(height)
                && isFinite(rotationRadians) && isUnit(opacity) && (maskMode == 0 || maskMode == 1)
                && x >= 0.0f && y >= 0.0f && width > 0.0f && height > 0.0f
                && x + width <= 1.0f && y + height <= 1.0f
                && isFinite(u0) && isFinite(v0) && isFinite(u1) && isFinite(v1)
                && u0 >= 0.0f && v0 >= 0.0f && u1 <= 1.0f && v1 <= 1.0f
                && u1 > u0 && v1 > v0
                && nativeTextureDrawRegionMask(sessionId, textureId, maskTextureId,
                        x, y, width, height, rotationRadians, opacity, u0, v0, u1, v1, maskMode);
    }

    /** Draws R/RG textures with explicit channel interpretation; mask channels: alpha, luminance, red, green. */
    public static boolean textureDrawRegionChannels(long sessionId, long textureId, long maskTextureId,
            int channelMode, int maskChannel, float x, float y, float width, float height,
            float rotationRadians, float opacity, float u0, float v0, float u1, float v1) {
        return AVAILABLE && sessionId != 0L && textureId != 0L
                && isValidTextureChannelMode(channelMode) && maskChannel >= 0 && maskChannel <= 3
                && isFinite(x) && isFinite(y) && isFinite(width) && isFinite(height)
                && isFinite(rotationRadians) && isUnit(opacity)
                && x >= 0.0f && y >= 0.0f && width > 0.0f && height > 0.0f
                && x + width <= 1.0f && y + height <= 1.0f
                && isFinite(u0) && isFinite(v0) && isFinite(u1) && isFinite(v1)
                && u0 >= 0.0f && v0 >= 0.0f && u1 <= 1.0f && v1 <= 1.0f
                && u1 > u0 && v1 > v0
                && nativeTextureDrawRegionChannels(sessionId, textureId, maskTextureId,
                        channelMode, maskChannel, x, y, width, height, rotationRadians,
                        opacity, u0, v0, u1, v1);
    }

    /** Draws a layer through two GPU masks. combineMode: 0 multiply, 1 min, 2 max, 3 clamped add. */
    public static boolean textureDrawRegionMultiMask(long sessionId, long textureId, long mask1Id, long mask2Id,
            int mask1Channel, int mask2Channel, int combineMode, int channelMode,
            float x, float y, float width, float height, float rotationRadians, float opacity,
            float u0, float v0, float u1, float v1) {
        return AVAILABLE && sessionId != 0L && textureId != 0L && mask1Id != 0L && mask2Id != 0L
                && mask1Id != mask2Id && mask1Channel >= 0 && mask1Channel <= 3
                && mask2Channel >= 0 && mask2Channel <= 3 && combineMode >= 0 && combineMode <= 3
                && isValidTextureChannelMode(channelMode)
                && isFinite(x) && isFinite(y) && isFinite(width) && isFinite(height)
                && isFinite(rotationRadians) && isUnit(opacity)
                && x >= 0.0f && y >= 0.0f && width > 0.0f && height > 0.0f
                && x + width <= 1.0f && y + height <= 1.0f
                && isFinite(u0) && isFinite(v0) && isFinite(u1) && isFinite(v1)
                && u0 >= 0.0f && v0 >= 0.0f && u1 <= 1.0f && v1 <= 1.0f
                && u1 > u0 && v1 > v0
                && nativeTextureDrawRegionMultiMask(sessionId, textureId, mask1Id, mask2Id,
                        mask1Channel, mask2Channel, combineMode, channelMode, x, y, width, height,
                        rotationRadians, opacity, u0, v0, u1, v1);
    }

    /** Draws a layer with blend mode: 0 normal, 1 additive, 2 multiply, 3 screen. */
    public static boolean textureDrawRegionBlend(long sessionId, long textureId, int blendMode,
            float x, float y, float width, float height, float rotationRadians, float opacity) {
        return AVAILABLE && sessionId != 0L && textureId != 0L && blendMode >= 0 && blendMode <= 3
                && isFinite(x) && isFinite(y) && isFinite(width) && isFinite(height)
                && isFinite(rotationRadians) && isUnit(opacity)
                && x >= 0.0f && y >= 0.0f && width > 0.0f && height > 0.0f
                && x + width <= 1.0f && y + height <= 1.0f
                && nativeTextureDrawRegionBlend(sessionId, textureId, blendMode,
                        x, y, width, height, rotationRadians, opacity);
    }

    /** Draws a layer rotated around a normalized pivot within its own bounds. */
    public static boolean textureDrawRegionPivot(long sessionId, long textureId,
            float x, float y, float width, float height, float rotationRadians, float opacity,
            float pivotX, float pivotY) {
        return AVAILABLE && sessionId != 0L && textureId != 0L
                && isFinite(x) && isFinite(y) && isFinite(width) && isFinite(height)
                && isFinite(rotationRadians) && isUnit(opacity) && isUnit(pivotX) && isUnit(pivotY)
                && x >= 0.0f && y >= 0.0f && width > 0.0f && height > 0.0f
                && x + width <= 1.0f && y + height <= 1.0f
                && nativeTextureDrawRegionPivot(sessionId, textureId, x, y, width, height,
                        rotationRadians, opacity, pivotX, pivotY);
    }


    /** Draws with image fit mode: 0 stretch, 1 contain, 2 cover. */
    public static boolean textureDrawRegionFit(long sessionId, long textureId,
            float x, float y, float width, float height, float rotationRadians, float opacity, int fitMode) {
        return AVAILABLE && sessionId != 0L && textureId != 0L && fitMode >= 0 && fitMode <= 2
                && isFinite(x) && isFinite(y) && isFinite(width) && isFinite(height)
                && isFinite(rotationRadians) && isUnit(opacity)
                && x >= 0.0f && y >= 0.0f && width > 0.0f && height > 0.0f
                && x + width <= 1.0f && y + height <= 1.0f
                && nativeTextureDrawRegionFit(sessionId, textureId, x, y, width, height, rotationRadians, opacity, fitMode);
    }

    /** Applies a separable Gaussian blur in-place to an uploaded RGBA8 texture. */
    public static boolean textureBlur(long sessionId, long textureId, int radius) {
        return AVAILABLE && sessionId != 0L && textureId != 0L
                && radius >= 1 && radius <= 24
                && nativeBlurTexture(sessionId, textureId, radius);
    }

    /** Presents the active composited frame. */
    public static boolean frameEnd(long sessionId) {
        return AVAILABLE && sessionId != 0L && nativeFrameEnd(sessionId);
    }

    /**
     * Releases EGL and the acquired ANativeWindow reference.
     * Must be called on the same thread used by attachSurface.
     */
    public static boolean detachSurface(long sessionId) {
        if (!AVAILABLE || sessionId == 0L) return false;
        return nativeDetachSurface(sessionId);
    }

    /**
     * Fills a software ARGB_8888 Bitmap with a diagnostic checkerboard.
     * Reflection selects Bitmap.setPixels(int[], ...) exactly, avoiding
     * Chaquopy overload resolution for Android Canvas/Paint color methods.
     */
    public static void prepareTestBitmap(Object bitmap) {
        prepareTestBitmap(bitmap, 0);
    }

    /**
     * Fills a software ARGB_8888 Bitmap with one of two visibly distinct patterns.
     * Variant 1 is used to prove that an existing GPU texture receives new pixels.
     */
    public static void prepareTestBitmap(Object bitmap, int variant) {
        if (bitmap == null) throw new IllegalArgumentException("Bitmap must not be null");
        if (variant < 0 || variant > 1) {
            throw new IllegalArgumentException("Unsupported diagnostic Bitmap variant");
        }
        try {
            Class<?> type = bitmap.getClass();
            int width = ((Number) type.getMethod("getWidth").invoke(bitmap)).intValue();
            int height = ((Number) type.getMethod("getHeight").invoke(bitmap)).intValue();
            if (width <= 0 || height <= 0 || (long) width * height > 4L * 1024L * 1024L) {
                throw new IllegalArgumentException("Invalid diagnostic Bitmap dimensions");
            }
            int[] pixels = new int[width * height];
            final int background = variant == 0 ? 0xff121a26 : 0xff24152f;
            final int accent = variant == 0 ? 0xff14bedc : 0xffffb020;
            for (int y = 0; y < height; y++) {
                for (int x = 0; x < width; x++) {
                    boolean bright = ((((x / 32) + (y / 32) + variant) & 1) == 0);
                    pixels[y * width + x] = bright ? accent : background;
                }
            }
            Method setPixels = type.getMethod("setPixels", int[].class,
                    int.class, int.class, int.class, int.class, int.class, int.class);
            setPixels.invoke(bitmap, new Object[] {
                    pixels, Integer.valueOf(0), Integer.valueOf(width),
                    Integer.valueOf(0), Integer.valueOf(0),
                    Integer.valueOf(width), Integer.valueOf(height)
            });
        } catch (IllegalArgumentException failure) {
            throw failure;
        } catch (Exception failure) {
            throw new IllegalArgumentException("Unable to populate diagnostic Bitmap", failure);
        }
    }

    /** Creates deterministic direct RGBA8 test pixels for independent texture diagnostics. */
    public static ByteBuffer createTestRgbaBuffer(int width, int height, int variant) {
        if (width <= 0 || height <= 0 || width > 8192 || height > 8192 || variant < 0 || variant > 4) throw new IllegalArgumentException("Invalid test texture dimensions or variant");
        long bytes = (long) width * (long) height * 4L;
        if (bytes > 64L * 1024L * 1024L) throw new IllegalArgumentException("Test texture exceeds 64 MiB");
        ByteBuffer pixels = ByteBuffer.allocateDirect((int) bytes);
        final int[][] colors = new int[][] { {24, 72, 112}, {112, 48, 24}, {40, 104, 56} };
        int[] color = colors[variant < 3 ? variant : 0];
        final int[][] atlasColors = new int[][] {
            {235, 70, 55}, {55, 190, 95}, {55, 115, 235}, {245, 195, 55}
        };
        final int[][] alphaAtlasColors = new int[][] {
            {255, 92, 72}, {54, 220, 180}, {100, 145, 255}, {255, 205, 72}
        };
        for (int y = 0; y < height; y++) {
            for (int x = 0; x < width; x++) {
                if (variant == 3) {
                    int quadrant = (y >= height / 2 ? 2 : 0) + (x >= width / 2 ? 1 : 0);
                    int[] tile = atlasColors[quadrant];
                    pixels.put((byte) tile[0]);
                    pixels.put((byte) tile[1]);
                    pixels.put((byte) tile[2]);
                    pixels.put((byte) 255);
                } else if (variant == 4) {
                    int quadrant = (y >= height / 2 ? 2 : 0) + (x >= width / 2 ? 1 : 0);
                    int localX = x % (width / 2), localY = y % (height / 2);
                    int dx = localX - width / 4, dy = localY - height / 4;
                    int radiusSquared = dx * dx + dy * dy;
                    int alpha = 0;
                    if (localX < 3 || localY < 3 || localX >= width / 2 - 3 || localY >= height / 2 - 3) {
                        alpha = 255;
                    } else if (quadrant == 0) {
                        alpha = radiusSquared < 26 * 26 ? 255 : (radiusSquared < 39 * 39 ? 128 : 0);
                    } else if (quadrant == 1) {
                        int stripe = (localX + localY) % 40;
                        alpha = stripe < 14 ? 220 : (localY > 54 && localY < 74 ? 96 : 0);
                    } else if (quadrant == 2) {
                        alpha = (localX >= 45 && localX <= 83) || (localY >= 45 && localY <= 83) ? 255 : 0;
                        if (radiusSquared < 14 * 14) alpha = 128;
                    } else {
                        alpha = radiusSquared >= 25 * 25 && radiusSquared <= 45 * 45
                                ? 255 : (radiusSquared < 18 * 18 ? 96 : 0);
                    }
                    int[] tile = alphaAtlasColors[quadrant];
                    pixels.put((byte) tile[0]); pixels.put((byte) tile[1]); pixels.put((byte) tile[2]);
                    pixels.put((byte) alpha);
                } else {
                    boolean accent = (((x / 16) + (y / 16)) & 1) == 0;
                    pixels.put((byte) (accent ? color[0] : color[0] / 2));
                    pixels.put((byte) (accent ? color[1] : color[1] / 2));
                    pixels.put((byte) (accent ? color[2] : color[2] / 2));
                    pixels.put((byte) 255);
                }
            }
        }
        pixels.flip();
        return pixels;
    }
    /**
     * Creates a managed renderer whose EGL calls are serialized on its own
     * single render thread. Returns null when the native library is unavailable.
     */
    public static Renderer createRenderer() {
        return AVAILABLE ? new Renderer() : null;
    }

    /**
     * High-level renderer API. Futures complete on the render thread; callers
     * should not wait on them from Android's UI thread.
     */
    private static final class VideoSourceState {
        final Object surfaceTexture;
        final long outputTextureId;
        final long loopCacheTextureId;
        final Method timestampMethod;
        final AtomicBoolean framePending = new AtomicBoolean(false);
        final AtomicBoolean loopCacheReady = new AtomicBoolean(false);
        final AtomicLong frameNotifications = new AtomicLong();
        final AtomicLong frameUpdates = new AtomicLong();
        final AtomicLong frameUpdateFailures = new AtomicLong();
        final AtomicLong frameConversions = new AtomicLong();
        final AtomicLong frameSequence = new AtomicLong();
        final AtomicLong framePumpGeneration = new AtomicLong();
        final AtomicLong loopCacheCaptures = new AtomicLong();
        final AtomicLong loopCacheRestores = new AtomicLong();
        final AtomicLong loopCacheFailures = new AtomicLong();
        final AtomicLong mediaPlayerLoopBoundaries = new AtomicLong();
        final AtomicLong timestampLoopBoundaries = new AtomicLong();
        final AtomicLong coalescedNotifications = new AtomicLong();
        final AtomicLong distinctFrameTimestamps = new AtomicLong();
        final AtomicLong duplicateFrameTimestamps = new AtomicLong();
        final AtomicLong nonMonotonicFrameTimestamps = new AtomicLong();
        final AtomicLong firstFrameTimestampNs = new AtomicLong();
        final AtomicLong lastFrameTimestampNs = new AtomicLong();
        final AtomicLong lastFrameArrivalRealtimeNs = new AtomicLong();
        final AtomicLong lastFrameIntervalNs = new AtomicLong();
        final AtomicLong lastTimestampRegressionGapNs = new AtomicLong();
        final AtomicLong maxTimestampRegressionGapNs = new AtomicLong();
        final AtomicLong lastTimestampRegressionRealtimeNs = new AtomicLong();
        final AtomicLong lastTimestampBeforeRegressionNs = new AtomicLong();
        final AtomicLong lastTimestampAfterRegressionNs = new AtomicLong();
        volatile ScheduledFuture<?> framePumpFuture;
        volatile Runnable framePumpListener;
        volatile Object framePumpHandler;
        volatile Runnable loopBoundaryMonitor;
        VideoSourceState(Object texture, long output, long loopCache) {
            surfaceTexture = texture;
            outputTextureId = output;
            loopCacheTextureId = loopCache;
            Method getter = null;
            try { getter = texture.getClass().getMethod("getTimestamp"); }
            catch (Throwable ignored) {}
            timestampMethod = getter;
        }
        boolean recordFrameTimestamp() {
            if (timestampMethod == null) return true;
            try {
                Object value = timestampMethod.invoke(surfaceTexture);
                if (!(value instanceof Long)) return false;
                long timestamp = ((Long) value).longValue();
                if (timestamp <= 0L) return false;
                long previous = lastFrameTimestampNs.getAndSet(timestamp);
                long nowRealtimeNs = System.nanoTime();
                long previousArrivalNs = lastFrameArrivalRealtimeNs.get();
                if (previous == 0L) {
                    firstFrameTimestampNs.compareAndSet(0L, timestamp);
                    lastFrameArrivalRealtimeNs.set(nowRealtimeNs);
                    distinctFrameTimestamps.incrementAndGet();
                    return true;
                } else if (timestamp > previous) {
                    if (previousArrivalNs > 0L) {
                        lastFrameIntervalNs.set(nowRealtimeNs - previousArrivalNs);
                    }
                    lastFrameArrivalRealtimeNs.set(nowRealtimeNs);
                    distinctFrameTimestamps.incrementAndGet();
                    return true;
                } else if (timestamp == previous) {
                    duplicateFrameTimestamps.incrementAndGet();
                } else {
                    // SurfaceTexture timestamp regression: record the wall-clock
                    // interval across the discontinuity without changing playback.
                    long boundaryGapNs = previousArrivalNs > 0L
                            ? Math.max(0L, nowRealtimeNs - previousArrivalNs) : 0L;
                    lastFrameIntervalNs.set(boundaryGapNs);
                    lastTimestampRegressionGapNs.set(boundaryGapNs);
                    maxTimestampRegressionGapNs.set(Math.max(
                            maxTimestampRegressionGapNs.get(), boundaryGapNs));
                    lastTimestampRegressionRealtimeNs.set(nowRealtimeNs);
                    lastTimestampBeforeRegressionNs.set(previous);
                    lastTimestampAfterRegressionNs.set(timestamp);
                    lastFrameArrivalRealtimeNs.set(nowRealtimeNs);
                    nonMonotonicFrameTimestamps.incrementAndGet();
                    timestampLoopBoundaries.incrementAndGet();
                    return true;
                }
            } catch (Throwable ignored) {}
            return false;
        }
    }

    public static final class Renderer implements AutoCloseable {
        private static final long VIDEO_FRAME_PUMP_INTERVAL_MS = 16L;
        private final ScheduledExecutorService executor;
        private long sessionId;
        private volatile boolean closed;
        private final Map<Long, VideoSourceState> videoSurfaceTextures = new HashMap<Long, VideoSourceState>();

        private Renderer() {
            executor = Executors.newSingleThreadScheduledExecutor(new ThreadFactory() {
                @Override
                public Thread newThread(Runnable task) {
                    Thread thread = new Thread(task, "ChatWallNativeRender");
                    thread.setDaemon(true);
                    return thread;
                }
            });
        }

        public synchronized Future<Long> attachSurface(final Object surface) {
            return executor.submit(new Callable<Long>() {
                @Override
                public Long call() {
                    if (closed || sessionId != 0L) return Long.valueOf(0L);
                    sessionId = NativeGraphics.attachSurface(surface);
                    return Long.valueOf(sessionId);
                }
            });
        }

        public synchronized Future<Long> attachSurfaceGles2Diagnostic(final Object surface) {
            return executor.submit(new Callable<Long>() {
                @Override
                public Long call() {
                    if (closed || sessionId != 0L) return Long.valueOf(0L);
                    sessionId = NativeGraphics.attachSurfaceGles2Diagnostic(surface);
                    return Long.valueOf(sessionId);
                }
            });
        }

        public synchronized Future<Boolean> renderTestFrame(
                final float red, final float green, final float blue,
                final float alpha) {
            return executor.submit(new Callable<Boolean>() {
                @Override
                public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L
                            && NativeGraphics.renderTestFrame(
                                    sessionId, red, green, blue, alpha));
                }
            });
        }

        public synchronized Future<Boolean> renderTestTexture() {
            return executor.submit(new Callable<Boolean>() {
                @Override
                public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L
                            && NativeGraphics.renderTestTexture(sessionId));
                }
            });
        }

        /** Queues an upload of caller-owned RGBA8 pixels. */
        public synchronized Future<Boolean> renderRgba(
                final ByteBuffer pixels, final int width, final int height) {
            if (pixels == null || !pixels.isDirect() || width <= 0 || height <= 0
                    || width > 8192 || height > 8192) {
                throw new IllegalArgumentException("Expected direct RGBA ByteBuffer and valid dimensions");
            }
            final long required = (long) width * (long) height * 4L;
            if (required > 64L * 1024L * 1024L || pixels.remaining() < required) {
                throw new IllegalArgumentException("RGBA ByteBuffer too small or exceeds 64 MiB");
            }
            final ByteBuffer source = pixels.slice();
            source.limit((int) required);
            final ByteBuffer stableCopy = ByteBuffer.allocateDirect((int) required);
            stableCopy.put(source);
            stableCopy.flip();
            return enqueueOwnedRgba(stableCopy, width, height);
        }

        /**
         * Converts an Android Bitmap to tightly packed RGBA8 and queues it for
         * upload. Object/reflection keeps this Java core independent of android.jar.
         * The bitmap is read synchronously; it may be recycled after this method returns.
         */
        public synchronized Future<Boolean> renderBitmap(Object bitmap) {
            if (bitmap == null) throw new IllegalArgumentException("Bitmap must not be null");
            try {
                Class<?> type = bitmap.getClass();
                Method getWidth = type.getMethod("getWidth");
                Method getHeight = type.getMethod("getHeight");
                int width = ((Number) getWidth.invoke(bitmap)).intValue();
                int height = ((Number) getHeight.invoke(bitmap)).intValue();
                if (width <= 0 || height <= 0 || width > 8192 || height > 8192) {
                    throw new IllegalArgumentException("Bitmap dimensions are invalid");
                }
                long required = (long) width * (long) height * 4L;
                if (required > 16L * 1024L * 1024L) {
                    throw new IllegalArgumentException("Bitmap exceeds the 16 MiB RGBA upload limit");
                }

                int[] argb = new int[(int) ((long) width * height)];
                Method getPixels = type.getMethod("getPixels", int[].class,
                        int.class, int.class, int.class, int.class, int.class, int.class);
                getPixels.invoke(bitmap, new Object[] {
                        argb, Integer.valueOf(0), Integer.valueOf(width),
                        Integer.valueOf(0), Integer.valueOf(0),
                        Integer.valueOf(width), Integer.valueOf(height)
                });

                ByteBuffer rgba = ByteBuffer.allocateDirect((int) required);
                for (int color : argb) {
                    rgba.put((byte) ((color >>> 16) & 0xff));
                    rgba.put((byte) ((color >>> 8) & 0xff));
                    rgba.put((byte) (color & 0xff));
                    rgba.put((byte) ((color >>> 24) & 0xff));
                }
                rgba.flip();
                return enqueueOwnedRgba(rgba, width, height);
            } catch (IllegalArgumentException failure) {
                throw failure;
            } catch (Exception failure) {
                throw new IllegalArgumentException(
                        "Unable to read Bitmap pixels; use a software ARGB_8888 bitmap", failure);
            }
        }

        /**
         * Decodes an image content URI into a bounded software ARGB_8888 Bitmap.
         * Bounds are read first; the actual decode is sampled to stay within
         * maxDimension and a 16 MiB RGBA decode limit.
         */
        public static Object decodeImageUri(Object context, Object uri, int maxDimension) {
            if (context == null || uri == null) {
                throw new IllegalArgumentException("Context and image URI are required");
            }
            if (maxDimension <= 0) maxDimension = 4096;
            maxDimension = Math.min(maxDimension, 4096);
            Object boundsStream = null;
            Object imageStream = null;
            try {
                Class<?> uriClass = Class.forName("android.net.Uri");
                Class<?> resolverClass = Class.forName("android.content.ContentResolver");
                Class<?> factoryClass = Class.forName("android.graphics.BitmapFactory");
                Class<?> optionsClass = Class.forName("android.graphics.BitmapFactory$Options");
                Class<?> rectClass = Class.forName("android.graphics.Rect");
                Class<?> inputStreamClass = Class.forName("java.io.InputStream");
                Object resolver = context.getClass().getMethod("getContentResolver").invoke(context);
                Method openStream = resolverClass.getMethod("openInputStream", uriClass);
                Method decodeStream = factoryClass.getMethod("decodeStream", inputStreamClass, rectClass, optionsClass);
                Object bounds = optionsClass.getConstructor().newInstance();
                optionsClass.getField("inJustDecodeBounds").setBoolean(bounds, true);
                boundsStream = openStream.invoke(resolver, uri);
                if (boundsStream == null) throw new IllegalArgumentException("Unable to open image URI");
                decodeStream.invoke(null, boundsStream, null, bounds);
                ((InputStream) boundsStream).close();
                boundsStream = null;

                int sourceWidth = optionsClass.getField("outWidth").getInt(bounds);
                int sourceHeight = optionsClass.getField("outHeight").getInt(bounds);
                if (sourceWidth <= 0 || sourceHeight <= 0) {
                    throw new IllegalArgumentException("Unsupported or corrupt image source");
                }
                int sample = 1;
                while (((long) sourceWidth + sample - 1L) / sample > maxDimension
                        || ((long) sourceHeight + sample - 1L) / sample > maxDimension
                        || (((long) sourceWidth + sample - 1L) / sample)
                                * (((long) sourceHeight + sample - 1L) / sample) > 4L * 1024L * 1024L) {
                    if (sample >= 128) throw new IllegalArgumentException("Image dimensions exceed decode limits");
                    sample <<= 1;
                }

                Object options = optionsClass.getConstructor().newInstance();
                optionsClass.getField("inJustDecodeBounds").setBoolean(options, false);
                optionsClass.getField("inSampleSize").setInt(options, sample);
                optionsClass.getField("inMutable").setBoolean(options, true);
                Class<?> configClass = Class.forName("android.graphics.Bitmap$Config");
                Object argb8888 = configClass.getField("ARGB_8888").get(null);
                optionsClass.getField("inPreferredConfig").set(options, argb8888);
                imageStream = openStream.invoke(resolver, uri);
                if (imageStream == null) throw new IllegalArgumentException("Unable to reopen image URI");
                Object bitmap = decodeStream.invoke(null, imageStream, null, options);
                ((InputStream) imageStream).close();
                imageStream = null;
                if (bitmap == null) throw new IllegalArgumentException("BitmapFactory could not decode image URI");
                int decodedWidth = ((Number) bitmap.getClass().getMethod("getWidth").invoke(bitmap)).intValue();
                int decodedHeight = ((Number) bitmap.getClass().getMethod("getHeight").invoke(bitmap)).intValue();
                long decodedBytes = (long) decodedWidth * (long) decodedHeight * 4L;
                if (decodedWidth <= 0 || decodedHeight <= 0 || decodedBytes > 16L * 1024L * 1024L) {
                    bitmap.getClass().getMethod("recycle").invoke(bitmap);
                    throw new IllegalArgumentException("Decoded image exceeds the 16 MiB RGBA limit");
                }
                return bitmap;
            } catch (IllegalArgumentException failure) {
                throw failure;
            } catch (Exception failure) {
                throw new IllegalArgumentException("Unable to decode image URI", failure);
            } finally {
                try { if (boundsStream != null) ((InputStream) boundsStream).close(); } catch (Exception ignored) { }
                try { if (imageStream != null) ((InputStream) imageStream).close(); } catch (Exception ignored) { }
            }
        }

        /**
         * Queues a software Android Bitmap for direct NDK pixel access and GLES upload.
         * The Bitmap remains strongly referenced until the render-thread Future completes.
         */
        public synchronized Future<Boolean> uploadBitmapTexture(
                final long textureId, final Object bitmap) {
            if (textureId == 0L || bitmap == null) {
                throw new IllegalArgumentException("Texture handle and Bitmap are required");
            }
            try {
                Class<?> type = bitmap.getClass();
                final int width = ((Number) type.getMethod("getWidth").invoke(bitmap)).intValue();
                final int height = ((Number) type.getMethod("getHeight").invoke(bitmap)).intValue();
                if (width <= 0 || height <= 0 || width > 8192 || height > 8192) {
                    throw new IllegalArgumentException("Bitmap dimensions are invalid");
                }
                final long required = (long) width * (long) height * 4L;
                if (required > 16L * 1024L * 1024L) {
                    throw new IllegalArgumentException("Bitmap exceeds the 16 MiB RGBA upload limit");
                }
                final long enqueueStart = System.nanoTime();
                Future<Boolean> queued = executor.submit(new Callable<Boolean>() {
                    @Override public Boolean call() {
                        return Boolean.valueOf(sessionId != 0L && textureId != 0L
                                && NativeGraphics.nativeUploadBitmapTexture(
                                        sessionId, textureId, bitmap, width, height));
                    }
                });
                LAST_BITMAP_UPLOAD_STATS = String.format(Locale.US,
                        "bitmap_native_enqueue=%.3fms",
                        (System.nanoTime() - enqueueStart) / 1000000.0);
                return queued;
            } catch (IllegalArgumentException failure) {
                throw failure;
            } catch (Exception failure) {
                throw new IllegalArgumentException("Unable to inspect Android Bitmap", failure);
            }
        }

        /** Queues an RGBA buffer owned exclusively by this renderer for a texture handle. */
        private Future<Boolean> enqueueOwnedTextureRgba(final long textureId,
                final ByteBuffer ownedPixels, final int width, final int height) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L && textureId != 0L
                            && NativeGraphics.nativeUploadTexture(
                                    sessionId, textureId, ownedPixels, width, height));
                }
            });
        }

        /** Queues a buffer owned exclusively by this renderer. */
        private Future<Boolean> enqueueOwnedRgba(
                final ByteBuffer ownedPixels, final int width, final int height) {
            return executor.submit(new Callable<Boolean>() {
                @Override
                public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L
                            && NativeGraphics.nativeRenderRgba(
                                    sessionId, ownedPixels, width, height));
                }
            });
        }


        /** Creates a framebuffer-backed RGBA8 texture on the render thread. */
        public synchronized Future<Long> createRenderTarget(final int width, final int height) {
            return executor.submit(new Callable<Long>() {
                @Override public Long call() {
                    return Long.valueOf(sessionId == 0L ? 0L : NativeGraphics.renderTargetCreate(sessionId, width, height));
                }
            });
        }

        /** Begins an offscreen render pass; nested passes restore the previous target. */
        public synchronized Future<Boolean> beginRenderTarget(final long targetId,
                final float red, final float green, final float blue, final float alpha) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L
                            && NativeGraphics.renderTargetBegin(sessionId, targetId, red, green, blue, alpha));
                }
            });
        }

        /** Ends the current offscreen render pass. */
        public synchronized Future<Boolean> endRenderTarget() {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L && NativeGraphics.renderTargetEnd(sessionId));
                }
            });
        }

        public synchronized Future<Boolean> frameBegin(final float red, final float green, final float blue, final float alpha) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() { return Boolean.valueOf(sessionId != 0L && NativeGraphics.frameBegin(sessionId, red, green, blue, alpha)); }
            });
        }

        public synchronized Future<Boolean> drawTextureRegion(final long textureId, final float x, final float y,
                final float width, final float height, final float rotationRadians, final float opacity) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() { return Boolean.valueOf(sessionId != 0L && NativeGraphics.textureDrawRegion(sessionId, textureId, x, y, width, height, rotationRadians, opacity)); }
            });
        }

        /** Draws a sub-rectangle of a shared texture atlas. */
        public synchronized Future<Boolean> drawTextureRegionUv(final long textureId, final float x, final float y,
                final float width, final float height, final float rotationRadians, final float opacity,
                final float u0, final float v0, final float u1, final float v1) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L && NativeGraphics.textureDrawRegionUv(
                            sessionId, textureId, x, y, width, height, rotationRadians, opacity,
                            u0, v0, u1, v1));
                }
            });
        }

        /** Queues one GPU-tinted compositor layer draw on the render thread. */
        public synchronized Future<Boolean> drawTextureRegionTint(final long textureId, final float x, final float y,
                final float width, final float height, final float rotationRadians, final float opacity,
                final float red, final float green, final float blue, final float tintAlpha) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L && NativeGraphics.textureDrawRegionTint(
                            sessionId, textureId, x, y, width, height, rotationRadians, opacity,
                            red, green, blue, tintAlpha));
                }
            });
        }

        /** Queues a GPU alpha/luminance mask draw on the render thread. */
        public synchronized Future<Boolean> drawTextureRegionMask(final long textureId, final long maskTextureId,
                final float x, final float y, final float width, final float height,
                final float rotationRadians, final float opacity, final float u0, final float v0,
                final float u1, final float v1, final int maskMode) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L && NativeGraphics.textureDrawRegionMask(
                            sessionId, textureId, maskTextureId, x, y, width, height,
                            rotationRadians, opacity, u0, v0, u1, v1, maskMode));
                }
            });
        }

        /** Queues explicit R/RG channel interpretation and optional red/green mask sampling. */
        public synchronized Future<Boolean> drawTextureRegionChannels(final long textureId, final long maskTextureId,
                final int channelMode, final int maskChannel, final float x, final float y,
                final float width, final float height, final float rotationRadians, final float opacity,
                final float u0, final float v0, final float u1, final float v1) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L && NativeGraphics.textureDrawRegionChannels(
                            sessionId, textureId, maskTextureId, channelMode, maskChannel,
                            x, y, width, height, rotationRadians, opacity, u0, v0, u1, v1));
                }
            });
        }

        /** Queues a layer draw through two independent GPU masks. */
        public synchronized Future<Boolean> drawTextureRegionMultiMask(final long textureId,
                final long mask1Id, final long mask2Id, final int mask1Channel, final int mask2Channel,
                final int combineMode, final int channelMode, final float x, final float y,
                final float width, final float height, final float rotationRadians, final float opacity,
                final float u0, final float v0, final float u1, final float v1) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L && NativeGraphics.textureDrawRegionMultiMask(
                            sessionId, textureId, mask1Id, mask2Id, mask1Channel, mask2Channel,
                            combineMode, channelMode, x, y, width, height, rotationRadians,
                            opacity, u0, v0, u1, v1));
                }
            });
        }

        /** Queues a compositor layer with normal, additive, multiply, or screen blending. */
        public synchronized Future<Boolean> drawTextureRegionBlend(final long textureId,
                final int blendMode, final float x, final float y, final float width, final float height,
                final float rotationRadians, final float opacity) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L && NativeGraphics.textureDrawRegionBlend(
                            sessionId, textureId, blendMode, x, y, width, height,
                            rotationRadians, opacity));
                }
            });
        }

        /** Queues a layer draw using a custom normalized rotation pivot. */
        public synchronized Future<Boolean> drawTextureRegionPivot(final long textureId,
                final float x, final float y, final float width, final float height,
                final float rotationRadians, final float opacity, final float pivotX, final float pivotY) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L && NativeGraphics.textureDrawRegionPivot(
                            sessionId, textureId, x, y, width, height, rotationRadians, opacity, pivotX, pivotY));
                }
            });
        }


        /** Queues a texture draw with stretch, contain, or cover fitting. */
        public synchronized Future<Boolean> drawTextureRegionFit(final long textureId,
                final float x, final float y, final float width, final float height,
                final float rotationRadians, final float opacity, final int fitMode) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L && NativeGraphics.textureDrawRegionFit(
                            sessionId, textureId, x, y, width, height, rotationRadians, opacity, fitMode));
                }
            });
        }

        /**
         * Submits an entire ordered scene as one render-thread operation.
         * layerData uses six floats per layer: x, y, width, height, rotationRadians, opacity.
         * fitModes uses 0=stretch, 1=contain, 2=cover. Array order is back-to-front.
         */
        public synchronized Future<Boolean> renderScene(
                final float clearRed, final float clearGreen, final float clearBlue, final float clearAlpha,
                final long[] textureIds, final float[] layerData, final int[] fitModes) {
            if (textureIds == null || layerData == null || fitModes == null
                    || textureIds.length == 0 || textureIds.length > 16
                    || layerData.length != textureIds.length * 6
                    || fitModes.length != textureIds.length
                    || !isUnit(clearRed) || !isUnit(clearGreen)
                    || !isUnit(clearBlue) || !isUnit(clearAlpha)) {
                throw new IllegalArgumentException("Invalid scene arrays, layer count, or clear color");
            }
            final long[] ownedTextureIds = textureIds.clone();
            final float[] ownedLayerData = layerData.clone();
            final int[] ownedFitModes = fitModes.clone();
            for (int i = 0; i < ownedTextureIds.length; i++) {
                int offset = i * 6;
                float x = ownedLayerData[offset];
                float y = ownedLayerData[offset + 1];
                float width = ownedLayerData[offset + 2];
                float height = ownedLayerData[offset + 3];
                float rotation = ownedLayerData[offset + 4];
                float opacity = ownedLayerData[offset + 5];
                if (ownedTextureIds[i] == 0L || !isFinite(x) || !isFinite(y)
                        || !isFinite(width) || !isFinite(height) || !isFinite(rotation)
                        || !isUnit(opacity) || x < 0.0f || y < 0.0f
                        || width <= 0.0f || height <= 0.0f
                        || x + width > 1.0f || y + height > 1.0f
                        || ownedFitModes[i] < 0 || ownedFitModes[i] > 2) {
                    throw new IllegalArgumentException("Invalid scene layer at index " + i);
                }
            }
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    if (sessionId == 0L) return Boolean.FALSE;
                    return Boolean.valueOf(NativeGraphics.nativeRenderScene(
                            sessionId, clearRed, clearGreen, clearBlue, clearAlpha,
                            ownedTextureIds, ownedLayerData, ownedFitModes));
                }
            });
        }

        public synchronized Future<Boolean> frameEnd() {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() { return Boolean.valueOf(sessionId != 0L && NativeGraphics.frameEnd(sessionId)); }
            });
        }

        /**
         * Presents the current video output as one indivisible diagnostic frame.
         * Keeping begin/draw/end in one executor task prevents decoder updates from
         * being queued between the native render-pass boundaries.
         */
        public synchronized Future<Boolean> presentVideoSource(final long sourceId) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    if (closed || sessionId == 0L) return Boolean.FALSE;
                    VideoSourceState state;
                    synchronized (videoSurfaceTextures) {
                        state = videoSurfaceTextures.get(Long.valueOf(sourceId));
                    }
                    if (state == null || !NativeGraphics.frameBegin(sessionId,
                            0.012f, 0.018f, 0.028f, 1.0f)) return Boolean.FALSE;
                    boolean drawn = false;
                    boolean ended = false;
                    try {
                        drawn = NativeGraphics.textureDrawRegionFit(sessionId,
                                state.outputTextureId, 0.0f, 0.0f, 1.0f, 1.0f,
                                0.0f, 1.0f, 2);
                    } finally {
                        ended = NativeGraphics.frameEnd(sessionId);
                    }
                    return Boolean.valueOf(drawn && ended);
                }
            });
        }

        /** Snapshot: notifications, successful OES updates, failed updates, coalesced callbacks. */
        public synchronized Future<long[]> getVideoSourceStats(final long sourceId) {
            return executor.submit(new Callable<long[]>() {
                @Override public long[] call() {
                    VideoSourceState state;
                    synchronized (videoSurfaceTextures) {
                        state = videoSurfaceTextures.get(Long.valueOf(sourceId));
                    }
                    if (state == null) return new long[] {
                        0L, 0L, 0L, 0L, 0L, 0L, 0L, 0L, 0L, 0L, 0L,
                        0L, 0L, 0L, 0L, 0L, 0L, 0L,
                        0L, 0L, 0L, 0L, 0L, 0L, 0L, 0L
                    };
                    return new long[] {
                        state.frameNotifications.get(), state.frameUpdates.get(),
                        state.frameUpdateFailures.get(), state.coalescedNotifications.get(),
                        state.distinctFrameTimestamps.get(), state.duplicateFrameTimestamps.get(),
                        state.nonMonotonicFrameTimestamps.get(), state.firstFrameTimestampNs.get(),
                        state.lastFrameTimestampNs.get(), state.timestampMethod == null ? 0L : 1L,
                        state.frameConversions.get(), state.lastFrameIntervalNs.get(),
                        state.lastTimestampRegressionGapNs.get(), state.maxTimestampRegressionGapNs.get(),
                        state.lastTimestampRegressionRealtimeNs.get(),
                        state.lastTimestampBeforeRegressionNs.get(),
                        state.lastTimestampAfterRegressionNs.get(),
                        state.lastFrameArrivalRealtimeNs.get(),
                        state.frameSequence.get(), state.loopCacheReady.get() ? 1L : 0L,
                        state.loopCacheCaptures.get(), state.loopCacheRestores.get(),
                        state.loopCacheFailures.get(), state.mediaPlayerLoopBoundaries.get(),
                        state.timestampLoopBoundaries.get(), state.framePumpGeneration.get()
                    };
                }
            });
        }

        /**
         * Creates an Engine-owned SurfaceTexture source and its ordinary RGBA
         * conversion target. Result: [sourceId, outputTextureId]. SurfaceTexture
         * and the external OES name never leave the Engine.
         */
        public synchronized Future<long[]> createVideoSource(final int width, final int height) {
            if (width <= 0 || height <= 0 || width > 4096 || height > 4096
                    || (long) width * (long) height * 4L > 64L * 1024L * 1024L) {
                throw new IllegalArgumentException("Video source dimensions exceed the 4096px / 64 MiB limit");
            }
            return executor.submit(new Callable<long[]>() {
                @Override public long[] call() {
                    if (sessionId == 0L) return null;
                    long[] handles = NativeGraphics.nativeCreateVideoSource(sessionId, width, height);
                    if (handles == null || handles.length != 3
                            || handles[0] == 0L || handles[1] == 0L || handles[2] == 0L) return null;
                    Object surfaceTexture = null;
                    long loopCacheTextureId = NativeGraphics.renderTargetCreate(sessionId, width, height);
                    try {
                        Class<?> textureClass = Class.forName("android.graphics.SurfaceTexture");
                        Constructor<?> constructor = textureClass.getConstructor(int.class);
                        surfaceTexture = constructor.newInstance(Integer.valueOf((int) handles[1]));
                        Method setSize = textureClass.getMethod("setDefaultBufferSize",
                                int.class, int.class);
                        setSize.invoke(surfaceTexture, Integer.valueOf(width), Integer.valueOf(height));
                        synchronized (videoSurfaceTextures) {
                            videoSurfaceTextures.put(Long.valueOf(handles[0]), new VideoSourceState(surfaceTexture, handles[2], loopCacheTextureId));
                        }
                        return new long[] { handles[0], handles[2] };
                    } catch (Throwable failure) {
                        if (surfaceTexture != null) {
                            try { surfaceTexture.getClass().getMethod("release").invoke(surfaceTexture); }
                            catch (Throwable ignored) {}
                        }
                        if (loopCacheTextureId != 0L) NativeGraphics.nativeDeleteTexture(sessionId, loopCacheTextureId);
                        NativeGraphics.nativeDeleteVideoSource(sessionId, handles[0]);
                        return null;
                    }
                }
            });
        }

        /** Copies one RGBA texture into a same-size render target without swapping the display surface. */
        private boolean copyVideoTextureToRenderTarget(long sourceTextureId, long outputTargetId) {
            if (sessionId == 0L || sourceTextureId == 0L || outputTargetId == 0L
                    || sourceTextureId == outputTargetId) return false;
            return NativeGraphics.nativeExecuteEffects(sessionId, sourceTextureId, outputTargetId,
                    new int[] {0}, new float[] {0.0f, 0.0f, 0.0f, 0.0f});
        }

        /** Captures the first converted video frame once; allocation/copy failure leaves playback untouched. */
        private void captureLoopCacheIfNeeded(VideoSourceState state) {
            if (state.loopCacheTextureId == 0L || state.loopCacheReady.get()) return;
            if (copyVideoTextureToRenderTarget(state.outputTextureId, state.loopCacheTextureId)) {
                state.loopCacheReady.set(true);
                state.loopCacheCaptures.incrementAndGet();
            } else {
                state.loopCacheFailures.incrementAndGet();
            }
        }

        /** Invalidates pending boundary work and resets the cached first frame for a new player binding. */
        public synchronized void resetVideoLoopCache(final long sourceId) {
            if (sourceId == 0L || closed) return;
            executor.submit(new Runnable() {
                @Override public void run() {
                    VideoSourceState state;
                    synchronized (videoSurfaceTextures) {
                        state = videoSurfaceTextures.get(Long.valueOf(sourceId));
                    }
                    if (state == null) return;
                    state.framePumpGeneration.incrementAndGet();
                    state.loopCacheReady.set(false);
                    state.frameSequence.set(0L);
                    state.firstFrameTimestampNs.set(0L);
                    state.lastFrameTimestampNs.set(0L);
                    state.mediaPlayerLoopBoundaries.set(0L);
                    state.timestampLoopBoundaries.set(0L);
                    state.loopCacheCaptures.set(0L);
                    state.loopCacheRestores.set(0L);
                    state.loopCacheFailures.set(0L);
                }
            });
        }

        /** Updates SurfaceTexture and copies its newest frame into the Engine RGBA target. */
        public synchronized Future<Boolean> updateVideoSource(final long sourceId) {
            if (sourceId == 0L) {
                throw new IllegalArgumentException("Video source handle must not be zero");
            }
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    if (sessionId == 0L) return Boolean.FALSE;
                    VideoSourceState state;
                    synchronized (videoSurfaceTextures) {
                        state = videoSurfaceTextures.get(Long.valueOf(sourceId));
                    }
                    if (state == null) return Boolean.FALSE;
                    int updateStatus = NativeGraphics.nativeUpdateVideoSourceIfChanged(
                            sessionId, sourceId, state.surfaceTexture);
                    if (updateStatus <= 0) return Boolean.FALSE;
                    state.frameUpdates.incrementAndGet();
                    if (updateStatus == 2) state.frameConversions.incrementAndGet();
                    boolean newFrame = state.recordFrameTimestamp();
                    if (updateStatus == 2 && newFrame) {
                        state.frameSequence.incrementAndGet();
                        captureLoopCacheIfNeeded(state);
                    }
                    return Boolean.TRUE;
                }
            });
        }

        // Engine-internal access only; this object never crosses the Python Runtime API boundary.
        synchronized Object getVideoSourceSurfaceTexture(long sourceId) {
            synchronized (videoSurfaceTextures) {
                VideoSourceState state = videoSurfaceTextures.get(Long.valueOf(sourceId));
                return state == null ? null : state.surfaceTexture;
            }
        }

        synchronized long getVideoSourceOutputTexture(long sourceId) {
            synchronized (videoSurfaceTextures) {
                VideoSourceState state = videoSurfaceTextures.get(Long.valueOf(sourceId));
                return state == null ? 0L : state.outputTextureId;
            }
        }

        /** Coalesces decoder callbacks, updates the RGBA target and posts the Consumer callback. */
        public synchronized void scheduleVideoFrame(final long sourceId,
                final Runnable frameListener, final Object frameHandler) {
            final VideoSourceState state;
            synchronized (videoSurfaceTextures) {
                state = videoSurfaceTextures.get(Long.valueOf(sourceId));
            }
            if (state == null) return;
            state.frameNotifications.incrementAndGet();
            ScheduledFuture<?> pump = state.framePumpFuture;
            if (pump != null && !pump.isCancelled() && !pump.isDone()) {
                // The continuous pump owns sampling while active; avoid duplicate OES blits.
                state.coalescedNotifications.incrementAndGet();
                return;
            }
            if (closed || sessionId == 0L
                    || !state.framePending.compareAndSet(false, true)) {
                state.coalescedNotifications.incrementAndGet();
                return;
            }
            executor.submit(new Runnable() {
                @Override public void run() {
                    try {
                        if (closed || sessionId == 0L) return;
                        int updateStatus = NativeGraphics.nativeUpdateVideoSourceIfChanged(
                                sessionId, sourceId, state.surfaceTexture);
                        if (updateStatus <= 0) {
                            state.frameUpdateFailures.incrementAndGet();
                            return;
                        }
                        state.frameUpdates.incrementAndGet();
                        boolean converted = updateStatus == 2;
                        if (converted) state.frameConversions.incrementAndGet();
                        boolean newFrame = state.recordFrameTimestamp();
                        if (converted && newFrame) {
                            state.frameSequence.incrementAndGet();
                            captureLoopCacheIfNeeded(state);
                        }
                        // Conversion updates the ordinary RGBA texture only. The
                        // Consumer is notified on the main looper to submit its full
                        // scene, preserving all other compositor layers and effects.
                        if (converted && newFrame && frameListener != null && frameHandler != null) {
                            try {
                                frameHandler.getClass().getMethod("post", Runnable.class)
                                        .invoke(frameHandler, frameListener);
                            } catch (Throwable ignored) {}
                        }
                    } finally {
                        state.framePending.set(false);
                    }
                }
            });
        }

        /**
         * Starts the primary continuous frame pump. SurfaceTexture callbacks remain
         * useful low-latency hints, but playback no longer depends on their delivery.
         * All updateTexImage/GLES work stays serialized on this renderer executor.
         */
        /** Backward-compatible pump entry point for diagnostics that do not monitor MediaPlayer loops. */
        public synchronized boolean startVideoFramePump(final long sourceId,
                final Runnable frameListener, final Object frameHandler) {
            return startVideoFramePump(sourceId, frameListener, frameHandler, null);
        }

        public synchronized boolean startVideoFramePump(final long sourceId,
                final Runnable frameListener, final Object frameHandler,
                final Runnable loopBoundaryMonitor) {
            if (sourceId == 0L || closed || sessionId == 0L) return false;
            final VideoSourceState state;
            synchronized (videoSurfaceTextures) {
                state = videoSurfaceTextures.get(Long.valueOf(sourceId));
            }
            if (state == null) return false;
            state.framePumpListener = frameListener;
            state.framePumpHandler = frameHandler;
            state.loopBoundaryMonitor = loopBoundaryMonitor;
            ScheduledFuture<?> existing = state.framePumpFuture;
            if (existing != null && !existing.isCancelled() && !existing.isDone()) return true;
            state.framePumpGeneration.incrementAndGet();
            try {
                state.framePumpFuture = executor.scheduleWithFixedDelay(new Runnable() {
                    @Override public void run() {
                        try {
                            if (closed || sessionId == 0L) return;
                            Runnable monitor = state.loopBoundaryMonitor;
                            if (monitor != null) { try { monitor.run(); } catch (Throwable ignored) {} }
                            int updateStatus = NativeGraphics.nativeUpdateVideoSourceIfChanged(
                                    sessionId, sourceId, state.surfaceTexture);
                            if (updateStatus <= 0) {
                                state.frameUpdateFailures.incrementAndGet();
                                return;
                            }
                            state.frameUpdates.incrementAndGet();
                            boolean converted = updateStatus == 2;
                            if (converted) state.frameConversions.incrementAndGet();
                            boolean newFrame = state.recordFrameTimestamp();
                            if (converted && newFrame) {
                                state.frameSequence.incrementAndGet();
                                captureLoopCacheIfNeeded(state);
                            }
                            if (!converted || !newFrame) return;
                            Runnable listener = state.framePumpListener;
                            Object handler = state.framePumpHandler;
                            if (listener != null && handler != null) {
                                try {
                                    handler.getClass().getMethod("post", Runnable.class)
                                            .invoke(handler, listener);
                                } catch (Throwable ignored) {}
                            }
                        } catch (Throwable failure) {
                            // A single transient update failure must not cancel the periodic task.
                            state.frameUpdateFailures.incrementAndGet();
                        }
                    }
                }, 0L, VIDEO_FRAME_PUMP_INTERVAL_MS, TimeUnit.MILLISECONDS);
                return true;
            } catch (RuntimeException rejected) {
                state.framePumpFuture = null;
                state.framePumpListener = null;
                state.framePumpHandler = null;
                state.loopBoundaryMonitor = null;
                return false;
            }
        }

        /** Stops periodic sampling before a video source or renderer is released. */
        public synchronized void stopVideoFramePump(long sourceId) {
            VideoSourceState state;
            synchronized (videoSurfaceTextures) {
                state = videoSurfaceTextures.get(Long.valueOf(sourceId));
            }
            if (state == null) return;
            state.framePumpGeneration.incrementAndGet();
            ScheduledFuture<?> future = state.framePumpFuture;
            state.framePumpFuture = null;
            state.framePumpListener = null;
            state.framePumpHandler = null;
            state.loopBoundaryMonitor = null;
            if (future != null) future.cancel(false);
        }

        /** Restores the cached first frame only when no newly decoded loop frame has arrived. */
        public synchronized void notifyVideoLoopBoundary(final long sourceId) {
            if (sourceId == 0L || closed || sessionId == 0L) return;
            final VideoSourceState state;
            synchronized (videoSurfaceTextures) {
                state = videoSurfaceTextures.get(Long.valueOf(sourceId));
            }
            if (state == null) return;
            final long frameSequenceAtBoundary = state.frameSequence.get();
            final long pumpGenerationAtBoundary = state.framePumpGeneration.get();
            executor.submit(new Runnable() {
                @Override public void run() {
                    if (closed || sessionId == 0L
                            || state.framePumpGeneration.get() != pumpGenerationAtBoundary
                            || state.framePumpFuture == null || state.framePumpFuture.isCancelled()) return;
                    state.mediaPlayerLoopBoundaries.incrementAndGet();
                    if (state.frameSequence.get() > frameSequenceAtBoundary) return;
                    if (state.loopCacheTextureId == 0L || !state.loopCacheReady.get()) {
                        state.loopCacheFailures.incrementAndGet();
                        return;
                    }
                    if (!copyVideoTextureToRenderTarget(state.loopCacheTextureId, state.outputTextureId)) {
                        state.loopCacheFailures.incrementAndGet();
                        return;
                    }
                    state.loopCacheRestores.incrementAndGet();
                    Runnable listener = state.framePumpListener;
                    Object handler = state.framePumpHandler;
                    if (listener != null && handler != null) {
                        try { handler.getClass().getMethod("post", Runnable.class).invoke(handler, listener); }
                        catch (Throwable ignored) {}
                    }
                }
            });
        }

        /** Deletes the private OES source and its Engine-owned RGBA conversion target. */
        public synchronized Future<Boolean> deleteVideoSource(final long sourceId) {
            if (sourceId == 0L) throw new IllegalArgumentException("Video source handle must not be zero");
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    if (sessionId == 0L) return Boolean.FALSE;
                    VideoSourceState state;
                    synchronized (videoSurfaceTextures) {
                        state = videoSurfaceTextures.get(Long.valueOf(sourceId));
                    }
                    if (state == null) return Boolean.FALSE;
                    state.framePumpGeneration.incrementAndGet();
                    ScheduledFuture<?> pump = state.framePumpFuture;
                    state.framePumpFuture = null;
                    state.framePumpListener = null;
                    state.framePumpHandler = null;
                    state.loopBoundaryMonitor = null;
                    if (pump != null) pump.cancel(false);
                    try { state.surfaceTexture.getClass().getMethod("release").invoke(state.surfaceTexture); }
                    catch (Throwable ignored) {}
                    if (!NativeGraphics.nativeDeleteVideoSource(sessionId, sourceId)) return Boolean.FALSE;
                    boolean cacheDeleted = state.loopCacheTextureId == 0L || NativeGraphics.nativeDeleteTexture(sessionId, state.loopCacheTextureId);
                    synchronized (videoSurfaceTextures) {
                        videoSurfaceTextures.remove(Long.valueOf(sourceId));
                    }
                    return Boolean.valueOf(cacheDeleted);
                }
            });
        }

        /** Creates an independently owned GPU texture and returns its opaque handle. */
        public synchronized Future<Long> createTexture() {
            return executor.submit(new Callable<Long>() {
                @Override public Long call() { return Long.valueOf(sessionId == 0L ? 0L : NativeGraphics.nativeCreateTexture(sessionId)); }
            });
        }

        /** Creates several independently owned GPU textures in one render-thread task. */
        public synchronized Future<long[]> createTextures(final int count) {
            if (count <= 0 || count > 16) {
                throw new IllegalArgumentException("Texture batch count must be 1..16");
            }
            return executor.submit(new Callable<long[]>() {
                @Override public long[] call() {
                    return sessionId == 0L ? null : NativeGraphics.nativeCreateTextures(sessionId, count);
                }
            });
        }

        /** Uploads RGBA8 pixels to one independent texture handle. */
        /** Sets per-texture min/mag filters (0 nearest, 1 linear) and wrap modes (0 clamp, 1 repeat, 2 mirrored repeat). */
        public synchronized Future<Boolean> setTextureSampling(final long textureId, final int minFilter,
                final int magFilter, final int wrapS, final int wrapT) {
            if (textureId == 0L) {
                throw new IllegalArgumentException("Texture handle must not be zero");
            }
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L && NativeGraphics.nativeSetTextureSampling(
                            sessionId, textureId, minFilter, magFilter, wrapS, wrapT));
                }
            });
        }

        public synchronized Future<Boolean> uploadTexture(final long textureId, final ByteBuffer pixels, final int width, final int height) {
            if (pixels == null || !pixels.isDirect() || textureId == 0L || width <= 0 || height <= 0 || width > 8192 || height > 8192) throw new IllegalArgumentException("Invalid independent texture upload arguments");
            final long required = (long) width * (long) height * 4L;
            if (required > 64L * 1024L * 1024L || pixels.remaining() < required) throw new IllegalArgumentException("Texture ByteBuffer too small or exceeds 64 MiB");
            ByteBuffer source = pixels.slice(); source.limit((int) required);
            final ByteBuffer owned = ByteBuffer.allocateDirect((int) required); owned.put(source); owned.flip();
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() { return Boolean.valueOf(sessionId != 0L && NativeGraphics.nativeUploadTexture(sessionId, textureId, owned, width, height)); }
            });
        }

        public synchronized Future<Boolean> uploadTextureFormat(final long textureId, final ByteBuffer pixels, final int width, final int height, final int format) {
            if (pixels == null || !pixels.isDirect() || textureId == 0L || width <= 0 || height <= 0 || width > 8192 || height > 8192 || (format < PIXEL_FORMAT_RGBA8 || format > PIXEL_FORMAT_RG8)) throw new IllegalArgumentException("Invalid independent texture upload arguments or format");
            final int bpp = format == PIXEL_FORMAT_RGBA8 ? 4 : format == PIXEL_FORMAT_RGB8 ? 3 : format == PIXEL_FORMAT_RG8 ? 2 : 1;
            final long required = (long) width * (long) height * bpp;
            if (required > 64L * 1024L * 1024L || pixels.remaining() < required) throw new IllegalArgumentException("Texture ByteBuffer too small or exceeds 64 MiB");
            ByteBuffer source = pixels.slice(); source.limit((int) required);
            final ByteBuffer owned = ByteBuffer.allocateDirect((int) required); owned.put(source); owned.flip();
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() { return Boolean.valueOf(sessionId != 0L && NativeGraphics.nativeUploadTextureFormat(sessionId, textureId, owned, width, height, format)); }
            });
        }

        public synchronized Future<Boolean> drawTexture(final long textureId) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() { return Boolean.valueOf(sessionId != 0L && textureId != 0L && NativeGraphics.nativeDrawTexture(sessionId, textureId)); }
            });
        }

        /** Queues a native separable Gaussian blur on the render thread. */
        public synchronized Future<Boolean> blurTexture(final long textureId, final int radius) {
            if (textureId == 0L || radius < 1 || radius > 24) {
                throw new IllegalArgumentException("Invalid texture handle or Gaussian blur radius");
            }
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L
                            && NativeGraphics.textureBlur(sessionId, textureId, radius));
                }
            });
        }

        /**
         * Queues a bounded built-in Effects chain. passTypes contains 0=normal,
         * 1=tint, 2=gaussian blur, 3=color adjust; parameters contains four floats per pass.
         * Color Adjust consumes brightness, contrast, saturation; the fourth slot is reserved.
         */
        public synchronized Future<Boolean> executeEffects(final long sourceTexture,
                final long outputTarget, int[] passTypes, float[] parameters) {
            if (!isValidEffectsRequest(sourceTexture, outputTarget, passTypes, parameters)) {
                throw new IllegalArgumentException("Invalid built-in Effects chain");
            }
            final int[] ownedTypes = passTypes.clone();
            final float[] ownedParameters = parameters.clone();
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(sessionId != 0L
                            && NativeGraphics.nativeExecuteEffects(sessionId,
                                    sourceTexture, outputTarget, ownedTypes, ownedParameters));
                }
            });
        }

        /**
         * Registers a trusted local GLSL descriptor. Every metadata array is
         * copied before the operation is queued; float values use four slots per parameter.
         */
        public synchronized Future<Long> registerCustomShader(
                final String shaderId, final int revision,
                final String gles2FragmentSource, final String gles3FragmentSource,
                String[] parameterNames, int[] parameterTypes,
                float[] defaultValues, float[] minimumValues, float[] maximumValues,
                int[] integerDefaults, int[] integerMinimums, int[] integerMaximums,
                int[] parameterFlags) {
            if (!isValidCustomShaderDescriptorRequest(shaderId, revision,
                    gles2FragmentSource, gles3FragmentSource, parameterNames,
                    parameterTypes, defaultValues, minimumValues, maximumValues,
                    integerDefaults, integerMinimums, integerMaximums, parameterFlags)) {
                throw new IllegalArgumentException("Invalid custom shader descriptor metadata");
            }
            final String[] ownedNames = parameterNames.clone();
            final int[] ownedTypes = parameterTypes.clone();
            final float[] ownedDefaults = defaultValues.clone();
            final float[] ownedMinimums = minimumValues.clone();
            final float[] ownedMaximums = maximumValues.clone();
            final int[] ownedIntegerDefaults = integerDefaults.clone();
            final int[] ownedIntegerMinimums = integerMinimums.clone();
            final int[] ownedIntegerMaximums = integerMaximums.clone();
            final int[] ownedFlags = parameterFlags.clone();
            return executor.submit(new Callable<Long>() {
                @Override public Long call() {
                    if (closed || sessionId == 0L) return Long.valueOf(0L);
                    return Long.valueOf(NativeGraphics.nativeRegisterCustomShader(
                            sessionId, shaderId, revision, gles2FragmentSource,
                            gles3FragmentSource, ownedNames, ownedTypes, ownedDefaults,
                            ownedMinimums, ownedMaximums, ownedIntegerDefaults,
                            ownedIntegerMinimums, ownedIntegerMaximums, ownedFlags));
                }
            });
        }

        /** Checks the exact session-scoped descriptor ID and revision. */
        public synchronized Future<Boolean> hasCustomShader(
                final long shaderId, final int revision) {
            if (shaderId == 0L || revision <= 0) {
                throw new IllegalArgumentException("Invalid custom shader ID or revision");
            }
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(!closed && sessionId != 0L
                            && NativeGraphics.nativeHasCustomShader(sessionId, shaderId, revision));
                }
            });
        }

        /** Unregisters a descriptor and releases its cached GLES programs. */
        public synchronized Future<Boolean> unregisterCustomShader(final long shaderId) {
            if (shaderId == 0L) throw new IllegalArgumentException("Custom shader ID must not be zero");
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(!closed && sessionId != 0L
                            && NativeGraphics.nativeUnregisterCustomShader(sessionId, shaderId));
                }
            });
        }

        /**
         * Executes one custom pass into a caller-owned same-size RGBA8 Render Target.
         * Null snapshot arrays select descriptor defaults. Supplied arrays are copied
         * synchronously before render-thread execution.
         */
        public synchronized Future<Boolean> executeCustomShader(
                final long sourceTexture, final long outputTarget,
                final long shaderId, final int revision,
                int[] parameterTypes, float[] floatValues, int[] integerValues) {
            if (sourceTexture == 0L || outputTarget == 0L
                    || sourceTexture == outputTarget || shaderId == 0L || revision <= 0
                    || !isValidCustomShaderSnapshot(parameterTypes, floatValues, integerValues)) {
                throw new IllegalArgumentException("Invalid custom shader execution or parameter snapshot");
            }
            final int[] ownedTypes = parameterTypes == null ? null : parameterTypes.clone();
            final float[] ownedFloats = floatValues == null ? null : floatValues.clone();
            final int[] ownedIntegers = integerValues == null ? null : integerValues.clone();
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() {
                    return Boolean.valueOf(!closed && sessionId != 0L
                            && NativeGraphics.nativeExecuteCustomShader(sessionId,
                                    sourceTexture, outputTarget, shaderId, revision,
                                    ownedTypes, ownedFloats, ownedIntegers));
                }
            });
        }

        public synchronized Future<Boolean> deleteTexture(final long textureId) {
            return executor.submit(new Callable<Boolean>() {
                @Override public Boolean call() { return Boolean.valueOf(sessionId != 0L && textureId != 0L && NativeGraphics.nativeDeleteTexture(sessionId, textureId)); }
            });
        }

        public synchronized Future<Integer> getTextureCount() {
            return executor.submit(new Callable<Integer>() {
                @Override public Integer call() { return Integer.valueOf(sessionId == 0L ? 0 : NativeGraphics.nativeTextureCount(sessionId)); }
            });
        }

        /** Global count remains readable after detach for teardown diagnostics. */
        public synchronized Future<Long> getLiveTextureCount() {
            return executor.submit(new Callable<Long>() {
                @Override public Long call() { return Long.valueOf(NativeGraphics.nativeGetLiveTextureCount()); }
            });
        }

        public synchronized Future<String> getTextureResourceStats(final long textureId) {
            return executor.submit(new Callable<String>() {
                @Override public String call() { return sessionId == 0L ? "unavailable" : NativeGraphics.nativeTextureResourceStats(sessionId, textureId); }
            });
        }
        /** Queues a read-only snapshot of this session's GPU texture reuse counters. */
        public synchronized Future<String> getTextureStats() {
            return executor.submit(new Callable<String>() {
                @Override
                public String call() {
                    return sessionId == 0L ? "unavailable"
                            : NativeGraphics.nativeGetTextureStats(sessionId);
                }
            });
        }

        /** Generates a Java-side checkerboard and uploads it through direct ByteBuffer JNI. */
        public synchronized Future<Boolean> renderTestBuffer() {
            final int width = 128;
            final int height = 128;
            ByteBuffer pixels = ByteBuffer.allocateDirect(width * height * 4);
            for (int y = 0; y < height; y++) {
                for (int x = 0; x < width; x++) {
                    boolean bright = (((x / 16) + (y / 16)) & 1) == 0;
                    pixels.put((byte) (bright ? 20 : 235));
                    pixels.put((byte) (bright ? 190 : 55));
                    pixels.put((byte) (bright ? 220 : 90));
                    pixels.put((byte) 255);
                }
            }
            pixels.flip();
            return renderRgba(pixels, width, height);
        }

        /** Returns the native lifecycle state without leaving the renderer queue. */
        public synchronized Future<Integer> getSessionState() {
            return executor.submit(new Callable<Integer>() {
                @Override public Integer call() {
                    return Integer.valueOf(sessionId == 0L
                            ? SESSION_UNKNOWN : NativeGraphics.nativeGetSessionState(sessionId));
                }
            });
        }

        /** Returns the GL context strings captured during session initialization. */
        public synchronized Future<String> getGlesContextInfo() {
            return executor.submit(new Callable<String>() {
                @Override public String call() {
                    return sessionId == 0L ? "unavailable"
                            : NativeGraphics.nativeGetGlesContextInfo(sessionId);
                }
            });
        }

        /**
         * Recreates a lost EGL session against the still-valid Android Surface.
         * All old GPU handles become invalid; callers must recreate and re-upload them.
         */
        public synchronized Future<Long> recoverSurface(final Object surface) {
            return executor.submit(new Callable<Long>() {
                @Override public Long call() {
                    if (closed || surface == null || sessionId == 0L) return Long.valueOf(0L);
                    int state = NativeGraphics.nativeGetSessionState(sessionId);
                    if (state != SESSION_SURFACE_LOST && state != SESSION_CONTEXT_LOST) {
                        return Long.valueOf(0L);
                    }
                    if (!NativeGraphics.detachSurface(sessionId)) return Long.valueOf(0L);
                    sessionId = 0L;
                    sessionId = NativeGraphics.attachSurface(surface);
                    return Long.valueOf(sessionId);
                }
            });
        }

        /**
         * Detaches the EGL session. Repeated calls succeed when this renderer is
         * already detached; no native detach is issued for an empty session.
         */
        public synchronized Future<Boolean> detachSurface() {
            return executor.submit(new Callable<Boolean>() {
                @Override
                public Boolean call() {
                    if (sessionId == 0L) return Boolean.TRUE;
                    boolean detached = NativeGraphics.detachSurface(sessionId);
                    if (detached) sessionId = 0L;
                    return Boolean.valueOf(detached);
                }
            });
        }

        /**
         * Queues cleanup after already-submitted work and shuts down the thread.
         * This method is non-blocking; wait for prior operation Futures if the
         * caller needs to observe their results before closing.
         */
        @Override
        public synchronized void close() {
            if (closed) return;
            closed = true;
            synchronized (videoSurfaceTextures) {
                for (VideoSourceState state : videoSurfaceTextures.values()) {
                    ScheduledFuture<?> pump = state.framePumpFuture;
                    state.framePumpFuture = null;
                    state.framePumpListener = null;
                    state.framePumpHandler = null;
                    if (pump != null) pump.cancel(false);
                }
            }
            executor.execute(new Runnable() {
                @Override
                public void run() {
                    synchronized (videoSurfaceTextures) {
                        for (VideoSourceState state : videoSurfaceTextures.values()) {
                            try {
                                state.surfaceTexture.getClass().getMethod("release")
                                        .invoke(state.surfaceTexture);
                            } catch (Throwable ignored) {}
                        }
                        videoSurfaceTextures.clear();
                    }
                    if (sessionId != 0L) {
                        NativeGraphics.detachSurface(sessionId);
                        sessionId = 0L;
                    }
                }
            });
            executor.shutdown();
        }
    }

    static boolean isValidCustomShaderDescriptorRequest(
            String shaderId, int revision, String gles2Source, String gles3Source,
            String[] names, int[] types, float[] defaults, float[] minimums,
            float[] maximums, int[] integerDefaults, int[] integerMinimums,
            int[] integerMaximums, int[] flags) {
        if (shaderId == null || !shaderId.startsWith("custom.") || shaderId.length() < 3
                || shaderId.length() > 96 || revision <= 0
                || gles2Source == null || gles3Source == null
                || gles2Source.length() == 0 || gles3Source.length() == 0
                || gles2Source.length() > 32768 || gles3Source.length() > 32768
                || gles2Source.indexOf('\0') >= 0 || gles3Source.indexOf('\0') >= 0
                || names == null || types == null || defaults == null
                || minimums == null || maximums == null || integerDefaults == null
                || integerMinimums == null || integerMaximums == null || flags == null
                || names.length > 16 || types.length != names.length
                || defaults.length != names.length * 4
                || minimums.length != names.length * 4 || maximums.length != names.length * 4
                || integerDefaults.length != names.length
                || integerMinimums.length != names.length
                || integerMaximums.length != names.length || flags.length != names.length) {
            return false;
        }
        int idSegments = 1;
        boolean idSegmentEmpty = false;
        for (int i = 0; i < shaderId.length(); i++) {
            char c = shaderId.charAt(i);
            if (c == '.') {
                if (idSegmentEmpty) return false;
                idSegments++;
                idSegmentEmpty = true;
            } else {
                if (!(c >= 'a' && c <= 'z') && !(c >= '0' && c <= '9')
                        && c != '_' && c != '-') return false;
                idSegmentEmpty = false;
            }
        }
        if (idSegmentEmpty || idSegments < 3) return false;
        for (int i = 0; i < names.length; i++) {
            String name = names[i];
            if (name == null || name.length() == 0 || name.length() > 32
                    || types[i] < CUSTOM_PARAMETER_FLOAT || types[i] > CUSTOM_PARAMETER_VEC4
                    || (flags[i] & ~15) != 0) return false;
            for (int j = 0; j < name.length(); j++) {
                char c = name.charAt(j);
                if (!(c >= 'a' && c <= 'z') && !(c >= '0' && c <= '9') && c != '_') return false;
            }
            for (int j = 0; j < i; j++) if (name.equals(names[j])) return false;
        }
        return true;
    }

    static boolean isValidCustomShaderSnapshot(
            int[] types, float[] floatValues, int[] integerValues) {
        if (types == null && floatValues == null && integerValues == null) return true;
        if (types == null || floatValues == null || integerValues == null
                || types.length > 16 || floatValues.length != types.length * 4
                || integerValues.length != types.length) return false;
        for (int i = 0; i < types.length; i++) {
            if (types[i] < CUSTOM_PARAMETER_FLOAT || types[i] > CUSTOM_PARAMETER_VEC4) return false;
            for (int component = 0; component < 4; component++) {
                if (!isFinite(floatValues[i * 4 + component])) return false;
            }
        }
        return true;
    }

    private static boolean isFinite(float value) {
        return !Float.isNaN(value) && !Float.isInfinite(value);
    }

    static boolean isValidEffectsRequest(long sourceTexture, long outputTarget,
            int[] passTypes, float[] parameters) {
        if (sourceTexture == 0L || outputTarget == 0L || sourceTexture == outputTarget
                || passTypes == null || passTypes.length < 1 || passTypes.length > 8
                || parameters == null || parameters.length != passTypes.length * 4) {
            return false;
        }
        for (int i = 0; i < passTypes.length; i++) {
            int type = passTypes[i];
            int offset = i * 4;
            for (int j = 0; j < 4; j++) {
                if (!isFinite(parameters[offset + j])) return false;
            }
            if (type == EFFECT_PASS_TINT) {
                for (int j = 0; j < 4; j++) {
                    if (!isUnit(parameters[offset + j])) return false;
                }
            } else if (type == EFFECT_PASS_GAUSSIAN_BLUR) {
                float radius = parameters[offset];
                if (radius < 1.0f || radius > 24.0f
                        || radius != (float) Math.floor(radius)) return false;
            } else if (type == EFFECT_PASS_COLOR_ADJUST) {
                float brightness = parameters[offset];
                float contrast = parameters[offset + 1];
                float saturation = parameters[offset + 2];
                if (brightness < -1.0f || brightness > 1.0f
                        || contrast < 0.0f || contrast > 2.0f
                        || saturation < 0.0f || saturation > 2.0f) return false;
            } else if (type != EFFECT_PASS_NORMAL) {
                return false;
            }
        }
        return true;
    }

    private static boolean isUnit(float value) {
        return value >= 0.0f && value <= 1.0f
                && !Float.isNaN(value) && !Float.isInfinite(value);
    }

    private static native String nativeGetVersion();
    private static native String nativeGetLastError();
    private static native int nativeGetActiveSessionCount();
    private static native int nativeGetSessionState(long sessionId);
    private static native String nativeGetGlesContextInfo(long sessionId);
    private static native long nativeAttachSurface(Object surface);
    private static native long nativeAttachSurfaceGles2Diagnostic(Object surface);
    private static native boolean nativeRenderTestFrame(
            long sessionId, float red, float green, float blue, float alpha);
    private static native boolean nativeRenderTestTexture(long sessionId);
    private static native boolean nativeRenderRgba(
            long sessionId, ByteBuffer pixels, int width, int height);
    private static native String nativeGetTextureStats(long sessionId);
    private static native long[] nativeCreateVideoSource(long sessionId, int width, int height);
    private static native boolean nativeUpdateVideoSource(long sessionId, long sourceId, Object surfaceTexture);
    private static native int nativeUpdateVideoSourceIfChanged(long sessionId, long sourceId, Object surfaceTexture);
    private static native boolean nativeDeleteVideoSource(long sessionId, long sourceId);
    private static native long nativeCreateTexture(long sessionId);
    private static native long[] nativeCreateTextures(long sessionId, int count);
    private static native long nativeRenderTargetCreate(long sessionId, int width, int height);
    private static native boolean nativeRenderTargetBegin(long sessionId, long targetId, float red, float green, float blue, float alpha);
    private static native boolean nativeRenderTargetEnd(long sessionId);
    private static native boolean nativeUploadTexture(long sessionId, long textureId, ByteBuffer pixels, int width, int height);
    private static native boolean nativeUploadBitmapTexture(long sessionId, long textureId, Object bitmap, int width, int height);
    private static native boolean nativeUploadTextureFormat(long sessionId, long textureId, ByteBuffer pixels, int width, int height, int format);
    private static native boolean nativeSetTextureSampling(long sessionId, long textureId, int minFilter, int magFilter, int wrapS, int wrapT);
    private static native boolean nativeFrameBegin(long sessionId, float red, float green, float blue, float alpha);
    private static native boolean nativeTextureDrawRegion(long sessionId, long textureId, float x, float y, float width, float height, float rotationRadians, float opacity);
    private static native boolean nativeTextureDrawRegionUv(long sessionId, long textureId,
            float x, float y, float width, float height, float rotationRadians, float opacity,
            float u0, float v0, float u1, float v1);
    private static native boolean nativeTextureDrawRegionTint(long sessionId, long textureId,
            float x, float y, float width, float height, float rotationRadians, float opacity,
            float red, float green, float blue, float tintAlpha);
    private static native boolean nativeTextureDrawRegionMask(long sessionId, long textureId, long maskTextureId,
            float x, float y, float width, float height, float rotationRadians, float opacity,
            float u0, float v0, float u1, float v1, int maskMode);
    private static native boolean nativeTextureDrawRegionChannels(long sessionId, long textureId, long maskTextureId,
            int channelMode, int maskChannel, float x, float y, float width, float height,
            float rotationRadians, float opacity, float u0, float v0, float u1, float v1);
    private static native boolean nativeTextureDrawRegionMultiMask(long sessionId, long textureId,
            long mask1Id, long mask2Id, int mask1Channel, int mask2Channel, int combineMode, int channelMode,
            float x, float y, float width, float height, float rotationRadians, float opacity,
            float u0, float v0, float u1, float v1);
    private static native boolean nativeTextureDrawRegionBlend(long sessionId, long textureId, int blendMode,
            float x, float y, float width, float height, float rotationRadians, float opacity);
    private static native boolean nativeTextureDrawRegionPivot(long sessionId, long textureId,
            float x, float y, float width, float height, float rotationRadians, float opacity,
            float pivotX, float pivotY);
    private static native boolean nativeTextureDrawRegionFit(long sessionId, long textureId, float x, float y, float width, float height, float rotationRadians, float opacity, int fitMode);
    private static native boolean nativeFrameEnd(long sessionId);
    private static native boolean nativeRenderScene(long sessionId,
            float clearRed, float clearGreen, float clearBlue, float clearAlpha,
            long[] textureIds, float[] layerData, int[] fitModes);
    private static native boolean nativeDrawTexture(long sessionId, long textureId);
    private static native boolean nativeBlurTexture(long sessionId, long textureId, int radius);
    private static native boolean nativeExecuteEffects(long sessionId, long sourceTexture, long outputTarget, int[] passTypes, float[] parameters);
    private static native long nativeRegisterCustomShader(long sessionId, String shaderId,
            int revision, String gles2Source, String gles3Source, String[] names,
            int[] types, float[] defaults, float[] minimums, float[] maximums,
            int[] integerDefaults, int[] integerMinimums, int[] integerMaximums, int[] flags);
    private static native boolean nativeHasCustomShader(long sessionId, long shaderId, int revision);
    private static native boolean nativeUnregisterCustomShader(long sessionId, long shaderId);
    private static native boolean nativeExecuteCustomShader(long sessionId, long sourceTexture,
            long outputTarget, long shaderId, int revision, int[] types,
            float[] floatValues, int[] integerValues);
    private static native boolean nativeDeleteTexture(long sessionId, long textureId);
    private static native int nativeTextureCount(long sessionId);
    private static native long nativeGetLiveTextureCount();
    private static native String nativeTextureResourceStats(long sessionId, long textureId);
    private static native boolean nativeDetachSurface(long sessionId);
}
