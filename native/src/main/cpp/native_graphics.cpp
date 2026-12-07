#include <jni.h>

#include "wlc_graphics.h"

#include <EGL/egl.h>
#include <GLES2/gl2.h>
#include <android/native_window.h>
#include <android/native_window_jni.h>
#include <android/log.h>

#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <mutex>
#include <new>
#include <thread>
#include <string>
#include <unordered_map>

namespace {

constexpr char kVersion[] = "0.4.0";
constexpr char kLogTag[] = "ChatWallNative";
constexpr EGLint kEglEs3Bit = 0x0040;

#define WLC_LOGE(...) __android_log_print(ANDROID_LOG_ERROR, kLogTag, __VA_ARGS__)

struct RenderSession {
    ANativeWindow* window = nullptr;
    EGLDisplay display = EGL_NO_DISPLAY;
    bool eglInitialized = false;
    EGLContext context = EGL_NO_CONTEXT;
    EGLSurface surface = EGL_NO_SURFACE;
    std::thread::id ownerThread;
};

std::mutex gSessionsMutex;
std::unordered_map<WlcSessionId, RenderSession*> gSessions;
std::atomic<WlcSessionId> gNextSessionId{1};
std::mutex gErrorMutex;
std::string gLastError;

void setLastError(const char* message) {
    std::lock_guard<std::mutex> lock(gErrorMutex);
    gLastError = message == nullptr ? "Unknown native error" : message;
}

void setEglError(const char* operation) {
    const EGLint error = eglGetError();
    char message[192];
    std::snprintf(message, sizeof(message), "%s (EGL error 0x%04x)",
                  operation == nullptr ? "EGL operation failed" : operation,
                  static_cast<unsigned int>(error));
    setLastError(message);
    WLC_LOGE("%s", message);
}

std::string getLastError() {
    std::lock_guard<std::mutex> lock(gErrorMutex);
    return gLastError;
}

void clearLastError() {
    std::lock_guard<std::mutex> lock(gErrorMutex);
    gLastError.clear();
}

void destroySession(RenderSession* session) {
    if (session == nullptr) return;

    if (session->display != EGL_NO_DISPLAY) {
        if (session->eglInitialized) {
            eglMakeCurrent(session->display, EGL_NO_SURFACE, EGL_NO_SURFACE,
                           EGL_NO_CONTEXT);

            if (session->surface != EGL_NO_SURFACE) {
                eglDestroySurface(session->display, session->surface);
                session->surface = EGL_NO_SURFACE;
            }

            if (session->context != EGL_NO_CONTEXT) {
                eglDestroyContext(session->display, session->context);
                session->context = EGL_NO_CONTEXT;
            }

            eglTerminate(session->display);
            session->eglInitialized = false;
        }
        session->display = EGL_NO_DISPLAY;
    }

    if (session->window != nullptr) {
        ANativeWindow_release(session->window);
        session->window = nullptr;
    }

    delete session;
}

bool initializeEgl(RenderSession* session) {
    session->display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (session->display == EGL_NO_DISPLAY) {
        setEglError("eglGetDisplay failed");
        return false;
    }

    EGLint major = 0;
    EGLint minor = 0;
    if (eglInitialize(session->display, &major, &minor) != EGL_TRUE) {
        setEglError("eglInitialize failed");
        return false;
    }
    session->eglInitialized = true;

    const EGLint es3Attributes[] = {
        EGL_SURFACE_TYPE, EGL_WINDOW_BIT,
        EGL_RENDERABLE_TYPE, kEglEs3Bit,
        EGL_RED_SIZE, 8,
        EGL_GREEN_SIZE, 8,
        EGL_BLUE_SIZE, 8,
        EGL_ALPHA_SIZE, 8,
        EGL_NONE
    };
    const EGLint es2Attributes[] = {
        EGL_SURFACE_TYPE, EGL_WINDOW_BIT,
        EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
        EGL_RED_SIZE, 8,
        EGL_GREEN_SIZE, 8,
        EGL_BLUE_SIZE, 8,
        EGL_ALPHA_SIZE, 8,
        EGL_NONE
    };

    EGLConfig config = nullptr;
    EGLint configCount = 0;
    const bool hasEs3Config =
        eglChooseConfig(session->display, es3Attributes, &config, 1,
                        &configCount) == EGL_TRUE && configCount > 0;

    if (hasEs3Config) {
        const EGLint es3ContextAttributes[] = {
            EGL_CONTEXT_CLIENT_VERSION, 3,
            EGL_NONE
        };
        session->context = eglCreateContext(
            session->display, config, EGL_NO_CONTEXT, es3ContextAttributes);
        if (session->context == EGL_NO_CONTEXT) {
            WLC_LOGE("ES3 context creation failed; trying ES2: 0x%x",
                     eglGetError());
        }
    }

    if (session->context == EGL_NO_CONTEXT) {
        config = nullptr;
        configCount = 0;
        if (eglChooseConfig(session->display, es2Attributes, &config, 1,
                            &configCount) != EGL_TRUE || configCount == 0) {
            setEglError("No compatible EGL config for ES2/ES3");
            return false;
        }

        const EGLint es2ContextAttributes[] = {
            EGL_CONTEXT_CLIENT_VERSION, 2,
            EGL_NONE
        };
        session->context = eglCreateContext(
            session->display, config, EGL_NO_CONTEXT, es2ContextAttributes);
        if (session->context == EGL_NO_CONTEXT) {
            setEglError("eglCreateContext failed for ES2");
            return false;
        }
    }

    EGLint nativeVisualId = 0;
    if (eglGetConfigAttrib(session->display, config, EGL_NATIVE_VISUAL_ID,
                           &nativeVisualId) != EGL_TRUE) {
        setEglError("eglGetConfigAttrib(EGL_NATIVE_VISUAL_ID) failed");
        return false;
    }

    if (ANativeWindow_setBuffersGeometry(session->window, 0, 0,
                                         nativeVisualId) != 0) {
        WLC_LOGE("ANativeWindow_setBuffersGeometry failed");
        setLastError("ANativeWindow_setBuffersGeometry failed");
        return false;
    }

    session->surface = eglCreateWindowSurface(session->display, config,
                                               session->window, nullptr);
    if (session->surface == EGL_NO_SURFACE) {
        setEglError("eglCreateWindowSurface failed");
        return false;
    }

    if (eglMakeCurrent(session->display, session->surface, session->surface,
                       session->context) != EGL_TRUE) {
        setEglError("eglMakeCurrent failed");
        return false;
    }

    return true;
}

RenderSession* findSessionLocked(WlcSessionId id) {
    const auto it = gSessions.find(id);
    return it == gSessions.end() ? nullptr : it->second;
}

bool checkGlError(const char* operation) {
    const GLenum error = glGetError();
    if (error == GL_NO_ERROR) return true;
    char message[192];
    std::snprintf(message, sizeof(message), "%s (OpenGL ES error 0x%04x)",
                  operation == nullptr ? "OpenGL ES operation failed" : operation,
                  static_cast<unsigned int>(error));
    setLastError(message);
    WLC_LOGE("%s", message);
    while (glGetError() != GL_NO_ERROR) {
        // Drain the remaining GL error flags so they do not contaminate
        // the next frame's diagnostics.
    }
    return false;
}

bool validChannel(float value) {
    return std::isfinite(value) && value >= 0.0f && value <= 1.0f;
}

}  // namespace

extern "C" WLC_GRAPHICS_API const char* wlc_graphics_version(void) {
    return kVersion;
}

extern "C" WLC_GRAPHICS_API WlcSessionId wlc_graphics_attach_window(
        ANativeWindow* window) {
    clearLastError();
    if (window == nullptr) {
        WLC_LOGE("attach_window received null ANativeWindow");
        setLastError("attach_window received null ANativeWindow");
        return 0;
    }

    RenderSession* session = new (std::nothrow) RenderSession();
    if (session == nullptr) {
        WLC_LOGE("Unable to allocate render session");
        setLastError("Unable to allocate render session");
        return 0;
    }

    ANativeWindow_acquire(window);
    session->window = window;
    session->ownerThread = std::this_thread::get_id();

    if (!initializeEgl(session)) {
        destroySession(session);
        return 0;
    }

    const WlcSessionId id = gNextSessionId.fetch_add(1);
    if (id == 0) {
        destroySession(session);
        WLC_LOGE("Render session ID space exhausted");
        setLastError("Render session ID space exhausted");
        return 0;
    }

    bool inserted = false;
    try {
        std::lock_guard<std::mutex> lock(gSessionsMutex);
        inserted = gSessions.emplace(id, session).second;
    } catch (const std::bad_alloc&) {
        WLC_LOGE("Unable to register render session");
        setLastError("Unable to register render session");
        destroySession(session);
        return 0;
    }

    if (!inserted) {
        WLC_LOGE("Duplicate render session ID");
        setLastError("Duplicate render session ID");
        destroySession(session);
        return 0;
    }
    return id;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_render_clear(
        WlcSessionId id, float red, float green, float blue, float alpha) {
    clearLastError();
    if (!validChannel(red) || !validChannel(green)
            || !validChannel(blue) || !validChannel(alpha)) {
        setLastError("Render color channels must be finite values from 0.0 to 1.0");
        return false;
    }

    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (session == nullptr ||
        session->ownerThread != std::this_thread::get_id()) {
        WLC_LOGE("render called with invalid session or wrong thread");
        setLastError("Render called with invalid session or wrong thread");
        return false;
    }

    if (eglMakeCurrent(session->display, session->surface, session->surface,
                       session->context) != EGL_TRUE) {
        setEglError("eglMakeCurrent during render failed");
        return false;
    }

    const int32_t width = ANativeWindow_getWidth(session->window);
    const int32_t height = ANativeWindow_getHeight(session->window);
    if (width <= 0 || height <= 0) {
        WLC_LOGE("Native window has invalid dimensions: %d x %d", width, height);
        setLastError("Native window has invalid dimensions");
        return false;
    }

    // Discard any stale driver error before validating this frame.
    while (glGetError() != GL_NO_ERROR) {
    }
    glViewport(0, 0, width, height);
    if (!checkGlError("glViewport failed")) return false;
    glClearColor(red, green, blue, alpha);
    if (!checkGlError("glClearColor failed")) return false;
    glClear(GL_COLOR_BUFFER_BIT);
    if (!checkGlError("glClear failed")) return false;

    if (eglSwapBuffers(session->display, session->surface) != EGL_TRUE) {
        setEglError("eglSwapBuffers failed");
        return false;
    }
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_detach_surface(
        WlcSessionId id) {
    RenderSession* session = nullptr;
    {
        std::lock_guard<std::mutex> lock(gSessionsMutex);
        session = findSessionLocked(id);
        if (session == nullptr) {
            setLastError("Detach called with unknown session ID");
            return false;
        }
        if (session->ownerThread != std::this_thread::get_id()) {
            WLC_LOGE("detach called from a different thread");
            setLastError("Detach called from a different thread");
            return false;
        }
        gSessions.erase(id);
    }

    destroySession(session);
    return true;
}

extern "C" WLC_GRAPHICS_API uint32_t wlc_graphics_active_session_count(void) {
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    return static_cast<uint32_t>(gSessions.size());
}

extern "C" JNIEXPORT jint JNICALL
Java_com_chatwallcore_NativeGraphics_nativeGetActiveSessionCount(
        JNIEnv* /* env */, jclass /* clazz */) {
    return static_cast<jint>(wlc_graphics_active_session_count());
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_chatwallcore_NativeGraphics_nativeGetLastError(
        JNIEnv* env, jclass /* clazz */) {
    const std::string message = getLastError();
    return env->NewStringUTF(message.c_str());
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
        setLastError("ANativeWindow_fromSurface failed");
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
Java_com_chatwallcore_NativeGraphics_nativeDetachSurface(
        JNIEnv* /* env */, jclass /* clazz */, jlong id) {
    return wlc_graphics_detach_surface(static_cast<WlcSessionId>(id))
            ? JNI_TRUE : JNI_FALSE;
}
