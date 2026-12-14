#include <jni.h>
#include "wlc_graphics_android.h"
#include "wlc_graphics_internal.h"

#include <android/bitmap.h>
#include <android/native_window.h>
#include <android/native_window_jni.h>
#include <android/log.h>

#include <cstdint>
#include <algorithm>
#include <chrono>
#include <cstring>
#include <cmath>
#include <new>
#include <vector>
#include <string>
#include <utility>

namespace {
constexpr uint64_t kMaxTextureBytes = 64ULL * 1024ULL * 1024ULL;
constexpr jsize kMaxCustomParameters = 16;
#define WLC_LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "ChatWallNative", __VA_ARGS__)

struct SurfaceTextureUpdateContext {
    JNIEnv* env = nullptr;
    jobject surfaceTexture = nullptr;
};

bool updateSurfaceTextureFrame(void* userData, float transform[16]) {
    auto* context = static_cast<SurfaceTextureUpdateContext*>(userData);
    if (context == nullptr || context->env == nullptr
            || context->surfaceTexture == nullptr || transform == nullptr) return false;
    JNIEnv* env = context->env;
    jclass textureClass = env->GetObjectClass(context->surfaceTexture);
    if (textureClass == nullptr) return false;
    const jmethodID updateMethod = env->GetMethodID(textureClass, "updateTexImage", "()V");
    const jmethodID matrixMethod = env->GetMethodID(textureClass, "getTransformMatrix", "([F)V");
    if (updateMethod == nullptr || matrixMethod == nullptr || env->ExceptionCheck()) {
        if (env->ExceptionCheck()) env->ExceptionClear();
        env->DeleteLocalRef(textureClass);
        return false;
    }
    jfloatArray matrix = env->NewFloatArray(16);
    if (matrix == nullptr || env->ExceptionCheck()) {
        if (env->ExceptionCheck()) env->ExceptionClear();
        if (matrix != nullptr) env->DeleteLocalRef(matrix);
        env->DeleteLocalRef(textureClass);
        return false;
    }
    env->CallVoidMethod(context->surfaceTexture, updateMethod);
    if (!env->ExceptionCheck()) {
        env->CallVoidMethod(context->surfaceTexture, matrixMethod, matrix);
    }
    bool ok = !env->ExceptionCheck();
    if (ok) {
        env->GetFloatArrayRegion(matrix, 0, 16, transform);
        ok = !env->ExceptionCheck();
    }
    if (env->ExceptionCheck()) env->ExceptionClear();
    env->DeleteLocalRef(matrix);
    env->DeleteLocalRef(textureClass);
    return ok;
}

bool updateSurfaceTextureFrameIfChanged(
        void* userData, int64_t previousTimestampNs,
        float transform[16], int64_t* frameTimestampNs) {
    auto* context = static_cast<SurfaceTextureUpdateContext*>(userData);
    if (context == nullptr || context->env == nullptr
            || context->surfaceTexture == nullptr || transform == nullptr
            || frameTimestampNs == nullptr) return false;
    JNIEnv* env = context->env;
    jclass textureClass = env->GetObjectClass(context->surfaceTexture);
    if (textureClass == nullptr) return false;
    const jmethodID updateMethod = env->GetMethodID(textureClass, "updateTexImage", "()V");
    const jmethodID timestampMethod = env->GetMethodID(textureClass, "getTimestamp", "()J");
    if (updateMethod == nullptr || timestampMethod == nullptr || env->ExceptionCheck()) {
        if (env->ExceptionCheck()) env->ExceptionClear();
        env->DeleteLocalRef(textureClass);
        return false;
    }

    env->CallVoidMethod(context->surfaceTexture, updateMethod);
    if (env->ExceptionCheck()) {
        env->ExceptionClear();
        env->DeleteLocalRef(textureClass);
        return false;
    }
    const jlong timestamp = env->CallLongMethod(context->surfaceTexture, timestampMethod);
    if (env->ExceptionCheck()) {
        env->ExceptionClear();
        env->DeleteLocalRef(textureClass);
        return false;
    }
    const int64_t frameTimestamp = static_cast<int64_t>(timestamp);
    *frameTimestampNs = frameTimestamp;
    if (frameTimestamp > 0 && frameTimestamp == previousTimestampNs) {
        // updateTexImage has latched the current buffer, but it is the same frame.
        // No transform read, Java array allocation, or OES-to-RGBA draw is needed.
        env->DeleteLocalRef(textureClass);
        return true;
    }

    const jmethodID matrixMethod = env->GetMethodID(textureClass, "getTransformMatrix", "([F)V");
    if (matrixMethod == nullptr || env->ExceptionCheck()) {
        if (env->ExceptionCheck()) env->ExceptionClear();
        env->DeleteLocalRef(textureClass);
        return false;
    }
    jfloatArray matrix = env->NewFloatArray(16);
    if (matrix == nullptr || env->ExceptionCheck()) {
        if (env->ExceptionCheck()) env->ExceptionClear();
        if (matrix != nullptr) env->DeleteLocalRef(matrix);
        env->DeleteLocalRef(textureClass);
        return false;
    }
    env->CallVoidMethod(context->surfaceTexture, matrixMethod, matrix);
    bool ok = !env->ExceptionCheck();
    if (ok) {
        env->GetFloatArrayRegion(matrix, 0, 16, transform);
        ok = !env->ExceptionCheck();
    }
    if (env->ExceptionCheck()) env->ExceptionClear();
    env->DeleteLocalRef(matrix);
    env->DeleteLocalRef(textureClass);
    return ok;
}

bool copyJavaString(JNIEnv* env, jstring input, size_t maximumBytes,
                    std::string* output) {
    if (env == nullptr || input == nullptr || output == nullptr) return false;
    const jsize utf16Length = env->GetStringLength(input);
    const jchar* chars = env->GetStringChars(input, nullptr);
    if (chars == nullptr) return false;
    bool containsNul = false;
    for (jsize i = 0; i < utf16Length; ++i) {
        if (chars[i] == 0) { containsNul = true; break; }
    }
    env->ReleaseStringChars(input, chars);
    if (containsNul) return false;
    const jsize utf8Length = env->GetStringUTFLength(input);
    if (utf8Length <= 0 || static_cast<size_t>(utf8Length) > maximumBytes) return false;
    const char* utf8 = env->GetStringUTFChars(input, nullptr);
    if (utf8 == nullptr) return false;
    try {
        output->assign(utf8, static_cast<size_t>(utf8Length));
    } catch (...) {
        env->ReleaseStringUTFChars(input, utf8);
        return false;
    }
    env->ReleaseStringUTFChars(input, utf8);
    return !env->ExceptionCheck();
}
}

extern "C" JNIEXPORT jint JNICALL
Java_com_chatwallcore_NativeGraphics_nativeGetActiveSessionCount(
        JNIEnv* /* env */, jclass /* clazz */) {
    return static_cast<jint>(wlc_graphics_active_session_count());
}

extern "C" JNIEXPORT jint JNICALL
Java_com_chatwallcore_NativeGraphics_nativeGetSessionState(
        JNIEnv* /* env */, jclass /* clazz */, jlong sessionId) {
    return static_cast<jint>(wlc_graphics_internal_session_state(
            static_cast<WlcSessionId>(sessionId)));
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_chatwallcore_NativeGraphics_nativeGetGlesContextInfo(
        JNIEnv* env, jclass /* clazz */, jlong sessionId) {
    char info[3072] = {};
    if (!wlc_graphics_internal_session_gl_info(
            static_cast<WlcSessionId>(sessionId), info, sizeof(info))) {
        return env->NewStringUTF("unavailable");
    }
    return env->NewStringUTF(info);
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


extern "C" JNIEXPORT jlongArray JNICALL
Java_com_chatwallcore_NativeGraphics_nativeCreateVideoSource(
        JNIEnv* env, jclass /* clazz */, jlong sessionId, jint width, jint height) {
    uint32_t externalTextureName = 0;
    WlcTextureId outputTextureId = 0;
    const WlcVideoSourceId sourceId = wlc_graphics_video_source_create(
            static_cast<WlcSessionId>(sessionId),
            static_cast<uint32_t>(width), static_cast<uint32_t>(height),
            &externalTextureName, &outputTextureId);
    if (sourceId == 0 || externalTextureName == 0 || outputTextureId == 0) return nullptr;
    const jlong values[3] = {
        static_cast<jlong>(sourceId),
        static_cast<jlong>(externalTextureName),
        static_cast<jlong>(outputTextureId)
    };
    jlongArray result = env->NewLongArray(3);
    if (result == nullptr) {
        wlc_graphics_video_source_delete(static_cast<WlcSessionId>(sessionId), sourceId);
        return nullptr;
    }
    env->SetLongArrayRegion(result, 0, 3, values);
    if (env->ExceptionCheck()) {
        env->ExceptionClear();
        wlc_graphics_video_source_delete(static_cast<WlcSessionId>(sessionId), sourceId);
        env->DeleteLocalRef(result);
        return nullptr;
    }
    return result;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeUpdateVideoSource(
        JNIEnv* env, jclass /* clazz */, jlong sessionId,
        jlong sourceId, jobject surfaceTexture) {
    if (surfaceTexture == nullptr) return JNI_FALSE;
    SurfaceTextureUpdateContext context{env, surfaceTexture};
    return wlc_graphics_video_source_update(
            static_cast<WlcSessionId>(sessionId),
            static_cast<WlcVideoSourceId>(sourceId),
            updateSurfaceTextureFrame, &context) ? JNI_TRUE : JNI_FALSE;
}

extern "C" JNIEXPORT jint JNICALL
Java_com_chatwallcore_NativeGraphics_nativeUpdateVideoSourceIfChanged(
        JNIEnv* env, jclass /* clazz */, jlong sessionId,
        jlong sourceId, jobject surfaceTexture) {
    if (surfaceTexture == nullptr) return 0;
    SurfaceTextureUpdateContext context{env, surfaceTexture};
    bool frameConverted = false;
    if (!wlc_graphics_internal_video_source_update_if_changed(
            static_cast<WlcSessionId>(sessionId),
            static_cast<WlcVideoSourceId>(sourceId),
            updateSurfaceTextureFrameIfChanged, &context, &frameConverted)) return 0;
    // 0=error, 1=latched duplicate (no blit), 2=new frame converted to RGBA.
    return frameConverted ? 2 : 1;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeDeleteVideoSource(
        JNIEnv* /* env */, jclass /* clazz */, jlong sessionId, jlong sourceId) {
    return wlc_graphics_video_source_delete(
            static_cast<WlcSessionId>(sessionId),
            static_cast<WlcVideoSourceId>(sourceId)) ? JNI_TRUE : JNI_FALSE;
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

extern "C" WlcSessionId wlc_graphics_attach_window_gles2_diagnostic(
        ANativeWindow* window);

extern "C" JNIEXPORT jlong JNICALL
Java_com_chatwallcore_NativeGraphics_nativeAttachSurfaceGles2Diagnostic(
        JNIEnv* env, jclass /* clazz */, jobject surfaceObject) {
    if (surfaceObject == nullptr) {
        WLC_LOGE("GLES2 diagnostic attach received null Surface");
        return 0;
    }
    ANativeWindow* window = ANativeWindow_fromSurface(env, surfaceObject);
    if (window == nullptr) {
        WLC_LOGE("ANativeWindow_fromSurface failed for GLES2 diagnostic");
        wlc_graphics_internal_set_last_error("ANativeWindow_fromSurface failed for GLES2 diagnostic");
        return 0;
    }
    const WlcSessionId id = wlc_graphics_attach_window_gles2_diagnostic(window);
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
    char stats[768] = {};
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
extern "C" JNIEXPORT jlongArray JNICALL
Java_com_chatwallcore_NativeGraphics_nativeCreateTextures(
        JNIEnv* env, jclass, jlong id, jint count) {
    if (count <= 0 || count > 16) {
        wlc_graphics_internal_set_last_error("Texture batch count must be 1..16");
        return nullptr;
    }
    jlongArray result = env->NewLongArray(count);
    if (result == nullptr) return nullptr;
    WlcTextureId handles[16] = {};
    if (!wlc_graphics_texture_create_batch(
            static_cast<WlcSessionId>(id), static_cast<uint32_t>(count), handles)) {
        return nullptr;
    }
    jlong values[16] = {};
    for (jint i = 0; i < count; ++i) values[i] = static_cast<jlong>(handles[i]);
    env->SetLongArrayRegion(result, 0, count, values);
    if (env->ExceptionCheck()) {
        for (jint i = 0; i < count; ++i) {
            if (handles[i] != 0) wlc_graphics_texture_delete(
                    static_cast<WlcSessionId>(id), handles[i]);
        }
        return nullptr;
    }
    return result;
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
Java_com_chatwallcore_NativeGraphics_nativeUploadBitmapTexture(
        JNIEnv* env, jclass, jlong id, jlong handle, jobject bitmap,
        jint width, jint height) {
    if (!bitmap || id == 0 || handle == 0 || width <= 0 || height <= 0
            || width > 8192 || height > 8192) {
        wlc_graphics_internal_set_last_error("Invalid Android Bitmap upload arguments");
        return JNI_FALSE;
    }
    const uint64_t rowBytes = static_cast<uint64_t>(width) * 4ULL;
    const uint64_t required = rowBytes * static_cast<uint64_t>(height);
    if (required > 16ULL * 1024ULL * 1024ULL) {
        wlc_graphics_internal_set_last_error("Android Bitmap upload exceeds 16 MiB");
        return JNI_FALSE;
    }

    AndroidBitmapInfo info{};
    if (AndroidBitmap_getInfo(env, bitmap, &info) != ANDROID_BITMAP_RESULT_SUCCESS
            || info.width != static_cast<uint32_t>(width)
            || info.height != static_cast<uint32_t>(height)
            || info.format != ANDROID_BITMAP_FORMAT_RGBA_8888
            || info.stride < rowBytes) {
        wlc_graphics_internal_set_last_error(
                "Bitmap must be software RGBA_8888 with matching dimensions and valid stride");
        return JNI_FALSE;
    }

    const auto lockStart = std::chrono::steady_clock::now();
    void* lockedPixels = nullptr;
    const int lockResult = AndroidBitmap_lockPixels(env, bitmap, &lockedPixels);
    const double lockMs = std::chrono::duration<double, std::milli>(
            std::chrono::steady_clock::now() - lockStart).count();
    if (lockResult != ANDROID_BITMAP_RESULT_SUCCESS || !lockedPixels) {
        wlc_graphics_internal_set_last_error("AndroidBitmap_lockPixels failed");
        return JNI_FALSE;
    }

    const auto prepareStart = std::chrono::steady_clock::now();
    const auto* source = static_cast<const uint8_t*>(lockedPixels);
    const uint32_t alphaMode = info.flags & ANDROID_BITMAP_FLAGS_ALPHA_MASK;
    const bool premultiplied = alphaMode == ANDROID_BITMAP_FLAGS_ALPHA_PREMUL;
    const bool needsPackedCopy = info.stride != rowBytes || premultiplied;
    std::vector<uint8_t> packed;
    const uint8_t* uploadPixels = source;
    bool prepared = true;
    if (needsPackedCopy) {
        try {
            packed.resize(static_cast<size_t>(required));
            for (uint32_t y = 0; y < info.height; ++y) {
                const uint8_t* src = source + static_cast<size_t>(y) * info.stride;
                uint8_t* dst = packed.data() + static_cast<size_t>(y) * rowBytes;
                if (!premultiplied) {
                    std::memcpy(dst, src, static_cast<size_t>(rowBytes));
                    continue;
                }
                for (uint32_t x = 0; x < info.width; ++x) {
                    const uint8_t r = src[x * 4U + 0U];
                    const uint8_t g = src[x * 4U + 1U];
                    const uint8_t b = src[x * 4U + 2U];
                    const uint8_t a = src[x * 4U + 3U];
                    if (a == 0U) {
                        dst[x * 4U + 0U] = 0U;
                        dst[x * 4U + 1U] = 0U;
                        dst[x * 4U + 2U] = 0U;
                    } else {
                        dst[x * 4U + 0U] = static_cast<uint8_t>(std::min(255U, (static_cast<uint32_t>(r) * 255U + a / 2U) / a));
                        dst[x * 4U + 1U] = static_cast<uint8_t>(std::min(255U, (static_cast<uint32_t>(g) * 255U + a / 2U) / a));
                        dst[x * 4U + 2U] = static_cast<uint8_t>(std::min(255U, (static_cast<uint32_t>(b) * 255U + a / 2U) / a));
                    }
                    dst[x * 4U + 3U] = a;
                }
            }
            uploadPixels = packed.data();
        } catch (const std::bad_alloc&) {
            prepared = false;
            wlc_graphics_internal_set_last_error("Unable to allocate packed Android Bitmap upload buffer");
        }
    }
    const double prepareMs = std::chrono::duration<double, std::milli>(
            std::chrono::steady_clock::now() - prepareStart).count();

    bool uploaded = false;
    if (prepared) {
        uploaded = wlc_graphics_texture_upload(static_cast<WlcSessionId>(id),
                static_cast<WlcTextureId>(handle), uploadPixels,
                static_cast<uint32_t>(width), static_cast<uint32_t>(height));
    }
    AndroidBitmap_unlockPixels(env, bitmap);
    WLC_LOGE("PERF: native_bitmap_lock=%.3fms native_bitmap_prepare=%.3fms stride=%u alpha_premul=%d direct=%d",
            lockMs, prepareMs, info.stride, premultiplied ? 1 : 0,
            needsPackedCopy ? 0 : 1);
    return uploaded ? JNI_TRUE : JNI_FALSE;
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
Java_com_chatwallcore_NativeGraphics_nativeRenderScene(
        JNIEnv* env, jclass, jlong id,
        jfloat clearRed, jfloat clearGreen, jfloat clearBlue, jfloat clearAlpha,
        jlongArray textureIdsArray, jfloatArray layerDataArray, jintArray fitModesArray) {
    if (env == nullptr || id == 0 || textureIdsArray == nullptr
            || layerDataArray == nullptr || fitModesArray == nullptr
            || !std::isfinite(clearRed) || !std::isfinite(clearGreen)
            || !std::isfinite(clearBlue) || !std::isfinite(clearAlpha)
            || clearRed < 0.0f || clearRed > 1.0f
            || clearGreen < 0.0f || clearGreen > 1.0f
            || clearBlue < 0.0f || clearBlue > 1.0f
            || clearAlpha < 0.0f || clearAlpha > 1.0f) {
        wlc_graphics_internal_set_last_error("Invalid native scene command buffer arguments");
        return JNI_FALSE;
    }

    const jsize count = env->GetArrayLength(textureIdsArray);
    if (count < 1 || count > 16
            || env->GetArrayLength(layerDataArray) != count * 6
            || env->GetArrayLength(fitModesArray) != count) {
        wlc_graphics_internal_set_last_error("Scene command buffer requires 1..16 layers and matching arrays");
        return JNI_FALSE;
    }

    jlong textureIds[16] = {};
    jfloat layerData[96] = {};
    jint fitModes[16] = {};
    env->GetLongArrayRegion(textureIdsArray, 0, count, textureIds);
    env->GetFloatArrayRegion(layerDataArray, 0, count * 6, layerData);
    env->GetIntArrayRegion(fitModesArray, 0, count, fitModes);
    if (env->ExceptionCheck()) return JNI_FALSE;

    for (jsize i = 0; i < count; ++i) {
        const jsize offset = i * 6;
        const jfloat x = layerData[offset];
        const jfloat y = layerData[offset + 1];
        const jfloat width = layerData[offset + 2];
        const jfloat height = layerData[offset + 3];
        const jfloat rotation = layerData[offset + 4];
        const jfloat opacity = layerData[offset + 5];
        if (textureIds[i] <= 0 || !std::isfinite(x) || !std::isfinite(y)
                || !std::isfinite(width) || !std::isfinite(height)
                || !std::isfinite(rotation) || !std::isfinite(opacity)
                || x < 0.0f || y < 0.0f || width <= 0.0f || height <= 0.0f
                || x + width > 1.0f || y + height > 1.0f
                || opacity < 0.0f || opacity > 1.0f
                || fitModes[i] < 0 || fitModes[i] > 2) {
            wlc_graphics_internal_set_last_error("Scene command buffer contains an invalid layer");
            return JNI_FALSE;
        }
    }

    const WlcSessionId sessionId = static_cast<WlcSessionId>(id);
    if (!wlc_graphics_frame_begin(sessionId, clearRed, clearGreen, clearBlue, clearAlpha)) {
        return JNI_FALSE;
    }
    bool allLayersDrawn = true;
    for (jsize i = 0; i < count; ++i) {
        const jsize offset = i * 6;
        if (!wlc_graphics_texture_draw_region_fit(sessionId,
                static_cast<WlcTextureId>(textureIds[i]),
                layerData[offset], layerData[offset + 1],
                layerData[offset + 2], layerData[offset + 3],
                layerData[offset + 4], layerData[offset + 5],
                static_cast<int32_t>(fitModes[i]))) {
            allLayersDrawn = false;
            break;
        }
    }
    const bool presented = wlc_graphics_frame_end(sessionId);
    return allLayersDrawn && presented ? JNI_TRUE : JNI_FALSE;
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
Java_com_chatwallcore_NativeGraphics_nativeExecuteEffects(
        JNIEnv* env, jclass, jlong id, jlong sourceHandle, jlong outputHandle,
        jintArray passTypesArray, jfloatArray passParametersArray) {
    if (passTypesArray == nullptr || passParametersArray == nullptr) {
        wlc_graphics_internal_set_last_error("Effects pass arrays must not be null");
        return JNI_FALSE;
    }
    const jsize passCount = env->GetArrayLength(passTypesArray);
    const jsize parameterCount = env->GetArrayLength(passParametersArray);
    if (passCount < 1 || passCount > 8 || parameterCount != passCount * 4) {
        wlc_graphics_internal_set_last_error(
                "Effects requires 1..8 pass types and exactly four floats per pass");
        return JNI_FALSE;
    }
    jint types[8] = {};
    jfloat parameters[32] = {};
    env->GetIntArrayRegion(passTypesArray, 0, passCount, types);
    if (env->ExceptionCheck()) return JNI_FALSE;
    env->GetFloatArrayRegion(passParametersArray, 0, parameterCount, parameters);
    if (env->ExceptionCheck()) return JNI_FALSE;
    int32_t nativeTypes[8] = {};
    float nativeParameters[32] = {};
    for (jsize i = 0; i < passCount; ++i) {
        nativeTypes[i] = static_cast<int32_t>(types[i]);
    }
    for (jsize i = 0; i < parameterCount; ++i) {
        nativeParameters[i] = static_cast<float>(parameters[i]);
    }
    return wlc_graphics_internal_execute_effects(
            static_cast<WlcSessionId>(id),
            static_cast<WlcTextureId>(sourceHandle),
            static_cast<WlcTextureId>(outputHandle),
            nativeTypes, nativeParameters, static_cast<uint32_t>(passCount))
            ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jlong JNICALL
Java_com_chatwallcore_NativeGraphics_nativeRegisterCustomShader(
        JNIEnv* env, jclass, jlong sessionId, jstring shaderId, jint revision,
        jstring gles2Source, jstring gles3Source, jobjectArray namesArray,
        jintArray typesArray, jfloatArray defaultsArray, jfloatArray minimumsArray,
        jfloatArray maximumsArray, jintArray intDefaultsArray,
        jintArray intMinimumsArray, jintArray intMaximumsArray, jintArray flagsArray) {
    if (env == nullptr || sessionId == 0 || revision <= 0 || shaderId == nullptr
            || gles2Source == nullptr || gles3Source == nullptr
            || namesArray == nullptr || typesArray == nullptr
            || defaultsArray == nullptr || minimumsArray == nullptr
            || maximumsArray == nullptr || intDefaultsArray == nullptr
            || intMinimumsArray == nullptr || intMaximumsArray == nullptr
            || flagsArray == nullptr) {
        wlc_graphics_internal_set_last_error("Custom shader registration arguments must not be null");
        return 0;
    }

    WlcCustomShaderDescriptor descriptor;
    if (!copyJavaString(env, shaderId, 96, &descriptor.id)
            || !copyJavaString(env, gles2Source,
                    WlcCustomShaderRegistry::kMaxSourceBytesPerProfile,
                    &descriptor.gles2FragmentSource)
            || !copyJavaString(env, gles3Source,
                    WlcCustomShaderRegistry::kMaxSourceBytesPerProfile,
                    &descriptor.gles3FragmentSource)) {
        wlc_graphics_internal_set_last_error("Custom shader ID or source is invalid or exceeds its byte limit");
        return 0;
    }
    descriptor.revision = static_cast<uint32_t>(revision);
    const jsize count = env->GetArrayLength(namesArray);
    if (count < 0 || count > kMaxCustomParameters
            || env->GetArrayLength(typesArray) != count
            || env->GetArrayLength(defaultsArray) != count * 4
            || env->GetArrayLength(minimumsArray) != count * 4
            || env->GetArrayLength(maximumsArray) != count * 4
            || env->GetArrayLength(intDefaultsArray) != count
            || env->GetArrayLength(intMinimumsArray) != count
            || env->GetArrayLength(intMaximumsArray) != count
            || env->GetArrayLength(flagsArray) != count) {
        wlc_graphics_internal_set_last_error("Custom shader parameter metadata arrays have inconsistent lengths");
        return 0;
    }

    jint types[kMaxCustomParameters] = {};
    jint intDefaults[kMaxCustomParameters] = {};
    jint intMinimums[kMaxCustomParameters] = {};
    jint intMaximums[kMaxCustomParameters] = {};
    jint flags[kMaxCustomParameters] = {};
    jfloat defaults[kMaxCustomParameters * 4] = {};
    jfloat minimums[kMaxCustomParameters * 4] = {};
    jfloat maximums[kMaxCustomParameters * 4] = {};
    if (count > 0) {
        env->GetIntArrayRegion(typesArray, 0, count, types);
        env->GetIntArrayRegion(intDefaultsArray, 0, count, intDefaults);
        env->GetIntArrayRegion(intMinimumsArray, 0, count, intMinimums);
        env->GetIntArrayRegion(intMaximumsArray, 0, count, intMaximums);
        env->GetIntArrayRegion(flagsArray, 0, count, flags);
        env->GetFloatArrayRegion(defaultsArray, 0, count * 4, defaults);
        env->GetFloatArrayRegion(minimumsArray, 0, count * 4, minimums);
        env->GetFloatArrayRegion(maximumsArray, 0, count * 4, maximums);
        if (env->ExceptionCheck()) return 0;
    }

    try {
        descriptor.parameters.resize(static_cast<size_t>(count));
        for (jsize i = 0; i < count; ++i) {
            jstring name = static_cast<jstring>(env->GetObjectArrayElement(namesArray, i));
            if (name == nullptr || env->ExceptionCheck()) return 0;
            std::string copiedName;
            const bool nameCopied = copyJavaString(env, name, 32, &copiedName);
            env->DeleteLocalRef(name);
            if (!nameCopied || types[i] < 0 || types[i] > 3 || (flags[i] & ~15) != 0) {
                wlc_graphics_internal_set_last_error("Custom shader parameter name, type, or flags are invalid");
                return 0;
            }
            WlcCustomShaderParameter& parameter = descriptor.parameters[static_cast<size_t>(i)];
            parameter.name = std::move(copiedName);
            parameter.type = static_cast<WlcCustomShaderParameterType>(types[i]);
            for (int component = 0; component < 4; ++component) {
                parameter.defaultValues[component] = defaults[i * 4 + component];
                parameter.minimumValues[component] = minimums[i * 4 + component];
                parameter.maximumValues[component] = maximums[i * 4 + component];
            }
            parameter.intDefault = intDefaults[i];
            parameter.intMinimum = intMinimums[i];
            parameter.intMaximum = intMaximums[i];
            parameter.hasMinimum = (flags[i] & 1) != 0;
            parameter.hasMaximum = (flags[i] & 2) != 0;
            parameter.hasIntMinimum = (flags[i] & 4) != 0;
            parameter.hasIntMaximum = (flags[i] & 8) != 0;
        }
    } catch (...) {
        wlc_graphics_internal_set_last_error("Unable to copy custom shader descriptor metadata");
        return 0;
    }

    WlcCustomShaderId registeredId = 0;
    if (!wlc_graphics_internal_register_custom_shader(
            static_cast<WlcSessionId>(sessionId), descriptor, &registeredId)) return 0;
    return static_cast<jlong>(registeredId);
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeHasCustomShader(
        JNIEnv*, jclass, jlong sessionId, jlong shaderId, jint revision) {
    return wlc_graphics_internal_has_custom_shader(
            static_cast<WlcSessionId>(sessionId),
            static_cast<WlcCustomShaderId>(shaderId),
            static_cast<uint32_t>(revision)) ? JNI_TRUE : JNI_FALSE;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeUnregisterCustomShader(
        JNIEnv*, jclass, jlong sessionId, jlong shaderId) {
    return wlc_graphics_internal_unregister_custom_shader(
            static_cast<WlcSessionId>(sessionId),
            static_cast<WlcCustomShaderId>(shaderId)) ? JNI_TRUE : JNI_FALSE;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeExecuteCustomShader(
        JNIEnv* env, jclass, jlong sessionId, jlong sourceHandle, jlong outputHandle,
        jlong shaderId, jint revision, jintArray typesArray,
        jfloatArray floatValuesArray, jintArray intValuesArray) {
    if (env == nullptr || sessionId == 0 || sourceHandle == 0 || outputHandle == 0
            || shaderId == 0 || revision <= 0) {
        wlc_graphics_internal_set_last_error("Invalid custom shader execution handles or revision");
        return JNI_FALSE;
    }
    const bool omittedSnapshot = typesArray == nullptr
            && floatValuesArray == nullptr && intValuesArray == nullptr;
    if (!omittedSnapshot && (typesArray == nullptr || floatValuesArray == nullptr
            || intValuesArray == nullptr)) {
        wlc_graphics_internal_set_last_error("Custom shader snapshot arrays must be supplied together");
        return JNI_FALSE;
    }

    WlcCustomShaderParameterValue values[kMaxCustomParameters]{};
    uint32_t count = 0;
    if (!omittedSnapshot) {
        const jsize typeCount = env->GetArrayLength(typesArray);
        if (typeCount < 0 || typeCount > kMaxCustomParameters
                || env->GetArrayLength(floatValuesArray) != typeCount * 4
                || env->GetArrayLength(intValuesArray) != typeCount) {
            wlc_graphics_internal_set_last_error("Custom shader snapshot arrays have inconsistent lengths");
            return JNI_FALSE;
        }
        jint types[kMaxCustomParameters] = {};
        jint integers[kMaxCustomParameters] = {};
        jfloat floats[kMaxCustomParameters * 4] = {};
        if (typeCount > 0) {
            env->GetIntArrayRegion(typesArray, 0, typeCount, types);
            env->GetIntArrayRegion(intValuesArray, 0, typeCount, integers);
            env->GetFloatArrayRegion(floatValuesArray, 0, typeCount * 4, floats);
            if (env->ExceptionCheck()) return JNI_FALSE;
        }
        for (jsize i = 0; i < typeCount; ++i) {
            if (types[i] < 0 || types[i] > 3) {
                wlc_graphics_internal_set_last_error("Custom shader snapshot contains an unknown parameter type");
                return JNI_FALSE;
            }
            values[i].type = static_cast<WlcCustomShaderParameterType>(types[i]);
            values[i].intValue = integers[i];
            for (int component = 0; component < 4; ++component) {
                values[i].values[component] = floats[i * 4 + component];
            }
        }
        count = static_cast<uint32_t>(typeCount);
    }
    return wlc_graphics_internal_execute_custom_shader(
            static_cast<WlcSessionId>(sessionId),
            static_cast<WlcTextureId>(sourceHandle),
            static_cast<WlcTextureId>(outputHandle),
            static_cast<WlcCustomShaderId>(shaderId),
            static_cast<uint32_t>(revision), !omittedSnapshot,
            count == 0 ? nullptr : values, count) ? JNI_TRUE : JNI_FALSE;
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
    char stats[768] = {};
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