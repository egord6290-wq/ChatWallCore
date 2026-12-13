#include "wlc_gles_external_texture_adapter.h"

#include "wlc_gles_shader.h"

#include <GLES2/gl2ext.h>
#include <GLES3/gl3.h>
#include <EGL/egl.h>

#include <cstdio>
#include <cstring>

namespace {

constexpr GLenum kTextureExternalOes = GL_TEXTURE_EXTERNAL_OES;

void setError(const WlcGlesExternalTextureContext& context, const char* message) {
    if (context.setError != nullptr) context.setError(context.userData, message);
}

bool checkError(const WlcGlesExternalTextureContext& context, const char* operation) {
    return context.checkError != nullptr
            && context.checkError(context.userData, operation);
}

bool extensionAvailable(bool es3, const char* required) {
    if (required == nullptr || required[0] == '\0') return false;
    if (es3) {
        typedef const GLubyte* (*GetStringiProc)(GLenum, GLuint);
        const GetStringiProc getStringi = reinterpret_cast<GetStringiProc>(
                eglGetProcAddress("glGetStringi"));
        if (getStringi == nullptr) return false;
        GLint count = 0;
        glGetIntegerv(GL_NUM_EXTENSIONS, &count);
        for (GLint i = 0; i < count; ++i) {
            const GLubyte* value = getStringi(GL_EXTENSIONS, static_cast<GLuint>(i));
            if (value != nullptr && std::strcmp(
                    reinterpret_cast<const char*>(value), required) == 0) return true;
        }
        return false;
    }
    const GLubyte* raw = glGetString(GL_EXTENSIONS);
    if (raw == nullptr) return false;
    const char* cursor = reinterpret_cast<const char*>(raw);
    const size_t requiredLength = std::strlen(required);
    while ((cursor = std::strstr(cursor, required)) != nullptr) {
        const bool left = cursor == reinterpret_cast<const char*>(raw)
                || cursor[-1] == ' ';
        const char rightValue = cursor[requiredLength];
        const bool right = rightValue == '\0' || rightValue == ' ';
        if (left && right) return true;
        cursor += requiredLength;
    }
    return false;
}

}  // namespace

bool wlc_gles_external_texture_ensure(
        const WlcGlesExternalTextureContext& context,
        WlcGlesExternalTexturePipeline* pipeline) {
    if (pipeline == nullptr || context.setError == nullptr
            || context.checkError == nullptr) {
        setError(context, "Invalid external-texture pipeline context or output");
        return false;
    }
    if (pipeline->initialized) return true;

    const bool useEs3Shader = context.supportsEs3
            && extensionAvailable(true, "GL_OES_EGL_image_external_essl3");
    const bool baseExternalAvailable = extensionAvailable(
            context.supportsEs3, "GL_OES_EGL_image_external");
    if (!useEs3Shader && !baseExternalAvailable) {
        setError(context, "Required OES external-image shader extension is unavailable");
        return false;
    }

    static const char* vertexEs2 =
        "attribute vec2 aPosition;\n"
        "attribute vec2 aTexCoord;\n"
        "varying vec2 vTexCoord;\n"
        "void main(){ gl_Position=vec4(aPosition,0.0,1.0); vTexCoord=aTexCoord; }";
    static const char* fragmentEs2 =
        "#extension GL_OES_EGL_image_external : require\n"
        "precision mediump float;\n"
        "varying vec2 vTexCoord;\n"
        "uniform samplerExternalOES uTexture;\n"
        "uniform mat4 uTextureMatrix;\n"
        "void main(){ vec4 p=uTextureMatrix*vec4(vTexCoord,0.0,1.0); gl_FragColor=texture2D(uTexture,p.xy); }";
    static const char* vertexEs3 =
        "#version 300 es\n"
        "in vec2 aPosition;\n"
        "in vec2 aTexCoord;\n"
        "out vec2 vTexCoord;\n"
        "void main(){ gl_Position=vec4(aPosition,0.0,1.0); vTexCoord=aTexCoord; }";
    static const char* fragmentEs3 =
        "#version 300 es\n"
        "#extension GL_OES_EGL_image_external_essl3 : require\n"
        "precision mediump float;\n"
        "in vec2 vTexCoord;\n"
        "out vec4 fragColor;\n"
        "uniform samplerExternalOES uTexture;\n"
        "uniform mat4 uTextureMatrix;\n"
        "void main(){ vec4 p=uTextureMatrix*vec4(vTexCoord,0.0,1.0); fragColor=texture(uTexture,p.xy); }";

    char diagnostic[512] = {};
    pipeline->program = wlc_gles_build_program(
            useEs3Shader ? vertexEs3 : vertexEs2,
            useEs3Shader ? fragmentEs3 : fragmentEs2,
            diagnostic, sizeof(diagnostic));
    if (pipeline->program == 0) {
        setError(context, diagnostic[0] == '\0'
                ? "External-image shader compilation failed" : diagnostic);
        return false;
    }

    pipeline->positionAttribute = glGetAttribLocation(pipeline->program, "aPosition");
    pipeline->texCoordAttribute = glGetAttribLocation(pipeline->program, "aTexCoord");
    pipeline->samplerUniform = glGetUniformLocation(pipeline->program, "uTexture");
    pipeline->transformUniform = glGetUniformLocation(pipeline->program, "uTextureMatrix");
    if (pipeline->positionAttribute < 0 || pipeline->texCoordAttribute < 0
            || pipeline->samplerUniform < 0 || pipeline->transformUniform < 0) {
        setError(context, "External-image shader has incomplete bindings");
        wlc_gles_external_texture_pipeline_destroy(pipeline);
        return false;
    }

    static const GLfloat vertices[] = {
        -1.0f, -1.0f, 0.0f, 0.0f,
         1.0f, -1.0f, 1.0f, 0.0f,
        -1.0f,  1.0f, 0.0f, 1.0f,
         1.0f,  1.0f, 1.0f, 1.0f
    };
    glGenBuffers(1, &pipeline->vertexBuffer);
    if (pipeline->vertexBuffer == 0) {
        setError(context, "Unable to allocate external-image quad buffer");
        wlc_gles_external_texture_pipeline_destroy(pipeline);
        return false;
    }
    glBindBuffer(GL_ARRAY_BUFFER, pipeline->vertexBuffer);
    glBufferData(GL_ARRAY_BUFFER, sizeof(vertices), vertices, GL_STATIC_DRAW);
    glBindBuffer(GL_ARRAY_BUFFER, 0);
    if (!checkError(context, "External-image pipeline initialization failed")) {
        wlc_gles_external_texture_pipeline_destroy(pipeline);
        return false;
    }
    pipeline->initialized = true;
    return true;
}

GLuint wlc_gles_external_texture_create(
        const WlcGlesExternalTextureContext& context) {
    if (context.setError == nullptr || context.checkError == nullptr) return 0;
    glActiveTexture(GL_TEXTURE0);
    GLuint texture = 0;
    glGenTextures(1, &texture);
    if (texture == 0) {
        setError(context, "Unable to allocate external OES texture name");
        return 0;
    }
    glBindTexture(kTextureExternalOes, texture);
    glTexParameteri(kTextureExternalOes, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(kTextureExternalOes, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(kTextureExternalOes, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(kTextureExternalOes, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    // Keep this target bound until the Java owner constructs SurfaceTexture(texName).
    // Android requires the supplied GL_TEXTURE_EXTERNAL_OES name to be bound at construction.
    if (!checkError(context, "External OES texture allocation failed")) {
        glDeleteTextures(1, &texture);
        return 0;
    }
    return texture;
}

bool wlc_gles_external_texture_copy(
        const WlcGlesExternalTextureContext& context,
        const WlcGlesExternalTexturePipeline& pipeline,
        GLuint externalTexture, GLuint framebuffer,
        uint32_t width, uint32_t height,
        int32_t parentWidth, int32_t parentHeight,
        const float transform[16]) {
    if (!pipeline.initialized || pipeline.program == 0 || pipeline.vertexBuffer == 0
            || externalTexture == 0 || framebuffer == 0 || width == 0 || height == 0
            || parentWidth <= 0 || parentHeight <= 0 || transform == nullptr) {
        setError(context, "Invalid external-image copy arguments");
        return false;
    }

    glBindFramebuffer(GL_FRAMEBUFFER, framebuffer);
    glViewport(0, 0, static_cast<GLsizei>(width), static_cast<GLsizei>(height));
    glDisable(GL_BLEND);
    glUseProgram(pipeline.program);
    glBindBuffer(GL_ARRAY_BUFFER, pipeline.vertexBuffer);
    glEnableVertexAttribArray(static_cast<GLuint>(pipeline.positionAttribute));
    glEnableVertexAttribArray(static_cast<GLuint>(pipeline.texCoordAttribute));
    glVertexAttribPointer(static_cast<GLuint>(pipeline.positionAttribute), 2,
            GL_FLOAT, GL_FALSE, 4 * static_cast<GLsizei>(sizeof(GLfloat)), nullptr);
    glVertexAttribPointer(static_cast<GLuint>(pipeline.texCoordAttribute), 2,
            GL_FLOAT, GL_FALSE, 4 * static_cast<GLsizei>(sizeof(GLfloat)),
            reinterpret_cast<const void*>(2 * sizeof(GLfloat)));
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(kTextureExternalOes, externalTexture);
    glUniform1i(pipeline.samplerUniform, 0);
    glUniformMatrix4fv(pipeline.transformUniform, 1, GL_FALSE, transform);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);

    glDisableVertexAttribArray(static_cast<GLuint>(pipeline.positionAttribute));
    glDisableVertexAttribArray(static_cast<GLuint>(pipeline.texCoordAttribute));
    glBindBuffer(GL_ARRAY_BUFFER, 0);
    glBindTexture(kTextureExternalOes, 0);
    glUseProgram(0);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    glViewport(0, 0, parentWidth, parentHeight);
    glActiveTexture(GL_TEXTURE0);
    glDisable(GL_BLEND);
    return checkError(context, "External-image frame conversion failed");
}

void wlc_gles_external_texture_delete(GLuint texture) {
    if (texture != 0) glDeleteTextures(1, &texture);
}

void wlc_gles_external_texture_pipeline_destroy(
        WlcGlesExternalTexturePipeline* pipeline) {
    if (pipeline == nullptr) return;
    if (pipeline->program != 0) glDeleteProgram(pipeline->program);
    if (pipeline->vertexBuffer != 0) glDeleteBuffers(1, &pipeline->vertexBuffer);
    *pipeline = {};
    pipeline->positionAttribute = -1;
    pipeline->texCoordAttribute = -1;
    pipeline->samplerUniform = -1;
    pipeline->transformUniform = -1;
}
