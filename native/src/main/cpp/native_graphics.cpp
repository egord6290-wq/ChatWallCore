#include <jni.h>

#include <EGL/egl.h>
#include <GLES2/gl2.h>
#include <android/native_window.h>
#include <android/native_window_jni.h>
#include <android/log.h>

#include <atomic>
#include <cstdint>
#include <mutex>
#include <thread>
#include <unordered_map>

namespace {

constexpr char kVersion[] = "0.2.0";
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
std::unordered_map<jlong, RenderSession*> gSessions;
std::atomic<jlong> gNextSessionId{1};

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
        WLC_LOGE("eglGetDisplay failed: 0x%x", eglGetError());
        return false;
    }

    EGLint major = 0;
    EGLint minor = 0;
    if (eglInitialize(session->display, &major, &minor) != EGL_TRUE) {
        WLC_LOGE("eglInitialize failed: 0x%x", eglGetError());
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
    EGLint clientVersion = 3;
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
            WLC_LOGE("No compatible ES2 EGL config: 0x%x", eglGetError());
            return false;
        }

        const EGLint es2ContextAttributes[] = {
            EGL_CONTEXT_CLIENT_VERSION, 2,
            EGL_NONE
        };
        session->context = eglCreateContext(
            session->display, config, EGL_NO_CONTEXT, es2ContextAttributes);
        if (session->context == EGL_NO_CONTEXT) {
            WLC_LOGE("ES2 context creation failed: 0x%x", eglGetError());
            return false;
        }
        clientVersion = 2;
    }

    EGLint nativeVisualId = 0;
    if (eglGetConfigAttrib(session->display, config, EGL_NATIVE_VISUAL_ID,
                           &nativeVisualId) != EGL_TRUE) {
        WLC_LOGE("eglGetConfigAttrib(EGL_NATIVE_VISUAL_ID) failed: 0x%x",
                 eglGetError());
        return false;
    }

    if (ANativeWindow_setBuffersGeometry(session->window, 0, 0,
                                         nativeVisualId) != 0) {
        WLC_LOGE("ANativeWindow_setBuffersGeometry failed");
        return false;
    }

    session->surface = eglCreateWindowSurface(session->display, config,
                                               session->window, nullptr);
    if (session->surface == EGL_NO_SURFACE) {
        WLC_LOGE("eglCreateWindowSurface failed: 0x%x", eglGetError());
        return false;
    }

    if (eglMakeCurrent(session->display, session->surface, session->surface,
                       session->context) != EGL_TRUE) {
        WLC_LOGE("eglMakeCurrent failed: 0x%x", eglGetError());
        return false;
    }

    return true;
}

RenderSession* findSessionLocked(jlong id) {
    const auto it = gSessions.find(id);
    return it == gSessions.end() ? nullptr : it->second;
}

}  // namespace

extern "C" JNIEXPORT jstring JNICALL
Java_com_chatwallcore_NativeGraphics_nativeGetVersion(
        JNIEnv* env, jclass /* clazz */) {
    return env->NewStringUTF(kVersion);
}

extern "C" JNIEXPORT jlong JNICALL
Java_com_chatwallcore_NativeGraphics_nativeAttachSurface(
        JNIEnv* env, jclass /* clazz */, jobject surfaceObject) {
    if (surfaceObject == nullptr) {
        WLC_LOGE("attachSurface received null Surface");
        return 0;
    }

    RenderSession* session = new RenderSession();
    session->ownerThread = std::this_thread::get_id();
    session->window = ANativeWindow_fromSurface(env, surfaceObject);
    if (session->window == nullptr) {
        WLC_LOGE("ANativeWindow_fromSurface failed");
        delete session;
        return 0;
    }

    if (!initializeEgl(session)) {
        destroySession(session);
        return 0;
    }

    const jlong id = gNextSessionId.fetch_add(1);
    {
        std::lock_guard<std::mutex> lock(gSessionsMutex);
        gSessions.emplace(id, session);
    }
    return id;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeRenderTestFrame(
        JNIEnv* /* env */, jclass /* clazz */, jlong id,
        jfloat red, jfloat green, jfloat blue, jfloat alpha) {
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (session == nullptr ||
        session->ownerThread != std::this_thread::get_id()) {
        WLC_LOGE("render called with invalid session or wrong thread");
        return JNI_FALSE;
    }

    if (eglMakeCurrent(session->display, session->surface, session->surface,
                       session->context) != EGL_TRUE) {
        WLC_LOGE("eglMakeCurrent during render failed: 0x%x", eglGetError());
        return JNI_FALSE;
    }

    glViewport(0, 0, ANativeWindow_getWidth(session->window),
               ANativeWindow_getHeight(session->window));
    glClearColor(red, green, blue, alpha);
    glClear(GL_COLOR_BUFFER_BIT);

    if (eglSwapBuffers(session->display, session->surface) != EGL_TRUE) {
        WLC_LOGE("eglSwapBuffers failed: 0x%x", eglGetError());
        return JNI_FALSE;
    }
    return JNI_TRUE;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeDetachSurface(
        JNIEnv* /* env */, jclass /* clazz */, jlong id) {
    RenderSession* session = nullptr;
    {
        std::lock_guard<std::mutex> lock(gSessionsMutex);
        session = findSessionLocked(id);
        if (session == nullptr) return JNI_FALSE;
        if (session->ownerThread != std::this_thread::get_id()) {
            WLC_LOGE("detach called from a different thread");
            return JNI_FALSE;
        }
        gSessions.erase(id);
    }

    destroySession(session);
    return JNI_TRUE;
}
