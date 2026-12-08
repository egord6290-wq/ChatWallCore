#include <jni.h>
#include "wlc_graphics_android.h"
#include "wlc_graphics_internal.h"

#include <android/native_window.h>
#include <android/native_window_jni.h>
#include <android/log.h>

#include <cstdint>

namespace {
constexpr uint64_t kMaxTextureBytes = 64ULL * 1024ULL * 1024ULL;
#define WLC_LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "ChatWallNative", __VA_ARGS__)
}

extern "C" JNIEXPORT jint JNICALL
Java_com_chatwallcore_NativeGraphics_nativeGetActiveSessionCount(
        JNIEnv* /* env */, jclass /* clazz */) {
    return static_cast<jint>(wlc_graphics_active_session_count());
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_chatwallcore_NativeGraphics_nativeGetLastError(
        JNIEnv* env, jclass /* clazz */) {
    char message[512] = {};
    wlc_graphics_internal_get_last_error(message, sizeof(message));
    return env->NewStringUTF(message);
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_chatwallcore_NativeGraphics_nativeGetVersion(
        JNIEnv* env, jclass /* clazz */) {
    return env->NewStringUTF(wlc_graphics_version());
}

extern "C" JNIEXPORT jlong JNICALL
Java_com_chatwallcore_NativeGraphics_nativeAttachSurface(
        JNIEnv* env, jclass /* clazz */, jobject surfaceObject) {
    if (surfaceObject == nullptr) {
        WLC_LOGE("attachSurface received null Surface");
        return 0;
    }

    ANativeWindow* window = ANativeWindow_fromSurface(env, surfaceObject);
    if (window == nullptr) {
        WLC_LOGE("ANativeWindow_fromSurface failed");
        wlc_graphics_internal_set_last_error("ANativeWindow_fromSurface failed");
        return 0;
    }

    const WlcSessionId id = wlc_graphics_attach_window(window);
    ANativeWindow_release(window);
    return static_cast<jlong>(id);
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeRenderTestFrame(
        JNIEnv* /* env */, jclass /* clazz */, jlong id,
        jfloat red, jfloat green, jfloat blue, jfloat alpha) {
    return wlc_graphics_render_clear(
            static_cast<WlcSessionId>(id), red, green, blue, alpha)
            ? JNI_TRUE : JNI_FALSE;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeRenderTestTexture(
        JNIEnv* /* env */, jclass /* clazz */, jlong id) {
    return wlc_graphics_render_test_texture(static_cast<WlcSessionId>(id))
            ? JNI_TRUE : JNI_FALSE;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeRenderRgba(
        JNIEnv* env, jclass /* clazz */, jlong id, jobject buffer,
        jint width, jint height) {
    if (buffer == nullptr || width <= 0 || height <= 0
            || width > 8192 || height > 8192) {
        wlc_graphics_internal_set_last_error("Invalid direct RGBA buffer or dimensions");
        return JNI_FALSE;
    }
    const uint64_t required = static_cast<uint64_t>(width)
            * static_cast<uint64_t>(height) * 4U;
    if (required > 64U * 1024U * 1024U) {
        wlc_graphics_internal_set_last_error("RGBA buffer exceeds the 64 MiB upload limit");
        return JNI_FALSE;
    }
    const jlong capacity = env->GetDirectBufferCapacity(buffer);
    if (capacity < 0 || static_cast<uint64_t>(capacity) < required) {
        wlc_graphics_internal_set_last_error("RGBA upload requires a direct ByteBuffer with sufficient capacity");
        return JNI_FALSE;
    }
    auto* pixels = static_cast<const uint8_t*>(env->GetDirectBufferAddress(buffer));
    if (pixels == nullptr) {
        wlc_graphics_internal_set_last_error("Unable to access direct RGBA ByteBuffer memory");
        return JNI_FALSE;
    }
    return wlc_graphics_render_rgba(static_cast<WlcSessionId>(id), pixels,
            static_cast<uint32_t>(width), static_cast<uint32_t>(height))
            ? JNI_TRUE : JNI_FALSE;
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_chatwallcore_NativeGraphics_nativeGetTextureStats(
        JNIEnv* env, jclass /* clazz */, jlong id) {
    char stats[192] = {};
    if (!wlc_graphics_internal_session_stats(
            static_cast<WlcSessionId>(id), stats, sizeof(stats))) {
        return env->NewStringUTF("unavailable");
    }
    return env->NewStringUTF(stats);
}

extern "C" JNIEXPORT jlong JNICALL
Java_com_chatwallcore_NativeGraphics_nativeCreateTexture(JNIEnv*, jclass, jlong id) {
    return static_cast<jlong>(wlc_graphics_texture_create(static_cast<WlcSessionId>(id)));
}
extern "C" JNIEXPORT jlong JNICALL
Java_com_chatwallcore_NativeGraphics_nativeRenderTargetCreate(JNIEnv*, jclass, jlong id, jint width, jint height) {
    return static_cast<jlong>(wlc_graphics_render_target_create(static_cast<WlcSessionId>(id),
            static_cast<uint32_t>(width), static_cast<uint32_t>(height)));
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeRenderTargetBegin(JNIEnv*, jclass, jlong id, jlong targetId,
        jfloat red, jfloat green, jfloat blue, jfloat alpha) {
    return wlc_graphics_render_target_begin(static_cast<WlcSessionId>(id),
            static_cast<WlcTextureId>(targetId), red, green, blue, alpha) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeRenderTargetEnd(JNIEnv*, jclass, jlong id) {
    return wlc_graphics_render_target_end(static_cast<WlcSessionId>(id)) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeSetTextureSampling(JNIEnv*, jclass, jlong id, jlong handle, jint minFilter, jint magFilter, jint wrapS, jint wrapT) {
    return wlc_graphics_texture_set_sampling(static_cast<WlcSessionId>(id), static_cast<WlcTextureId>(handle), minFilter, magFilter, wrapS, wrapT) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeUploadTexture(JNIEnv* env, jclass, jlong id, jlong handle, jobject buffer, jint width, jint height) {
    if (!buffer || width <= 0 || height <= 0 || width > 8192 || height > 8192) { wlc_graphics_internal_set_last_error("Invalid independent texture upload arguments"); return JNI_FALSE; }
    const uint64_t required = static_cast<uint64_t>(width) * static_cast<uint64_t>(height) * 4ULL;
    if (required > kMaxTextureBytes) { wlc_graphics_internal_set_last_error("Independent texture upload exceeds 64 MiB"); return JNI_FALSE; }
    const jlong capacity = env->GetDirectBufferCapacity(buffer);
    if (capacity < 0 || static_cast<uint64_t>(capacity) < required) { wlc_graphics_internal_set_last_error("Independent texture upload requires a sufficiently large direct ByteBuffer"); return JNI_FALSE; }
    const auto* pixels = static_cast<const uint8_t*>(env->GetDirectBufferAddress(buffer));
    if (!pixels) { wlc_graphics_internal_set_last_error("Unable to access independent texture ByteBuffer"); return JNI_FALSE; }
    return wlc_graphics_texture_upload(static_cast<WlcSessionId>(id), static_cast<WlcTextureId>(handle), pixels, static_cast<uint32_t>(width), static_cast<uint32_t>(height)) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeUploadTextureFormat(JNIEnv* env, jclass, jlong id, jlong handle, jobject buffer, jint width, jint height, jint format) {
    if (!buffer || width <= 0 || height <= 0 || width > 8192 || height > 8192 || format < WLC_PIXEL_FORMAT_RGBA8 || format > WLC_PIXEL_FORMAT_RG8) { wlc_graphics_internal_set_last_error("Invalid independent texture upload arguments or format"); return JNI_FALSE; }
    const uint64_t bpp = format == WLC_PIXEL_FORMAT_RGBA8 ? 4ULL : format == WLC_PIXEL_FORMAT_RGB8 ? 3ULL : format == WLC_PIXEL_FORMAT_RG8 ? 2ULL : 1ULL;
    const uint64_t required = static_cast<uint64_t>(width) * static_cast<uint64_t>(height) * bpp;
    if (required > kMaxTextureBytes) { wlc_graphics_internal_set_last_error("Independent texture upload exceeds 64 MiB"); return JNI_FALSE; }
    const jlong capacity = env->GetDirectBufferCapacity(buffer);
    if (capacity < 0 || static_cast<uint64_t>(capacity) < required) { wlc_graphics_internal_set_last_error("Independent texture upload requires a sufficiently large direct ByteBuffer"); return JNI_FALSE; }
    const auto* pixels = static_cast<const uint8_t*>(env->GetDirectBufferAddress(buffer));
    if (!pixels) { wlc_graphics_internal_set_last_error("Unable to access independent texture ByteBuffer"); return JNI_FALSE; }
    return wlc_graphics_texture_upload_format(static_cast<WlcSessionId>(id), static_cast<WlcTextureId>(handle), pixels, static_cast<uint32_t>(width), static_cast<uint32_t>(height), static_cast<WlcPixelFormat>(format)) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeDrawTexture(JNIEnv*, jclass, jlong id, jlong handle) {
    return wlc_graphics_texture_draw(static_cast<WlcSessionId>(id), static_cast<WlcTextureId>(handle)) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeFrameBegin(JNIEnv*, jclass, jlong id, jfloat red, jfloat green, jfloat blue, jfloat alpha) {
    return wlc_graphics_frame_begin(static_cast<WlcSessionId>(id), red, green, blue, alpha) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeTextureDrawRegion(JNIEnv*, jclass, jlong id, jlong handle, jfloat x, jfloat y, jfloat width, jfloat height, jfloat rotation, jfloat opacity) {
    return wlc_graphics_texture_draw_region(static_cast<WlcSessionId>(id), static_cast<WlcTextureId>(handle), x, y, width, height, rotation, opacity) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeTextureDrawRegionUv(JNIEnv*, jclass, jlong id, jlong handle,
        jfloat x, jfloat y, jfloat width, jfloat height, jfloat rotation, jfloat opacity,
        jfloat u0, jfloat v0, jfloat u1, jfloat v1) {
    return wlc_graphics_texture_draw_region_uv(static_cast<WlcSessionId>(id),
            static_cast<WlcTextureId>(handle), x, y, width, height, rotation, opacity,
            u0, v0, u1, v1) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeTextureDrawRegionTint(JNIEnv*, jclass, jlong id, jlong handle,
        jfloat x, jfloat y, jfloat width, jfloat height, jfloat rotation, jfloat opacity,
        jfloat red, jfloat green, jfloat blue, jfloat tintAlpha) {
    return wlc_graphics_texture_draw_region_tint(static_cast<WlcSessionId>(id),
            static_cast<WlcTextureId>(handle), x, y, width, height, rotation, opacity,
            red, green, blue, tintAlpha) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeTextureDrawRegionMask(JNIEnv*, jclass, jlong id, jlong textureHandle,
        jlong maskHandle, jfloat x, jfloat y, jfloat width, jfloat height,
        jfloat rotation, jfloat opacity, jfloat u0, jfloat v0, jfloat u1, jfloat v1, jint maskMode) {
    return wlc_graphics_texture_draw_region_mask(static_cast<WlcSessionId>(id),
            static_cast<WlcTextureId>(textureHandle), static_cast<WlcTextureId>(maskHandle),
            x, y, width, height, rotation, opacity, u0, v0, u1, v1, static_cast<int>(maskMode)) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeTextureDrawRegionMultiMask(JNIEnv*, jclass, jlong id,
        jlong textureHandle, jlong mask1Handle, jlong mask2Handle, jint mask1Channel, jint mask2Channel,
        jint combineMode, jint channelMode, jfloat x, jfloat y, jfloat width, jfloat height,
        jfloat rotation, jfloat opacity, jfloat u0, jfloat v0, jfloat u1, jfloat v1) {
    return wlc_graphics_texture_draw_region_multi_mask(static_cast<WlcSessionId>(id),
            static_cast<WlcTextureId>(textureHandle), static_cast<WlcTextureId>(mask1Handle),
            static_cast<WlcTextureId>(mask2Handle), mask1Channel, mask2Channel, combineMode,
            channelMode, x, y, width, height, rotation, opacity, u0, v0, u1, v1) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeTextureDrawRegionBlend(JNIEnv*, jclass, jlong id,
        jlong textureHandle, jint blendMode, jfloat x, jfloat y, jfloat width, jfloat height,
        jfloat rotation, jfloat opacity) {
    return wlc_graphics_texture_draw_region_blend(static_cast<WlcSessionId>(id),
            static_cast<WlcTextureId>(textureHandle), static_cast<int32_t>(blendMode),
            x, y, width, height, rotation, opacity) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeTextureDrawRegionChannels(JNIEnv*, jclass, jlong id,
        jlong textureHandle, jlong maskHandle, jint channelMode, jint maskChannel,
        jfloat x, jfloat y, jfloat width, jfloat height, jfloat rotation, jfloat opacity,
        jfloat u0, jfloat v0, jfloat u1, jfloat v1) {
    return wlc_graphics_texture_draw_region_channels(static_cast<WlcSessionId>(id),
            static_cast<WlcTextureId>(textureHandle), static_cast<WlcTextureId>(maskHandle),
            static_cast<int32_t>(channelMode), static_cast<int32_t>(maskChannel),
            x, y, width, height, rotation, opacity, u0, v0, u1, v1) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeTextureDrawRegionPivot(JNIEnv*, jclass, jlong id, jlong textureHandle,
        jfloat x, jfloat y, jfloat width, jfloat height, jfloat rotation, jfloat opacity,
        jfloat pivotX, jfloat pivotY) {
    return wlc_graphics_texture_draw_region_pivot(static_cast<WlcSessionId>(id),
            static_cast<WlcTextureId>(textureHandle), x, y, width, height,
            rotation, opacity, pivotX, pivotY) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeTextureDrawRegionFit(JNIEnv*, jclass, jlong id, jlong handle,
        jfloat x, jfloat y, jfloat width, jfloat height, jfloat rotation, jfloat opacity, jint fitMode) {
    return wlc_graphics_texture_draw_region_fit(static_cast<WlcSessionId>(id),
            static_cast<WlcTextureId>(handle), x, y, width, height, rotation, opacity,
            static_cast<int>(fitMode)) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeFrameEnd(JNIEnv*, jclass, jlong id) {
    return wlc_graphics_frame_end(static_cast<WlcSessionId>(id)) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeBlurTexture(JNIEnv*, jclass, jlong id, jlong handle, jint radius) {
    return wlc_graphics_texture_blur(static_cast<WlcSessionId>(id),
            static_cast<WlcTextureId>(handle), static_cast<int32_t>(radius)) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeDeleteTexture(JNIEnv*, jclass, jlong id, jlong handle) {
    return wlc_graphics_texture_delete(static_cast<WlcSessionId>(id), static_cast<WlcTextureId>(handle)) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jlong JNICALL
Java_com_chatwallcore_NativeGraphics_nativeGetLiveTextureCount(JNIEnv*, jclass) {
    return static_cast<jlong>(wlc_graphics_live_texture_count());
}
extern "C" JNIEXPORT jint JNICALL
Java_com_chatwallcore_NativeGraphics_nativeTextureCount(JNIEnv*, jclass, jlong id) {
    return static_cast<jint>(wlc_graphics_texture_count(static_cast<WlcSessionId>(id)));
}
extern "C" JNIEXPORT jstring JNICALL
Java_com_chatwallcore_NativeGraphics_nativeTextureResourceStats(
        JNIEnv* env, jclass, jlong id, jlong handle) {
    char stats[320] = {};
    if (!wlc_graphics_internal_texture_stats(
            static_cast<WlcSessionId>(id), static_cast<WlcTextureId>(handle),
            stats, sizeof(stats))) {
        return env->NewStringUTF("unavailable");
    }
    return env->NewStringUTF(stats);
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeDetachSurface(
        JNIEnv* /* env */, jclass /* clazz */, jlong id) {
    return wlc_graphics_detach_surface(static_cast<WlcSessionId>(id))
            ? JNI_TRUE : JNI_FALSE;
}