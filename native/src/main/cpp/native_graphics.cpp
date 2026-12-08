#include <jni.h>

#include "wlc_graphics_android.h"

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
#include <vector>
#include <algorithm>

namespace {

constexpr char kVersion[] = "0.26.0";
constexpr char kLogTag[] = "ChatWallNative";
constexpr EGLint kEglEs3Bit = 0x0040;
constexpr size_t kMaxSessionTextures = 16;
constexpr uint64_t kMaxTextureBytes = 64ULL * 1024ULL * 1024ULL;
constexpr uint64_t kMaxSessionTextureBytes = 128ULL * 1024ULL * 1024ULL;
constexpr GLenum kGlRed = 0x1903;
constexpr GLenum kGlRg = 0x8227;
constexpr GLint kGlR8 = 0x8229;
constexpr GLint kGlRg8 = 0x822B;

#define WLC_LOGE(...) __android_log_print(ANDROID_LOG_ERROR, kLogTag, __VA_ARGS__)

struct TextureResource {
    GLuint glId = 0;
    uint32_t width = 0;
    uint32_t height = 0;
    uint64_t allocations = 0;
    uint64_t updates = 0;
    uint64_t bytes = 0;
    int32_t format = WLC_PIXEL_FORMAT_RGBA8;
    GLint minFilter = GL_LINEAR;
    GLint magFilter = GL_LINEAR;
    GLint wrapS = GL_CLAMP_TO_EDGE;
    GLint wrapT = GL_CLAMP_TO_EDGE;
    bool isRenderTarget = false;
};

struct RenderTargetPoolEntry {
    GLuint textureId = 0;
    GLuint framebufferId = 0;
    uint32_t width = 0;
    uint32_t height = 0;
    uint64_t bytes = 0;
};

struct RenderSession {
    ANativeWindow* window = nullptr;
    EGLDisplay display = EGL_NO_DISPLAY;
    bool eglInitialized = false;
    EGLContext context = EGL_NO_CONTEXT;
    EGLSurface surface = EGL_NO_SURFACE;
    bool supportsEs3 = false;
    std::thread::id ownerThread;
    GLuint texture = 0;
    uint32_t textureWidth = 0;
    uint32_t textureHeight = 0;
    uint64_t textureAllocations = 0;
    uint64_t textureUpdates = 0;
    GLuint shaderProgram = 0;
    GLuint vertexBuffer = 0;
    GLuint blurProgram = 0;
    GLuint blurFramebuffer = 0;
    GLuint blurTexture = 0;
    GLint blurPositionAttribute = -1;
    GLint blurTexCoordAttribute = -1;
    GLint blurSamplerUniform = -1;
    GLint blurTexelSizeUniform = -1;
    GLint blurDirectionUniform = -1;
    GLint blurRadiusUniform = -1;
    GLint blurWeightsUniform = -1;
    uint32_t blurWidth = 0;
    uint32_t blurHeight = 0;
    uint64_t blurScratchBytes = 0;
    GLint positionAttribute = -1;
    GLint texCoordAttribute = -1;
    GLint samplerUniform = -1;
    GLint alphaUniform = -1;
    GLint tintUniform = -1;
    GLint maskSamplerUniform = -1;
    GLint mask2SamplerUniform = -1;
    GLint mask2EnabledUniform = -1;
    GLint mask2ModeUniform = -1;
    GLint maskCombineUniform = -1;
    GLint maskEnabledUniform = -1;
    GLint maskModeUniform = -1;
    GLint channelModeUniform = -1;
    GLint blendModeUniform = -1;
    bool frameActive = false;
    std::unordered_map<WlcTextureId, TextureResource> textures;
    WlcTextureId nextTextureId = 1;
    uint64_t textureBytes = 0;
    std::unordered_map<WlcTextureId, GLuint> renderTargets;
    std::vector<WlcTextureId> renderTargetStack;
    std::vector<RenderTargetPoolEntry> renderTargetPool;
    uint64_t renderTargetPoolBytes = 0;
    uint64_t renderTargetAllocations = 0;
    uint64_t renderTargetReuses = 0;
};

std::mutex gSessionsMutex;
std::unordered_map<WlcSessionId, RenderSession*> gSessions;
std::atomic<WlcSessionId> gNextSessionId{1};
std::atomic<uint64_t> gLiveIndependentTextures{0};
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
    const uint64_t remainingTextures = static_cast<uint64_t>(session->textures.size());

    if (session->display != EGL_NO_DISPLAY) {
        if (session->eglInitialized) {
            if (eglMakeCurrent(session->display, session->surface,
                               session->surface, session->context) == EGL_TRUE) {
                if (session->vertexBuffer != 0) {
                    glDeleteBuffers(1, &session->vertexBuffer);
                    session->vertexBuffer = 0;
                }
                for (auto& target : session->renderTargets) {
                    if (target.second != 0) glDeleteFramebuffers(1, &target.second);
                }
                session->renderTargets.clear();
                session->renderTargetStack.clear();
                for (auto& pooled : session->renderTargetPool) {
                    if (pooled.framebufferId != 0) glDeleteFramebuffers(1, &pooled.framebufferId);
                    if (pooled.textureId != 0) glDeleteTextures(1, &pooled.textureId);
                }
                session->renderTargetPool.clear();
                session->renderTargetPoolBytes = 0;
                if (session->blurFramebuffer != 0) glDeleteFramebuffers(1, &session->blurFramebuffer);
                if (session->blurTexture != 0) glDeleteTextures(1, &session->blurTexture);
                if (session->blurProgram != 0) glDeleteProgram(session->blurProgram);
                session->blurFramebuffer = session->blurTexture = session->blurProgram = 0;
                session->blurScratchBytes = 0;
                for (auto& entry : session->textures) {
                    if (entry.second.glId != 0) glDeleteTextures(1, &entry.second.glId);
                }
                session->textures.clear();
                session->textureBytes = 0;
                if (session->texture != 0) {
                    glDeleteTextures(1, &session->texture);
                    session->texture = 0;
                }
                if (session->shaderProgram != 0) {
                    glDeleteProgram(session->shaderProgram);
                    session->shaderProgram = 0;
                }
            }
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

    if (remainingTextures != 0) gLiveIndependentTextures.fetch_sub(remainingTextures);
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
    const char* glVersion = reinterpret_cast<const char*>(glGetString(GL_VERSION));
    session->supportsEs3 = glVersion != nullptr
            && std::string(glVersion).find("OpenGL ES 3") != std::string::npos;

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

GLuint compileShader(GLenum type, const char* source) {
    const GLuint shader = glCreateShader(type);
    if (shader == 0) {
        setLastError("glCreateShader failed");
        return 0;
    }
    glShaderSource(shader, 1, &source, nullptr);
    glCompileShader(shader);
    GLint compiled = GL_FALSE;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    if (compiled != GL_TRUE) {
        GLint length = 0;
        glGetShaderiv(shader, GL_INFO_LOG_LENGTH, &length);
        std::string log(length > 1 ? static_cast<size_t>(length) : 1, '\0');
        glGetShaderInfoLog(shader, length, nullptr, &log[0]);
        setLastError(("Shader compilation failed: " + log).c_str());
        WLC_LOGE("Shader compilation failed: %s", log.c_str());
        glDeleteShader(shader);
        return 0;
    }
    return shader;
}

bool ensureTexturePipeline(RenderSession* session) {
    if (session->shaderProgram != 0 && session->texture != 0
            && session->vertexBuffer != 0) return true;

    static const char* vertexSource =
        "attribute vec2 aPosition;\n"
        "attribute vec2 aTexCoord;\n"
        "varying vec2 vTexCoord;\n"
        "void main(){ gl_Position=vec4(aPosition,0.0,1.0); vTexCoord=aTexCoord; }";
    static const char* fragmentSource =
        "precision mediump float;\n"
        "varying vec2 vTexCoord;\n"
        "uniform sampler2D uTexture;\n"
        "uniform float uAlpha;\n"
        "uniform vec4 uTint;\n"
        "uniform sampler2D uMask;\n"
        "uniform float uMaskEnabled;\n"
        "uniform float uMaskMode;\n"
        "uniform sampler2D uMask2;\n"
        "uniform float uMask2Enabled;\n"
        "uniform float uMask2Mode;\n"
        "uniform float uMaskCombine;\n"
        "uniform float uChannelMode;\n"
        "uniform float uBlendMode;\n"
        "float sampleMask(vec4 c,float mode){ if(mode<0.5) return c.a; if(mode<1.5) return dot(c.rgb,vec3(0.299,0.587,0.114)); if(mode<2.5) return c.r; return c.g; }\n"
        "void main(){ vec4 color=texture2D(uTexture,vTexCoord); if(uChannelMode>0.5){ if(uChannelMode<1.5) color=vec4(color.r,color.r,color.r,1.0); else if(uChannelMode<2.5) color=vec4(1.0,1.0,1.0,color.r); else color=vec4(color.r,color.r,color.r,color.g); } float m1=1.0; float m2=1.0; if(uMaskEnabled>0.5) m1=sampleMask(texture2D(uMask,vTexCoord),uMaskMode); if(uMask2Enabled>0.5) m2=sampleMask(texture2D(uMask2,vTexCoord),uMask2Mode); float maskValue=m1; if(uMask2Enabled>0.5){ if(uMaskCombine<0.5) maskValue=m1*m2; else if(uMaskCombine<1.5) maskValue=min(m1,m2); else if(uMaskCombine<2.5) maskValue=max(m1,m2); else maskValue=min(1.0,m1+m2); } float outAlpha=color.a*uAlpha*uTint.a*maskValue; vec3 outRgb=color.rgb*uTint.rgb; if(uBlendMode>2.5 && uBlendMode<3.5) outRgb*=outAlpha; else if(uBlendMode>3.5) outRgb*=uAlpha*uTint.a*maskValue; gl_FragColor=vec4(outRgb,outAlpha); }";

    const GLuint vertexShader = compileShader(GL_VERTEX_SHADER, vertexSource);
    if (vertexShader == 0) return false;
    const GLuint fragmentShader = compileShader(GL_FRAGMENT_SHADER, fragmentSource);
    if (fragmentShader == 0) {
        glDeleteShader(vertexShader);
        return false;
    }
    const GLuint program = glCreateProgram();
    if (program == 0) {
        glDeleteShader(vertexShader);
        glDeleteShader(fragmentShader);
        setLastError("glCreateProgram failed");
        return false;
    }
    glAttachShader(program, vertexShader);
    glAttachShader(program, fragmentShader);
    glBindAttribLocation(program, 0, "aPosition");
    glBindAttribLocation(program, 1, "aTexCoord");
    glLinkProgram(program);
    glDeleteShader(vertexShader);
    glDeleteShader(fragmentShader);
    GLint linked = GL_FALSE;
    glGetProgramiv(program, GL_LINK_STATUS, &linked);
    if (linked != GL_TRUE) {
        GLint length = 0;
        glGetProgramiv(program, GL_INFO_LOG_LENGTH, &length);
        std::string log(length > 1 ? static_cast<size_t>(length) : 1, '\0');
        glGetProgramInfoLog(program, length, nullptr, &log[0]);
        setLastError(("Shader link failed: " + log).c_str());
        WLC_LOGE("Shader link failed: %s", log.c_str());
        glDeleteProgram(program);
        return false;
    }

    session->shaderProgram = program;
    session->positionAttribute = glGetAttribLocation(program, "aPosition");
    session->texCoordAttribute = glGetAttribLocation(program, "aTexCoord");
    session->samplerUniform = glGetUniformLocation(program, "uTexture");
    session->alphaUniform = glGetUniformLocation(program, "uAlpha");
    session->tintUniform = glGetUniformLocation(program, "uTint");
    session->maskSamplerUniform = glGetUniformLocation(program, "uMask");
    session->mask2SamplerUniform = glGetUniformLocation(program, "uMask2");
    session->mask2EnabledUniform = glGetUniformLocation(program, "uMask2Enabled");
    session->mask2ModeUniform = glGetUniformLocation(program, "uMask2Mode");
    session->maskCombineUniform = glGetUniformLocation(program, "uMaskCombine");
    session->maskEnabledUniform = glGetUniformLocation(program, "uMaskEnabled");
    session->maskModeUniform = glGetUniformLocation(program, "uMaskMode");
    session->channelModeUniform = glGetUniformLocation(program, "uChannelMode");
    session->blendModeUniform = glGetUniformLocation(program, "uBlendMode");
    if (session->positionAttribute < 0 || session->texCoordAttribute < 0
            || session->samplerUniform < 0 || session->alphaUniform < 0
            || session->tintUniform < 0 || session->maskSamplerUniform < 0
            || session->mask2SamplerUniform < 0 || session->mask2EnabledUniform < 0
            || session->mask2ModeUniform < 0 || session->maskCombineUniform < 0
            || session->maskEnabledUniform < 0 || session->maskModeUniform < 0
            || session->channelModeUniform < 0 || session->blendModeUniform < 0) {
        setLastError("Required texture shader attributes are unavailable");
        return false;
    }

    static const GLfloat vertices[] = {
        -1.0f, -1.0f, 0.0f, 1.0f,
         1.0f, -1.0f, 1.0f, 1.0f,
        -1.0f,  1.0f, 0.0f, 0.0f,
         1.0f,  1.0f, 1.0f, 0.0f
    };
    glGenBuffers(1, &session->vertexBuffer);
    glBindBuffer(GL_ARRAY_BUFFER, session->vertexBuffer);
    glBufferData(GL_ARRAY_BUFFER, sizeof(vertices), vertices, GL_STATIC_DRAW);
    glGenTextures(1, &session->texture);
    if (session->vertexBuffer == 0 || session->texture == 0) {
        setLastError("Unable to allocate texture pipeline resources");
        return false;
    }
    glBindTexture(GL_TEXTURE_2D, session->texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    return checkGlError("Texture pipeline initialization failed");
}

bool renderRgbaOnSession(RenderSession* session, const uint8_t* pixels,
                         uint32_t width, uint32_t height) {
    if (pixels == nullptr || width == 0 || height == 0
            || width > 8192 || height > 8192
            || static_cast<uint64_t>(width) * height * 4U > 64U * 1024U * 1024U) {
        setLastError("Invalid RGBA texture buffer dimensions or size");
        return false;
    }
    if (!ensureTexturePipeline(session)) return false;

    const int32_t windowWidth = ANativeWindow_getWidth(session->window);
    const int32_t windowHeight = ANativeWindow_getHeight(session->window);
    if (windowWidth <= 0 || windowHeight <= 0) {
        setLastError("Native window has invalid dimensions");
        return false;
    }
    glViewport(0, 0, windowWidth, windowHeight);
    glBindTexture(GL_TEXTURE_2D, session->texture);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    if (session->textureWidth == width && session->textureHeight == height) {
        // Keep the existing GPU allocation and replace only its pixel contents.
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0,
                        static_cast<GLsizei>(width), static_cast<GLsizei>(height),
                        GL_RGBA, GL_UNSIGNED_BYTE, pixels);
        if (!checkGlError("RGBA texture update failed")) return false;
        ++session->textureUpdates;
    } else {
        // Allocate/reallocate only when the incoming image dimensions change.
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA,
                     static_cast<GLsizei>(width), static_cast<GLsizei>(height),
                     0, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
        if (!checkGlError("RGBA texture allocation failed")) return false;
        session->textureWidth = width;
        session->textureHeight = height;
        ++session->textureAllocations;
    }

    glUseProgram(session->shaderProgram);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, session->texture);
    glUniform1i(session->samplerUniform, 0);
    glUniform1f(session->alphaUniform, 1.0f);
    glUniform4f(session->tintUniform, 1.0f, 1.0f, 1.0f, 1.0f);
    glUniform1f(session->maskEnabledUniform, 0.0f);
    glUniform1f(session->channelModeUniform, 0.0f);
    glUniform1f(session->blendModeUniform, 0.0f);
    glDisable(GL_BLEND);
    glBindBuffer(GL_ARRAY_BUFFER, session->vertexBuffer);
    glEnableVertexAttribArray(static_cast<GLuint>(session->positionAttribute));
    glEnableVertexAttribArray(static_cast<GLuint>(session->texCoordAttribute));
    glVertexAttribPointer(static_cast<GLuint>(session->positionAttribute),
                          2, GL_FLOAT, GL_FALSE, 4 * sizeof(GLfloat),
                          reinterpret_cast<const void*>(0));
    glVertexAttribPointer(static_cast<GLuint>(session->texCoordAttribute),
                          2, GL_FLOAT, GL_FALSE, 4 * sizeof(GLfloat),
                          reinterpret_cast<const void*>(2 * sizeof(GLfloat)));
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
    glDisableVertexAttribArray(static_cast<GLuint>(session->positionAttribute));
    glDisableVertexAttribArray(static_cast<GLuint>(session->texCoordAttribute));
    glBindBuffer(GL_ARRAY_BUFFER, 0);
    glUseProgram(0);
    if (!checkGlError("Textured quad draw failed")) return false;
    if (eglSwapBuffers(session->display, session->surface) != EGL_TRUE) {
        setEglError("eglSwapBuffers after texture render failed");
        return false;
    }
    return true;
}

bool drawTextureOnSession(RenderSession* session, GLuint texture) {
    const int32_t width = ANativeWindow_getWidth(session->window);
    const int32_t height = ANativeWindow_getHeight(session->window);
    if (width <= 0 || height <= 0) { setLastError("Native window has invalid dimensions"); return false; }
    glViewport(0, 0, width, height);
    glUseProgram(session->shaderProgram);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, texture);
    glUniform1i(session->samplerUniform, 0);
    glUniform1f(session->alphaUniform, 1.0f);
    glUniform4f(session->tintUniform, 1.0f, 1.0f, 1.0f, 1.0f);
    glUniform1f(session->maskEnabledUniform, 0.0f);
    glUniform1f(session->channelModeUniform, 0.0f);
    glUniform1f(session->blendModeUniform, 0.0f);
    glDisable(GL_BLEND);
    glBindBuffer(GL_ARRAY_BUFFER, session->vertexBuffer);
    glEnableVertexAttribArray(static_cast<GLuint>(session->positionAttribute));
    glEnableVertexAttribArray(static_cast<GLuint>(session->texCoordAttribute));
    glVertexAttribPointer(static_cast<GLuint>(session->positionAttribute), 2, GL_FLOAT, GL_FALSE, 4 * sizeof(GLfloat), reinterpret_cast<const void*>(0));
    glVertexAttribPointer(static_cast<GLuint>(session->texCoordAttribute), 2, GL_FLOAT, GL_FALSE, 4 * sizeof(GLfloat), reinterpret_cast<const void*>(2 * sizeof(GLfloat)));
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
    glDisableVertexAttribArray(static_cast<GLuint>(session->positionAttribute));
    glDisableVertexAttribArray(static_cast<GLuint>(session->texCoordAttribute));
    glBindBuffer(GL_ARRAY_BUFFER, 0);
    glUseProgram(0);
    if (!checkGlError("Independent texture draw failed")) return false;
    if (eglSwapBuffers(session->display, session->surface) != EGL_TRUE) { setEglError("eglSwapBuffers after independent texture draw failed"); return false; }
    return true;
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
    if (session->frameActive) {
        setLastError("Standalone clear is not allowed during an active compositor frame");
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

extern "C" WLC_GRAPHICS_API bool wlc_graphics_render_rgba(
        WlcSessionId id, const uint8_t* pixels, uint32_t width, uint32_t height) {
    clearLastError();
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (session == nullptr || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Texture render called with invalid session or wrong thread");
        return false;
    }
    if (session->frameActive) {
        setLastError("Standalone texture render is not allowed during an active compositor frame");
        return false;
    }
    if (eglMakeCurrent(session->display, session->surface, session->surface,
                       session->context) != EGL_TRUE) {
        setEglError("eglMakeCurrent during texture render failed");
        return false;
    }
    return renderRgbaOnSession(session, pixels, width, height);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_render_test_texture(
        WlcSessionId id) {
    static const uint32_t kWidth = 128;
    static const uint32_t kHeight = 128;
    static uint8_t pixels[kWidth * kHeight * 4];
    static std::once_flag initialized;
    std::call_once(initialized, []() {
        for (uint32_t y = 0; y < kHeight; ++y) {
            for (uint32_t x = 0; x < kWidth; ++x) {
                const bool bright = ((x / 16) + (y / 16)) % 2 == 0;
                const size_t offset = (static_cast<size_t>(y) * kWidth + x) * 4;
                pixels[offset + 0] = bright ? 20 : 235;
                pixels[offset + 1] = bright ? 190 : 55;
                pixels[offset + 2] = bright ? 220 : 90;
                pixels[offset + 3] = 255;
            }
        }
    });
    return wlc_graphics_render_rgba(id, pixels, kWidth, kHeight);
}

extern "C" WLC_GRAPHICS_API WlcTextureId wlc_graphics_texture_create(WlcSessionId id) {
    clearLastError(); std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) { setLastError("Invalid session or thread for texture create"); return 0; }
    if (session->frameActive) { setLastError("Texture creation is not allowed during an active compositor frame"); return 0; }
    if (session->textures.size() >= kMaxSessionTextures) { setLastError("Session texture limit reached (16)"); return 0; }
    if (eglMakeCurrent(session->display, session->surface, session->surface, session->context) != EGL_TRUE) { setEglError("eglMakeCurrent during texture create failed"); return 0; }
    if (!ensureTexturePipeline(session)) return 0;
    GLuint glId = 0; glGenTextures(1, &glId);
    if (!glId) { setLastError("glGenTextures failed for independent texture"); return 0; }
    glBindTexture(GL_TEXTURE_2D, glId);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    if (!checkGlError("Independent texture initialization failed")) { glDeleteTextures(1, &glId); return 0; }
    const WlcTextureId handle = session->nextTextureId++;
    if (!handle || !session->nextTextureId) { glDeleteTextures(1, &glId); setLastError("Texture handle space exhausted"); return 0; }
    TextureResource resource; resource.glId = glId;
    try { session->textures.emplace(handle, resource); } catch (const std::bad_alloc&) { glDeleteTextures(1, &glId); setLastError("Unable to register independent texture"); return 0; }
    gLiveIndependentTextures.fetch_add(1);
    return handle;
}

extern "C" WLC_GRAPHICS_API WlcTextureId wlc_graphics_render_target_create(
        WlcSessionId id, uint32_t width, uint32_t height) {
    clearLastError();
    const uint64_t bytes = static_cast<uint64_t>(width) * static_cast<uint64_t>(height) * 4ULL;
    if (width == 0 || height == 0 || width > 4096 || height > 4096 || bytes > kMaxTextureBytes) {
        setLastError("Invalid render-target dimensions; expected <=4096x4096 and <=64 MiB RGBA8");
        return 0;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for render-target create");
        return 0;
    }
    if (session->frameActive) {
        setLastError("Render-target creation is not allowed during an active compositor frame");
        return 0;
    }
    if (session->textures.size() >= kMaxSessionTextures) {
        setLastError("Session texture limit reached (16)");
        return 0;
    }
    if (eglMakeCurrent(session->display, session->surface, session->surface, session->context) != EGL_TRUE) {
        setEglError("eglMakeCurrent during render-target create failed");
        return 0;
    }

    GLuint textureId = 0;
    GLuint framebufferId = 0;
    auto pooled = std::find_if(session->renderTargetPool.begin(), session->renderTargetPool.end(),
            [width, height](const RenderTargetPoolEntry& entry) {
                return entry.width == width && entry.height == height;
            });
    if (pooled != session->renderTargetPool.end()) {
        textureId = pooled->textureId;
        framebufferId = pooled->framebufferId;
        session->renderTargetPoolBytes -= pooled->bytes;
        session->renderTargetPool.erase(pooled);
        ++session->renderTargetReuses;
    } else {
        if (session->textureBytes + session->renderTargetPoolBytes + bytes > kMaxSessionTextureBytes) {
            setLastError("Session GPU texture budget exceeded (128 MiB including pooled render targets)");
            return 0;
        }
        glGenTextures(1, &textureId);
        if (!textureId) { setLastError("glGenTextures failed for render target"); return 0; }
        glBindTexture(GL_TEXTURE_2D, textureId);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, static_cast<GLsizei>(width),
                static_cast<GLsizei>(height), 0, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
        if (!checkGlError("Render-target texture allocation failed")) {
            glDeleteTextures(1, &textureId); return 0;
        }
        glGenFramebuffers(1, &framebufferId);
        if (!framebufferId) {
            glDeleteTextures(1, &textureId);
            setLastError("glGenFramebuffers failed for render target"); return 0;
        }
        glBindFramebuffer(GL_FRAMEBUFFER, framebufferId);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, textureId, 0);
        const GLenum status = glCheckFramebufferStatus(GL_FRAMEBUFFER);
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        glBindTexture(GL_TEXTURE_2D, 0);
        if (status != GL_FRAMEBUFFER_COMPLETE || !checkGlError("Render-target framebuffer setup failed")) {
            glDeleteFramebuffers(1, &framebufferId); glDeleteTextures(1, &textureId);
            if (status != GL_FRAMEBUFFER_COMPLETE) setLastError("Render-target framebuffer is incomplete");
            return 0;
        }
        ++session->renderTargetAllocations;
    }

    const WlcTextureId handle = session->nextTextureId++;
    if (!handle || !session->nextTextureId) {
        glDeleteFramebuffers(1, &framebufferId); glDeleteTextures(1, &textureId);
        setLastError("Texture handle space exhausted"); return 0;
    }
    TextureResource resource;
    resource.glId = textureId; resource.width = width; resource.height = height;
    resource.allocations = 1; resource.bytes = bytes;
    resource.format = WLC_PIXEL_FORMAT_RGBA8; resource.isRenderTarget = true;
    try {
        session->textures.emplace(handle, resource);
        session->renderTargets.emplace(handle, framebufferId);
    } catch (const std::bad_alloc&) {
        session->textures.erase(handle); session->renderTargets.erase(handle);
        glDeleteFramebuffers(1, &framebufferId); glDeleteTextures(1, &textureId);
        setLastError("Unable to register render target"); return 0;
    }
    session->textureBytes += bytes;
    gLiveIndependentTextures.fetch_add(1);
    return handle;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_render_target_begin(
        WlcSessionId id, WlcTextureId targetId, float red, float green, float blue, float alpha) {
    clearLastError();
    if (!validChannel(red) || !validChannel(green) || !validChannel(blue) || !validChannel(alpha)) {
        setLastError("Invalid render-target clear color"); return false;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id() || !session->frameActive) {
        setLastError("Render-target begin requires an active frame on the owning thread"); return false;
    }
    auto target = session->renderTargets.find(targetId);
    auto texture = session->textures.find(targetId);
    if (target == session->renderTargets.end() || texture == session->textures.end()) {
        setLastError("Unknown render-target handle"); return false;
    }
    if (session->renderTargetStack.size() >= 4) {
        setLastError("Render-target nesting limit reached (4)"); return false;
    }
    if (std::find(session->renderTargetStack.begin(), session->renderTargetStack.end(), targetId)
            != session->renderTargetStack.end()) {
        setLastError("A render target cannot be sampled while it is already active for drawing"); return false;
    }
    if (eglMakeCurrent(session->display, session->surface, session->surface, session->context) != EGL_TRUE) {
        setEglError("eglMakeCurrent during render-target begin failed"); return false;
    }
    try { session->renderTargetStack.push_back(targetId); }
    catch (const std::bad_alloc&) { setLastError("Unable to grow render-target nesting stack"); return false; }
    glBindFramebuffer(GL_FRAMEBUFFER, target->second);
    glViewport(0, 0, static_cast<GLsizei>(texture->second.width), static_cast<GLsizei>(texture->second.height));
    glDisable(GL_BLEND); glClearColor(red, green, blue, alpha); glClear(GL_COLOR_BUFFER_BIT);
    if (!checkGlError("Render-target begin/clear failed")) {
        session->renderTargetStack.pop_back();
        if (session->renderTargetStack.empty()) {
            glBindFramebuffer(GL_FRAMEBUFFER, 0);
            glViewport(0, 0, ANativeWindow_getWidth(session->window), ANativeWindow_getHeight(session->window));
        } else {
            WlcTextureId parent = session->renderTargetStack.back();
            glBindFramebuffer(GL_FRAMEBUFFER, session->renderTargets[parent]);
            glViewport(0, 0, session->textures[parent].width, session->textures[parent].height);
        }
        return false;
    }
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_render_target_end(WlcSessionId id) {
    clearLastError();
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id() || !session->frameActive) {
        setLastError("Render-target end requires an active frame on the owning thread"); return false;
    }
    if (session->renderTargetStack.empty()) {
        setLastError("No active render target to end"); return false;
    }
    if (eglMakeCurrent(session->display, session->surface, session->surface, session->context) != EGL_TRUE) {
        setEglError("eglMakeCurrent during render-target end failed"); return false;
    }
    session->renderTargetStack.pop_back();
    if (session->renderTargetStack.empty()) {
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        glViewport(0, 0, ANativeWindow_getWidth(session->window), ANativeWindow_getHeight(session->window));
    } else {
        const WlcTextureId parentId = session->renderTargetStack.back();
        auto parentFbo = session->renderTargets.find(parentId);
        auto parentTexture = session->textures.find(parentId);
        if (parentFbo == session->renderTargets.end() || parentTexture == session->textures.end()) {
            setLastError("Parent render target disappeared from the active stack"); return false;
        }
        glBindFramebuffer(GL_FRAMEBUFFER, parentFbo->second);
        glViewport(0, 0, static_cast<GLsizei>(parentTexture->second.width),
                static_cast<GLsizei>(parentTexture->second.height));
    }
    glDisable(GL_BLEND);
    return checkGlError("Render-target end/restore failed");
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_set_sampling(
        WlcSessionId id, WlcTextureId handle, int32_t minFilter,
        int32_t magFilter, int32_t wrapS, int32_t wrapT) {
    clearLastError();
    if ((minFilter != 0 && minFilter != 1) ||
            (magFilter != 0 && magFilter != 1) ||
            wrapS < 0 || wrapS > 2 || wrapT < 0 || wrapT > 2) {
        setLastError("Invalid texture sampling mode; filters must be 0..1 and wraps 0..2");
        return false;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for texture sampling update");
        return false;
    }
    if (session->frameActive) {
        setLastError("Texture sampling cannot change during an active compositor frame");
        return false;
    }
    auto it = session->textures.find(handle);
    if (it == session->textures.end()) {
        setLastError("Unknown independent texture handle for sampling update");
        return false;
    }
    static const GLint filters[] = {GL_NEAREST, GL_LINEAR};
    static const GLint wraps[] = {GL_CLAMP_TO_EDGE, GL_REPEAT, GL_MIRRORED_REPEAT};
    it->second.minFilter = filters[minFilter];
    it->second.magFilter = filters[magFilter];
    it->second.wrapS = wraps[wrapS];
    it->second.wrapT = wraps[wrapT];
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_upload_format(WlcSessionId id, WlcTextureId handle, const uint8_t* pixels, uint32_t width, uint32_t height, WlcPixelFormat format) {
    clearLastError();
    if (format < WLC_PIXEL_FORMAT_RGBA8 || format > WLC_PIXEL_FORMAT_RG8) {
        setLastError("Unsupported texture pixel format; expected RGBA8(0), RGB8(1), R8(2) or RG8(3)");
        return false;
    }
    const uint64_t bpp = format == WLC_PIXEL_FORMAT_RGBA8 ? 4ULL
            : format == WLC_PIXEL_FORMAT_RGB8 ? 3ULL
            : format == WLC_PIXEL_FORMAT_RG8 ? 2ULL : 1ULL;
    const uint64_t bytes = static_cast<uint64_t>(width) * static_cast<uint64_t>(height) * bpp;
    if (!pixels || !width || !height || width > 8192 || height > 8192 || bytes > kMaxTextureBytes) {
        setLastError("Invalid independent texture dimensions or pixel-format byte size");
        return false;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) { setLastError("Invalid session or thread for texture upload"); return false; }
    if (session->frameActive) { setLastError("Texture upload is not allowed during an active compositor frame"); return false; }
    auto it = session->textures.find(handle);
    if (it == session->textures.end()) { setLastError("Unknown independent texture handle"); return false; }
    if (session->renderTargets.find(handle) != session->renderTargets.end()) {
        setLastError("Render-target storage cannot be replaced by a pixel upload");
        return false;
    }
    if ((format == WLC_PIXEL_FORMAT_R8 || format == WLC_PIXEL_FORMAT_RG8) && !session->supportsEs3) {
        setLastError("R8/RG8 texture formats require an OpenGL ES 3 context");
        return false;
    }
    if (eglMakeCurrent(session->display, session->surface, session->surface, session->context) != EGL_TRUE) { setEglError("eglMakeCurrent during texture upload failed"); return false; }
    TextureResource& texture = it->second;
    const bool sameStorage = texture.width == width && texture.height == height && texture.format == static_cast<int32_t>(format);
    const uint64_t newTotal = session->textureBytes - texture.bytes + bytes;
    if (!sameStorage && newTotal + session->renderTargetPoolBytes > kMaxSessionTextureBytes) { setLastError("Session GPU texture budget exceeded (128 MiB including pooled render targets)"); return false; }
    GLenum externalFormat = GL_RGBA;
    GLint internalFormat = GL_RGBA;
    if (format == WLC_PIXEL_FORMAT_RGB8) {
        externalFormat = GL_RGB;
        internalFormat = GL_RGB;
    } else if (format == WLC_PIXEL_FORMAT_R8) {
        externalFormat = kGlRed;
        internalFormat = kGlR8;
    } else if (format == WLC_PIXEL_FORMAT_RG8) {
        externalFormat = kGlRg;
        internalFormat = kGlRg8;
    }
    glBindTexture(GL_TEXTURE_2D, texture.glId);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    if (sameStorage) {
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, static_cast<GLsizei>(width), static_cast<GLsizei>(height), externalFormat, GL_UNSIGNED_BYTE, pixels);
        if (!checkGlError("Independent texture update failed")) return false;
        ++texture.updates;
    } else {
        glTexImage2D(GL_TEXTURE_2D, 0, internalFormat, static_cast<GLsizei>(width), static_cast<GLsizei>(height), 0, externalFormat, GL_UNSIGNED_BYTE, pixels);
        if (!checkGlError("Independent texture allocation failed")) return false;
        session->textureBytes = newTotal;
        texture.bytes = bytes;
        texture.width = width;
        texture.height = height;
        texture.format = static_cast<int32_t>(format);
        ++texture.allocations;
    }
    return true;
}
extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_upload(WlcSessionId id, WlcTextureId handle, const uint8_t* pixels, uint32_t width, uint32_t height) {
    return wlc_graphics_texture_upload_format(id, handle, pixels, width, height, WLC_PIXEL_FORMAT_RGBA8);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_blur(
        WlcSessionId id, WlcTextureId handle, int32_t radius) {
    clearLastError();
    if (radius < 1 || radius > 24) {
        setLastError("Gaussian blur radius must be between 1 and 24 pixels");
        return false;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for texture blur");
        return false;
    }
    if (session->frameActive) {
        setLastError("Texture blur is not allowed during an active compositor frame");
        return false;
    }
    auto it = session->textures.find(handle);
    if (it == session->textures.end() || it->second.width == 0
            || it->second.format != WLC_PIXEL_FORMAT_RGBA8
            || session->renderTargets.find(handle) != session->renderTargets.end()) {
        setLastError("Gaussian blur requires an uploaded RGBA8 independent texture");
        return false;
    }
    if (eglMakeCurrent(session->display, session->surface, session->surface,
                       session->context) != EGL_TRUE) {
        setEglError("eglMakeCurrent during Gaussian blur failed");
        return false;
    }
    if (!ensureTexturePipeline(session)) return false;

    const uint32_t width = it->second.width;
    const uint32_t height = it->second.height;
    const uint64_t bytes = static_cast<uint64_t>(width) * height * 4ULL;
    if (bytes > kMaxTextureBytes) {
        setLastError("Gaussian blur scratch target exceeds the 64 MiB limit");
        return false;
    }
    if (session->blurWidth != width || session->blurHeight != height) {
        if (session->blurTexture != 0) glDeleteTextures(1, &session->blurTexture);
        if (session->blurFramebuffer != 0) glDeleteFramebuffers(1, &session->blurFramebuffer);
        if (session->blurScratchBytes <= session->textureBytes) {
            session->textureBytes -= session->blurScratchBytes;
        }
        session->blurTexture = session->blurFramebuffer = 0;
        session->blurScratchBytes = 0;
        session->blurWidth = session->blurHeight = 0;
        if (session->textureBytes + session->renderTargetPoolBytes + bytes > kMaxSessionTextureBytes) {
            setLastError("Session GPU texture budget exceeded by Gaussian blur scratch target");
            return false;
        }
        glGenTextures(1, &session->blurTexture);
        glBindTexture(GL_TEXTURE_2D, session->blurTexture);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, static_cast<GLsizei>(width),
                     static_cast<GLsizei>(height), 0, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
        glGenFramebuffers(1, &session->blurFramebuffer);
        glBindFramebuffer(GL_FRAMEBUFFER, session->blurFramebuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
                               session->blurTexture, 0);
        if (!session->blurTexture || !session->blurFramebuffer
                || glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE
                || !checkGlError("Gaussian blur scratch allocation failed")) {
            if (session->blurTexture) glDeleteTextures(1, &session->blurTexture);
            if (session->blurFramebuffer) glDeleteFramebuffers(1, &session->blurFramebuffer);
            session->blurTexture = session->blurFramebuffer = 0;
            glBindFramebuffer(GL_FRAMEBUFFER, 0);
            setLastError("Unable to allocate Gaussian blur scratch framebuffer");
            return false;
        }
        session->blurWidth = width;
        session->blurHeight = height;
        session->blurScratchBytes = bytes;
        session->textureBytes += bytes;
    }

    if (session->blurProgram == 0) {
        static const char* vertexSource =
            "attribute vec2 aPosition;\n"
            "attribute vec2 aTexCoord;\n"
            "varying vec2 vTexCoord;\n"
            "void main(){ gl_Position=vec4(aPosition,0.0,1.0); vTexCoord=aTexCoord; }\n";
        static const char* fragmentSource =
            "#ifdef GL_FRAGMENT_PRECISION_HIGH\n"
            "precision highp float;\n"
            "#else\n"
            "precision mediump float;\n"
            "#endif\n"
            "varying vec2 vTexCoord;\n"
            "uniform sampler2D uTexture;\n"
            "uniform vec2 uTexelSize;\n"
            "uniform vec2 uDirection;\n"
            "uniform float uRadius;\n"
            "uniform float uWeights[7];\n"
            "vec4 pm(vec2 uv){ vec4 c=texture2D(uTexture,uv); c.rgb*=c.a; return c; }\n"
            "void main(){\n"
            " vec2 d=uTexelSize*uDirection*uRadius;\n"
            " vec4 c=pm(vTexCoord)*uWeights[0];\n"
            " c+=(pm(vTexCoord+d)+pm(vTexCoord-d))*uWeights[1];\n"
            " c+=(pm(vTexCoord+d*2.0)+pm(vTexCoord-d*2.0))*uWeights[2];\n"
            " c+=(pm(vTexCoord+d*3.0)+pm(vTexCoord-d*3.0))*uWeights[3];\n"
            " c+=(pm(vTexCoord+d*4.0)+pm(vTexCoord-d*4.0))*uWeights[4];\n"
            " c+=(pm(vTexCoord+d*5.0)+pm(vTexCoord-d*5.0))*uWeights[5];\n"
            " c+=(pm(vTexCoord+d*6.0)+pm(vTexCoord-d*6.0))*uWeights[6];\n"
            " if(c.a>0.0001) c.rgb/=c.a;\n"
            " gl_FragColor=c;\n"
            "}\n";
        const GLuint vs = compileShader(GL_VERTEX_SHADER, vertexSource);
        const GLuint fs = compileShader(GL_FRAGMENT_SHADER, fragmentSource);
        if (!vs || !fs) {
            if (vs) glDeleteShader(vs);
            if (fs) glDeleteShader(fs);
            glBindFramebuffer(GL_FRAMEBUFFER, 0);
            return false;
        }
        session->blurProgram = glCreateProgram();
        glAttachShader(session->blurProgram, vs);
        glAttachShader(session->blurProgram, fs);
        glBindAttribLocation(session->blurProgram, 0, "aPosition");
        glBindAttribLocation(session->blurProgram, 1, "aTexCoord");
        glLinkProgram(session->blurProgram);
        glDeleteShader(vs);
        glDeleteShader(fs);
        GLint linked = GL_FALSE;
        glGetProgramiv(session->blurProgram, GL_LINK_STATUS, &linked);
        if (linked != GL_TRUE) {
            glDeleteProgram(session->blurProgram);
            session->blurProgram = 0;
            glBindFramebuffer(GL_FRAMEBUFFER, 0);
            setLastError("Gaussian blur shader link failed");
            return false;
        }
        session->blurPositionAttribute = glGetAttribLocation(session->blurProgram, "aPosition");
        session->blurTexCoordAttribute = glGetAttribLocation(session->blurProgram, "aTexCoord");
        session->blurSamplerUniform = glGetUniformLocation(session->blurProgram, "uTexture");
        session->blurTexelSizeUniform = glGetUniformLocation(session->blurProgram, "uTexelSize");
        session->blurDirectionUniform = glGetUniformLocation(session->blurProgram, "uDirection");
        session->blurRadiusUniform = glGetUniformLocation(session->blurProgram, "uRadius");
        session->blurWeightsUniform = glGetUniformLocation(session->blurProgram, "uWeights");
    }

    static const GLfloat vertices[] = {
        -1.0f, -1.0f, 0.0f, 1.0f,
         1.0f, -1.0f, 1.0f, 1.0f,
        -1.0f,  1.0f, 0.0f, 0.0f,
         1.0f,  1.0f, 1.0f, 0.0f
    };
    glDisable(GL_BLEND);
    glUseProgram(session->blurProgram);
    glBindBuffer(GL_ARRAY_BUFFER, session->vertexBuffer);
    glBufferData(GL_ARRAY_BUFFER, sizeof(vertices), vertices, GL_DYNAMIC_DRAW);
    glEnableVertexAttribArray(static_cast<GLuint>(session->blurPositionAttribute));
    glEnableVertexAttribArray(static_cast<GLuint>(session->blurTexCoordAttribute));
    glVertexAttribPointer(static_cast<GLuint>(session->blurPositionAttribute), 2, GL_FLOAT,
                          GL_FALSE, 4 * sizeof(GLfloat), reinterpret_cast<const void*>(0));
    glVertexAttribPointer(static_cast<GLuint>(session->blurTexCoordAttribute), 2, GL_FLOAT,
                          GL_FALSE, 4 * sizeof(GLfloat), reinterpret_cast<const void*>(2 * sizeof(GLfloat)));
    glUniform1i(session->blurSamplerUniform, 0);
    glUniform2f(session->blurTexelSizeUniform, 1.0f / static_cast<float>(width),
                1.0f / static_cast<float>(height));
    const int32_t iterations = radius > 8 ? 2 : 1;
    const float sigma = std::max(0.65f, static_cast<float>(radius) /
            (3.0f * std::sqrt(static_cast<float>(iterations))));
    const float sampleStep = std::max(0.75f, static_cast<float>(radius) /
            (6.0f * std::sqrt(static_cast<float>(iterations))));
    GLfloat weights[7];
    float weightSum = 0.0f;
    for (int i = 0; i <= 6; ++i) {
        const float distance = static_cast<float>(i) * sampleStep;
        weights[i] = std::exp(-(distance * distance) / (2.0f * sigma * sigma));
        weightSum += (i == 0 ? 1.0f : 2.0f) * weights[i];
    }
    for (int i = 0; i <= 6; ++i) weights[i] /= weightSum;
    glUniform1f(session->blurRadiusUniform, sampleStep);
    glUniform1fv(session->blurWeightsUniform, 7, weights);
    glViewport(0, 0, static_cast<GLsizei>(width), static_cast<GLsizei>(height));

    // Each iteration is a separable 13-tap Gaussian pass. Wide radii use
    // two smaller convolutions to reduce visible sampling bands.
    for (int32_t pass = 0; pass < iterations; ++pass) {
        glBindFramebuffer(GL_FRAMEBUFFER, session->blurFramebuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
                               session->blurTexture, 0);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, it->second.glId);
        glUniform2f(session->blurDirectionUniform, 1.0f, 0.0f);
        glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        if (!checkGlError("Gaussian blur horizontal pass failed")) {
            glBindFramebuffer(GL_FRAMEBUFFER, 0);
            return false;
        }
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
                               it->second.glId, 0);
        if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) {
            glBindFramebuffer(GL_FRAMEBUFFER, 0);
            setLastError("Gaussian blur destination framebuffer is incomplete");
            return false;
        }
        glBindTexture(GL_TEXTURE_2D, session->blurTexture);
        glUniform2f(session->blurDirectionUniform, 0.0f, 1.0f);
        glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        if (!checkGlError("Gaussian blur vertical pass failed")) {
            glBindFramebuffer(GL_FRAMEBUFFER, 0);
            return false;
        }
    }
    glDisableVertexAttribArray(static_cast<GLuint>(session->blurPositionAttribute));
    glDisableVertexAttribArray(static_cast<GLuint>(session->blurTexCoordAttribute));
    glBindBuffer(GL_ARRAY_BUFFER, 0);
    glBindTexture(GL_TEXTURE_2D, 0);
    glUseProgram(0);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    glViewport(0, 0, ANativeWindow_getWidth(session->window),
               ANativeWindow_getHeight(session->window));
    if (!checkGlError("Gaussian blur vertical pass failed")) return false;
    ++it->second.updates;
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw(WlcSessionId id, WlcTextureId handle) {
    clearLastError(); std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) { setLastError("Invalid session or thread for texture draw"); return false; }
    if (session->frameActive) { setLastError("Fullscreen texture draw is not allowed during an active compositor frame"); return false; }
    auto it = session->textures.find(handle);
    if (it == session->textures.end() || !it->second.width) { setLastError("Unknown or empty independent texture handle"); return false; }
    if (eglMakeCurrent(session->display, session->surface, session->surface, session->context) != EGL_TRUE) { setEglError("eglMakeCurrent during texture draw failed"); return false; }
    if (!ensureTexturePipeline(session)) return false;
    glBindTexture(GL_TEXTURE_2D, it->second.glId);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, it->second.minFilter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, it->second.magFilter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, it->second.wrapS);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, it->second.wrapT);
    if (!checkGlError("Independent texture sampling setup failed")) return false;
    return drawTextureOnSession(session, it->second.glId);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_frame_begin(
        WlcSessionId id, float red, float green, float blue, float alpha) {
    clearLastError();
    if (!validChannel(red) || !validChannel(green) || !validChannel(blue) || !validChannel(alpha)) {
        setLastError("Invalid compositor clear color");
        return false;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for frame begin");
        return false;
    }
    if (session->frameActive) {
        setLastError("A compositor frame is already active");
        return false;
    }
    if (eglMakeCurrent(session->display, session->surface, session->surface, session->context) != EGL_TRUE) {
        setEglError("eglMakeCurrent during frame begin failed");
        return false;
    }
    const int32_t width = ANativeWindow_getWidth(session->window);
    const int32_t height = ANativeWindow_getHeight(session->window);
    if (width <= 0 || height <= 0) {
        setLastError("Native window has invalid dimensions");
        return false;
    }
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    session->renderTargetStack.clear();
    glViewport(0, 0, width, height);
    glDisable(GL_BLEND);
    glClearColor(red, green, blue, alpha);
    glClear(GL_COLOR_BUFFER_BIT);
    if (!checkGlError("Compositor frame begin failed")) return false;
    session->frameActive = true;
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region(
        WlcSessionId id, WlcTextureId handle, float x, float y, float width, float height,
        float rotationRadians, float opacity) {
    return wlc_graphics_texture_draw_region_uv(id, handle, x, y, width, height,
            rotationRadians, opacity, 0.0f, 0.0f, 1.0f, 1.0f);
}

static bool drawTextureRegionUvTintMultiMask(
        WlcSessionId id, WlcTextureId handle, WlcTextureId maskHandle, WlcTextureId maskHandle2,
        int maskMode, int maskMode2, int combineMode, int channelMode, int blendMode,
        float x, float y, float width, float height,
        float rotationRadians, float pivotX, float pivotY, float opacity,
        float red, float green, float blue, float tintAlpha,
        float u0, float v0, float u1, float v1) {
    clearLastError();
    if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(width) ||
            !std::isfinite(height) || !std::isfinite(rotationRadians) ||
            !std::isfinite(pivotX) || !std::isfinite(pivotY) || pivotX < 0.0f || pivotX > 1.0f ||
            pivotY < 0.0f || pivotY > 1.0f || !validChannel(opacity) || !validChannel(red) || !validChannel(green) ||
            !validChannel(blue) || !validChannel(tintAlpha) || maskMode < 0 || maskMode > 3
            || channelMode < 0 || channelMode > 3 || maskMode2 < 0 || maskMode2 > 3
            || combineMode < 0 || combineMode > 3 || blendMode < 0 || blendMode > 3 ||
            !std::isfinite(u0) || !std::isfinite(v0) ||
            !std::isfinite(u1) || !std::isfinite(v1) || u0 < 0.0f || v0 < 0.0f ||
            u1 > 1.0f || v1 > 1.0f || u1 <= u0 || v1 <= v0 ||
            x < 0.0f || y < 0.0f || width <= 0.0f || height <= 0.0f ||
            x + width > 1.0f || y + height > 1.0f) {
        setLastError("Invalid compositor bounds, rotation, pivot, opacity, or normalized atlas UV rectangle");
        return false;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for compositor layer draw");
        return false;
    }
    if (!session->frameActive) {
        setLastError("Compositor layer draw requires an active frame");
        return false;
    }
    auto it = session->textures.find(handle);
    if (it == session->textures.end() || !it->second.width || !it->second.height) {
        setLastError("Unknown or empty texture handle for compositor layer draw");
        return false;
    }
    auto maskIt = session->textures.end();
    if (maskHandle != 0) {
        maskIt = session->textures.find(maskHandle);
        if (maskIt == session->textures.end() || !maskIt->second.width || !maskIt->second.height) {
            setLastError("Unknown or empty mask texture handle for compositor layer draw");
            return false;
        }
    }
    auto maskIt2 = session->textures.end();
    if (maskHandle2 != 0) {
        maskIt2 = session->textures.find(maskHandle2);
        if (maskIt2 == session->textures.end() || !maskIt2->second.width || !maskIt2->second.height) {
            setLastError("Unknown or empty second mask texture handle for compositor layer draw");
            return false;
        }
    }
    // Render-target textures contain premultiplied RGBA. Keep the requested
    // blend operation, but select its premultiplied shader/blend-factor variant.
    // 4..7 map to premultiplied Normal/Additive/Multiply/Screen respectively.
    const int effectiveBlendMode = it->second.isRenderTarget ? blendMode + 4 : blendMode;
    if (eglMakeCurrent(session->display, session->surface, session->surface, session->context) != EGL_TRUE) {
        setEglError("eglMakeCurrent during compositor layer draw failed");
        return false;
    }
    if (!ensureTexturePipeline(session)) return false;

    const float left = -1.0f + 2.0f * x;
    const float right = -1.0f + 2.0f * (x + width);
    const float top = 1.0f - 2.0f * y;
    const float bottom = 1.0f - 2.0f * (y + height);
    const float centerX = left + (right - left) * pivotX;
    const float centerY = top + (bottom - top) * pivotY;
    const float cosine = std::cos(rotationRadians);
    const float sine = std::sin(rotationRadians);
    const float corners[8] = {
        left, bottom, right, bottom, left, top, right, top
    };
    const float uv[8] = {
        u0, it->second.isRenderTarget ? v0 : v1,
        u1, it->second.isRenderTarget ? v0 : v1,
        u0, it->second.isRenderTarget ? v1 : v0,
        u1, it->second.isRenderTarget ? v1 : v0
    };
    GLfloat vertices[16];
    for (int i = 0; i < 4; ++i) {
        const float dx = corners[i * 2] - centerX;
        const float dy = corners[i * 2 + 1] - centerY;
        vertices[i * 4] = centerX + dx * cosine - dy * sine;
        vertices[i * 4 + 1] = centerY + dx * sine + dy * cosine;
        vertices[i * 4 + 2] = uv[i * 2];
        vertices[i * 4 + 3] = uv[i * 2 + 1];
    }

    glUseProgram(session->shaderProgram);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, it->second.glId);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, it->second.minFilter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, it->second.magFilter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, it->second.wrapS);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, it->second.wrapT);
    if (!checkGlError("Compositor texture sampling setup failed")) return false;
    glUniform1i(session->samplerUniform, 0);
    glUniform1f(session->alphaUniform, opacity);
    glUniform4f(session->tintUniform, red, green, blue, tintAlpha);
    glUniform1i(session->maskSamplerUniform, 1);
    glUniform1f(session->maskEnabledUniform, maskHandle == 0 ? 0.0f : 1.0f);
    glUniform1f(session->maskModeUniform, static_cast<float>(maskMode));
    glUniform1i(session->mask2SamplerUniform, 2);
    glUniform1f(session->mask2EnabledUniform, maskHandle2 == 0 ? 0.0f : 1.0f);
    glUniform1f(session->mask2ModeUniform, static_cast<float>(maskMode2));
    glUniform1f(session->maskCombineUniform, static_cast<float>(combineMode));
    glUniform1f(session->channelModeUniform, static_cast<float>(channelMode));
    glUniform1f(session->blendModeUniform, static_cast<float>(effectiveBlendMode));
    if (maskHandle != 0) {
        glActiveTexture(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_2D, maskIt->second.glId);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, maskIt->second.minFilter);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, maskIt->second.magFilter);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, maskIt->second.wrapS);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, maskIt->second.wrapT);
        glActiveTexture(GL_TEXTURE0);
    }
    if (maskHandle2 != 0) {
        glActiveTexture(GL_TEXTURE2);
        glBindTexture(GL_TEXTURE_2D, maskIt2->second.glId);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, maskIt2->second.minFilter);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, maskIt2->second.magFilter);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, maskIt2->second.wrapS);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, maskIt2->second.wrapT);
        glActiveTexture(GL_TEXTURE0);
    }
    glEnable(GL_BLEND);
    if (effectiveBlendMode == 4) {
        // Premultiplied Normal.
        glBlendFuncSeparate(GL_ONE, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    } else if (effectiveBlendMode == 5) {
        // Premultiplied Additive.
        glBlendFuncSeparate(GL_ONE, GL_ONE, GL_ONE, GL_ONE);
    } else if (effectiveBlendMode == 6) {
        // Premultiplied Multiply.
        glBlendFuncSeparate(GL_DST_COLOR, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    } else if (effectiveBlendMode == 7) {
        // Premultiplied Screen.
        glBlendFuncSeparate(GL_ONE, GL_ONE_MINUS_SRC_COLOR, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    } else if (blendMode == 0) {
        if (!session->renderTargetStack.empty()) {
            glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        } else {
            glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
        }
    } else if (blendMode == 1) {
        glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE, GL_ONE, GL_ONE);
    } else if (blendMode == 2) {
        glBlendFuncSeparate(GL_DST_COLOR, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    } else {
        glBlendFuncSeparate(GL_ONE, GL_ONE_MINUS_SRC_COLOR, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    }
    glBindBuffer(GL_ARRAY_BUFFER, session->vertexBuffer);
    glBufferSubData(GL_ARRAY_BUFFER, 0, sizeof(vertices), vertices);
    if (!checkGlError("Compositor vertex upload failed")) {
        glBindBuffer(GL_ARRAY_BUFFER, 0);
        return false;
    }
    glEnableVertexAttribArray(static_cast<GLuint>(session->positionAttribute));
    glEnableVertexAttribArray(static_cast<GLuint>(session->texCoordAttribute));
    glVertexAttribPointer(static_cast<GLuint>(session->positionAttribute), 2, GL_FLOAT, GL_FALSE,
            4 * sizeof(GLfloat), reinterpret_cast<const void*>(0));
    glVertexAttribPointer(static_cast<GLuint>(session->texCoordAttribute), 2, GL_FLOAT, GL_FALSE,
            4 * sizeof(GLfloat), reinterpret_cast<const void*>(2 * sizeof(GLfloat)));
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
    glDisableVertexAttribArray(static_cast<GLuint>(session->positionAttribute));
    glDisableVertexAttribArray(static_cast<GLuint>(session->texCoordAttribute));
    static const GLfloat fullScreenVertices[] = {
        -1.0f, -1.0f, 0.0f, 1.0f,
         1.0f, -1.0f, 1.0f, 1.0f,
        -1.0f,  1.0f, 0.0f, 0.0f,
         1.0f,  1.0f, 1.0f, 0.0f
    };
    glBufferSubData(GL_ARRAY_BUFFER, 0, sizeof(fullScreenVertices), fullScreenVertices);
    glBindBuffer(GL_ARRAY_BUFFER, 0);
    glUseProgram(0);
    glActiveTexture(GL_TEXTURE1);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE2);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE0);
    return checkGlError("Compositor layer draw failed");
}

static bool drawTextureRegionUvTintMaskPivot(
        WlcSessionId id, WlcTextureId handle, WlcTextureId maskHandle, int maskMode, int channelMode,
        float x, float y, float width, float height, float rotationRadians, float pivotX, float pivotY,
        float opacity, float red, float green, float blue, float tintAlpha,
        float u0, float v0, float u1, float v1) {
    return drawTextureRegionUvTintMultiMask(id, handle, maskHandle, 0, maskMode, 0, 0, channelMode, 0,
            x, y, width, height, rotationRadians, pivotX, pivotY, opacity,
            red, green, blue, tintAlpha, u0, v0, u1, v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_uv_tint_mask(
        WlcSessionId id, WlcTextureId handle, WlcTextureId maskHandle, int maskMode,
        float x, float y, float width, float height,
        float rotationRadians, float opacity, float red, float green, float blue, float tintAlpha,
        float u0, float v0, float u1, float v1) {
    return drawTextureRegionUvTintMaskPivot(id, handle, maskHandle, maskMode, 0,
            x, y, width, height, rotationRadians, 0.5f, 0.5f, opacity,
            red, green, blue, tintAlpha, u0, v0, u1, v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_multi_mask(
        WlcSessionId id, WlcTextureId textureHandle, WlcTextureId mask1Handle, WlcTextureId mask2Handle,
        int32_t mask1Channel, int32_t mask2Channel, int32_t combineMode, int32_t channelMode,
        float x, float y, float width, float height, float rotationRadians, float opacity,
        float u0, float v0, float u1, float v1) {
    if (channelMode < 0 || channelMode > 3 || mask1Channel < 0 || mask1Channel > 3
            || mask2Channel < 0 || mask2Channel > 3 || combineMode < 0 || combineMode > 3
            || mask1Handle == 0 || mask2Handle == 0 || mask1Handle == mask2Handle) {
        setLastError("Invalid multi-mask handles, channel selection, or combine mode");
        return false;
    }
    return drawTextureRegionUvTintMultiMask(id, textureHandle, mask1Handle, mask2Handle,
            mask1Channel, mask2Channel, combineMode, channelMode, 0,
            x, y, width, height, rotationRadians, 0.5f, 0.5f, opacity,
            1.0f, 1.0f, 1.0f, 1.0f, u0, v0, u1, v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_blend(
        WlcSessionId id, WlcTextureId textureHandle, int32_t blendMode,
        float x, float y, float width, float height, float rotationRadians, float opacity) {
    if (blendMode < 0 || blendMode > 3) {
        setLastError("Invalid compositor blend mode; expected 0..3");
        return false;
    }
    return drawTextureRegionUvTintMultiMask(id, textureHandle, 0, 0, 0, 0, 0, 0, blendMode,
            x, y, width, height, rotationRadians, 0.5f, 0.5f, opacity,
            1.0f, 1.0f, 1.0f, 1.0f, 0.0f, 0.0f, 1.0f, 1.0f);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_channels(
        WlcSessionId id, WlcTextureId textureHandle, WlcTextureId maskHandle,
        int32_t channelMode, int32_t maskChannel,
        float x, float y, float width, float height, float rotationRadians, float opacity,
        float u0, float v0, float u1, float v1) {
    if (channelMode < 0 || channelMode > 3 || maskChannel < 0 || maskChannel > 3) {
        setLastError("Invalid channel interpretation; channelMode and maskChannel must be 0..3");
        return false;
    }
    return drawTextureRegionUvTintMaskPivot(id, textureHandle, maskHandle, maskChannel, channelMode,
            x, y, width, height, rotationRadians, 0.5f, 0.5f, opacity,
            1.0f, 1.0f, 1.0f, 1.0f, u0, v0, u1, v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_pivot(
        WlcSessionId id, WlcTextureId textureHandle,
        float x, float y, float width, float height, float rotationRadians,
        float opacity, float pivotX, float pivotY) {
    return drawTextureRegionUvTintMaskPivot(id, textureHandle, 0, 0, 0,
            x, y, width, height, rotationRadians, pivotX, pivotY, opacity,
            1.0f, 1.0f, 1.0f, 1.0f, 0.0f, 0.0f, 1.0f, 1.0f);
}


extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_fit(
        WlcSessionId id, WlcTextureId handle, float x, float y, float width, float height,
        float rotationRadians, float opacity, int fitMode) {
    clearLastError();
    if (fitMode < 0 || fitMode > 2 || !std::isfinite(x) || !std::isfinite(y) ||
            !std::isfinite(width) || !std::isfinite(height) ||
            !std::isfinite(rotationRadians) || !validChannel(opacity) ||
            x < 0.0f || y < 0.0f || width <= 0.0f || height <= 0.0f ||
            x + width > 1.0f || y + height > 1.0f) {
        setLastError("Invalid image-fit mode, compositor bounds, rotation, or opacity");
        return false;
    }
    uint32_t sourceWidth = 0, sourceHeight = 0;
    int32_t viewportWidth = 0, viewportHeight = 0;
    {
        std::lock_guard<std::mutex> lock(gSessionsMutex);
        RenderSession* session = findSessionLocked(id);
        if (!session || session->ownerThread != std::this_thread::get_id()) {
            setLastError("Invalid session or thread for image-fit draw");
            return false;
        }
        auto it = session->textures.find(handle);
        if (it == session->textures.end() || !it->second.width || !it->second.height) {
            setLastError("Unknown or empty texture handle for image-fit draw");
            return false;
        }
        sourceWidth = it->second.width;
        sourceHeight = it->second.height;
        viewportWidth = ANativeWindow_getWidth(session->window);
        viewportHeight = ANativeWindow_getHeight(session->window);
    }
    if (viewportWidth <= 0 || viewportHeight <= 0) {
        setLastError("Native window has invalid dimensions for image-fit draw");
        return false;
    }
    float drawX=x, drawY=y, drawWidth=width, drawHeight=height;
    float u0=0.0f, v0=0.0f, u1=1.0f, v1=1.0f;
    const float sourceAspect=static_cast<float>(sourceWidth)/static_cast<float>(sourceHeight);
    const float targetAspect=(width*static_cast<float>(viewportWidth))/(height*static_cast<float>(viewportHeight));
    if (fitMode==1) {
        if (sourceAspect>targetAspect) {
            drawHeight=width*static_cast<float>(viewportWidth)/(sourceAspect*static_cast<float>(viewportHeight));
            drawY=y+(height-drawHeight)*0.5f;
        } else {
            drawWidth=height*sourceAspect*static_cast<float>(viewportHeight)/static_cast<float>(viewportWidth);
            drawX=x+(width-drawWidth)*0.5f;
        }
    } else if (fitMode==2) {
        if (sourceAspect>targetAspect) {
            const float visible=targetAspect/sourceAspect, inset=(1.0f-visible)*0.5f;
            u0=inset; u1=1.0f-inset;
        } else {
            const float visible=sourceAspect/targetAspect, inset=(1.0f-visible)*0.5f;
            v0=inset; v1=1.0f-inset;
        }
    }
    return drawTextureRegionUvTintMaskPivot(id,handle,0,0,0,drawX,drawY,drawWidth,drawHeight,
            rotationRadians,0.5f,0.5f,opacity,1.0f,1.0f,1.0f,1.0f,u0,v0,u1,v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_uv_tint(
        WlcSessionId id, WlcTextureId handle, float x, float y, float width, float height,
        float rotationRadians, float opacity, float red, float green, float blue, float tintAlpha,
        float u0, float v0, float u1, float v1) {
    return wlc_graphics_texture_draw_region_uv_tint_mask(id, handle, 0, 0, x, y, width, height,
            rotationRadians, opacity, red, green, blue, tintAlpha, u0, v0, u1, v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_uv(
        WlcSessionId id, WlcTextureId handle, float x, float y, float width, float height,
        float rotationRadians, float opacity, float u0, float v0, float u1, float v1) {
    return wlc_graphics_texture_draw_region_uv_tint_mask(id, handle, 0, 0, x, y, width, height,
            rotationRadians, opacity, 1.0f, 1.0f, 1.0f, 1.0f, u0, v0, u1, v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_tint(
        WlcSessionId id, WlcTextureId handle, float x, float y, float width, float height,
        float rotationRadians, float opacity, float red, float green, float blue, float tintAlpha) {
    return wlc_graphics_texture_draw_region_uv_tint_mask(id, handle, 0, 0, x, y, width, height,
            rotationRadians, opacity, red, green, blue, tintAlpha, 0.0f, 0.0f, 1.0f, 1.0f);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_mask(
        WlcSessionId id, WlcTextureId textureHandle, WlcTextureId maskHandle,
        float x, float y, float width, float height, float rotationRadians,
        float opacity, float u0, float v0, float u1, float v1, int maskMode) {
    return wlc_graphics_texture_draw_region_uv_tint_mask(id, textureHandle, maskHandle, maskMode,
            x, y, width, height, rotationRadians, opacity, 1.0f, 1.0f, 1.0f, 1.0f,
            u0, v0, u1, v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_frame_end(WlcSessionId id) {
    clearLastError();
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for frame end");
        return false;
    }
    if (!session->frameActive) {
        setLastError("No active compositor frame to present");
        return false;
    }
    if (!session->renderTargetStack.empty()) {
        setLastError("Cannot present while a render target is still active");
        return false;
    }
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    glUseProgram(0);
    glDisable(GL_BLEND);
    glBindBuffer(GL_ARRAY_BUFFER, 0);
    const bool swapped = eglSwapBuffers(session->display, session->surface) == EGL_TRUE;
    session->frameActive = false;
    if (!swapped) {
        setEglError("eglSwapBuffers after compositor frame failed");
        return false;
    }
    glDisable(GL_BLEND);
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_delete(WlcSessionId id, WlcTextureId handle) {
    clearLastError(); std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) { setLastError("Invalid session or thread for texture delete"); return false; }
    if (session->frameActive) { setLastError("Texture deletion is not allowed during an active compositor frame"); return false; }
    auto it = session->textures.find(handle);
    if (it == session->textures.end()) { setLastError("Unknown independent texture handle"); return false; }
    if (eglMakeCurrent(session->display, session->surface, session->surface, session->context) != EGL_TRUE) { setEglError("eglMakeCurrent during texture delete failed"); return false; }
    auto framebuffer = session->renderTargets.find(handle);
    if (framebuffer != session->renderTargets.end() && it->second.isRenderTarget) {
        const bool poolHasRoom = session->renderTargetPool.size() < 4
                && session->renderTargetPoolBytes + it->second.bytes <= 32ULL * 1024ULL * 1024ULL;
        if (poolHasRoom) {
            RenderTargetPoolEntry pooled;
            pooled.textureId = it->second.glId;
            pooled.framebufferId = framebuffer->second;
            pooled.width = it->second.width;
            pooled.height = it->second.height;
            pooled.bytes = it->second.bytes;
            try {
                session->renderTargetPool.push_back(pooled);
                session->renderTargetPoolBytes += pooled.bytes;
            } catch (const std::bad_alloc&) {
                glDeleteFramebuffers(1, &framebuffer->second);
                if (it->second.glId) glDeleteTextures(1, &it->second.glId);
            }
        } else {
            glDeleteFramebuffers(1, &framebuffer->second);
            if (it->second.glId) glDeleteTextures(1, &it->second.glId);
        }
        session->renderTargets.erase(framebuffer);
    } else if (it->second.glId) {
        glDeleteTextures(1, &it->second.glId);
    }
    if (!checkGlError("Independent texture deletion failed")) return false;
    session->textureBytes -= it->second.bytes;
    session->textures.erase(it);
    gLiveIndependentTextures.fetch_sub(1);
    return true;
}

extern "C" WLC_GRAPHICS_API uint64_t wlc_graphics_live_texture_count(void) {
    return gLiveIndependentTextures.load();
}

extern "C" WLC_GRAPHICS_API uint32_t wlc_graphics_texture_count(WlcSessionId id) {
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) return 0;
    return static_cast<uint32_t>(session->textures.size());
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_get_stats(WlcSessionId id, WlcTextureId handle, uint32_t* width, uint32_t* height, uint64_t* allocations, uint64_t* updates) {
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) { setLastError("Invalid session or thread for texture stats"); return false; }
    auto it = session->textures.find(handle);
    if (it == session->textures.end()) { setLastError("Unknown independent texture handle"); return false; }
    if (width) *width = it->second.width;
    if (height) *height = it->second.height;
    if (allocations) *allocations = it->second.allocations;
    if (updates) *updates = it->second.updates;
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
        setLastError("Invalid direct RGBA buffer or dimensions");
        return JNI_FALSE;
    }
    const uint64_t required = static_cast<uint64_t>(width)
            * static_cast<uint64_t>(height) * 4U;
    if (required > 64U * 1024U * 1024U) {
        setLastError("RGBA buffer exceeds the 64 MiB upload limit");
        return JNI_FALSE;
    }
    const jlong capacity = env->GetDirectBufferCapacity(buffer);
    if (capacity < 0 || static_cast<uint64_t>(capacity) < required) {
        setLastError("RGBA upload requires a direct ByteBuffer with sufficient capacity");
        return JNI_FALSE;
    }
    auto* pixels = static_cast<const uint8_t*>(env->GetDirectBufferAddress(buffer));
    if (pixels == nullptr) {
        setLastError("Unable to access direct RGBA ByteBuffer memory");
        return JNI_FALSE;
    }
    return wlc_graphics_render_rgba(static_cast<WlcSessionId>(id), pixels,
            static_cast<uint32_t>(width), static_cast<uint32_t>(height))
            ? JNI_TRUE : JNI_FALSE;
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_chatwallcore_NativeGraphics_nativeGetTextureStats(
        JNIEnv* env, jclass /* clazz */, jlong id) {
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(static_cast<WlcSessionId>(id));
    if (session == nullptr) {
        setLastError("Texture stats requested for an unknown session");
        return env->NewStringUTF("unavailable");
    }
    char stats[192];
    std::snprintf(stats, sizeof(stats),
            "allocations=%llu updates=%llu size=%ux%u",
            static_cast<unsigned long long>(session->textureAllocations),
            static_cast<unsigned long long>(session->textureUpdates),
            session->textureWidth, session->textureHeight);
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
    if (!buffer || width <= 0 || height <= 0 || width > 8192 || height > 8192) { setLastError("Invalid independent texture upload arguments"); return JNI_FALSE; }
    const uint64_t required = static_cast<uint64_t>(width) * static_cast<uint64_t>(height) * 4ULL;
    if (required > kMaxTextureBytes) { setLastError("Independent texture upload exceeds 64 MiB"); return JNI_FALSE; }
    const jlong capacity = env->GetDirectBufferCapacity(buffer);
    if (capacity < 0 || static_cast<uint64_t>(capacity) < required) { setLastError("Independent texture upload requires a sufficiently large direct ByteBuffer"); return JNI_FALSE; }
    const auto* pixels = static_cast<const uint8_t*>(env->GetDirectBufferAddress(buffer));
    if (!pixels) { setLastError("Unable to access independent texture ByteBuffer"); return JNI_FALSE; }
    return wlc_graphics_texture_upload(static_cast<WlcSessionId>(id), static_cast<WlcTextureId>(handle), pixels, static_cast<uint32_t>(width), static_cast<uint32_t>(height)) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeUploadTextureFormat(JNIEnv* env, jclass, jlong id, jlong handle, jobject buffer, jint width, jint height, jint format) {
    if (!buffer || width <= 0 || height <= 0 || width > 8192 || height > 8192 || format < WLC_PIXEL_FORMAT_RGBA8 || format > WLC_PIXEL_FORMAT_RG8) { setLastError("Invalid independent texture upload arguments or format"); return JNI_FALSE; }
    const uint64_t bpp = format == WLC_PIXEL_FORMAT_RGBA8 ? 4ULL : format == WLC_PIXEL_FORMAT_RGB8 ? 3ULL : format == WLC_PIXEL_FORMAT_RG8 ? 2ULL : 1ULL;
    const uint64_t required = static_cast<uint64_t>(width) * static_cast<uint64_t>(height) * bpp;
    if (required > kMaxTextureBytes) { setLastError("Independent texture upload exceeds 64 MiB"); return JNI_FALSE; }
    const jlong capacity = env->GetDirectBufferCapacity(buffer);
    if (capacity < 0 || static_cast<uint64_t>(capacity) < required) { setLastError("Independent texture upload requires a sufficiently large direct ByteBuffer"); return JNI_FALSE; }
    const auto* pixels = static_cast<const uint8_t*>(env->GetDirectBufferAddress(buffer));
    if (!pixels) { setLastError("Unable to access independent texture ByteBuffer"); return JNI_FALSE; }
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
Java_com_chatwallcore_NativeGraphics_nativeTextureResourceStats(JNIEnv* env, jclass, jlong id, jlong handle) {
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(static_cast<WlcSessionId>(id));
    if (session == nullptr) return env->NewStringUTF("unavailable");
    auto it = session->textures.find(static_cast<WlcTextureId>(handle));
    if (it == session->textures.end()) return env->NewStringUTF("unavailable");
    const TextureResource& texture = it->second;
    const char* formatName = texture.format == WLC_PIXEL_FORMAT_RGBA8 ? "RGBA8"
            : texture.format == WLC_PIXEL_FORMAT_RGB8 ? "RGB8"
            : texture.format == WLC_PIXEL_FORMAT_R8 ? "R8" : "RG8";
    char stats[320];
    std::snprintf(stats, sizeof(stats),
            "texture=%llu size=%ux%u format=%s bytes=%llu allocations=%llu updates=%llu rt_allocations=%llu rt_reuses=%llu rt_pool_count=%llu rt_pool_bytes=%llu rt_active_bytes=%llu",
            static_cast<unsigned long long>(handle), texture.width, texture.height, formatName,
            static_cast<unsigned long long>(texture.bytes),
            static_cast<unsigned long long>(texture.allocations),
            static_cast<unsigned long long>(texture.updates),
            static_cast<unsigned long long>(session->renderTargetAllocations),
            static_cast<unsigned long long>(session->renderTargetReuses),
            static_cast<unsigned long long>(session->renderTargetPool.size()),
            static_cast<unsigned long long>(session->renderTargetPoolBytes),
            static_cast<unsigned long long>(session->textureBytes));
    return env->NewStringUTF(stats);
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_chatwallcore_NativeGraphics_nativeDetachSurface(
        JNIEnv* /* env */, jclass /* clazz */, jlong id) {
    return wlc_graphics_detach_surface(static_cast<WlcSessionId>(id))
            ? JNI_TRUE : JNI_FALSE;
}