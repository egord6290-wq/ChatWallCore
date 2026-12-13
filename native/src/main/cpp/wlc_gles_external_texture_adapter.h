#pragma once

#include <GLES2/gl2.h>
#include <cstdint>

struct WlcGlesExternalTexturePipeline {
    GLuint program = 0;
    GLuint vertexBuffer = 0;
    GLint positionAttribute = -1;
    GLint texCoordAttribute = -1;
    GLint samplerUniform = -1;
    GLint transformUniform = -1;
    bool initialized = false;
};

struct WlcGlesExternalTextureContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    bool (*checkError)(void* userData, const char* operation) = nullptr;
    bool supportsEs3 = false;
};

// Creates the private OES sampling pipeline. It never exposes an OES name as a
// normal WlcTextureId; frames are copied into an ordinary RGBA render target.
bool wlc_gles_external_texture_ensure(
        const WlcGlesExternalTextureContext& context,
        WlcGlesExternalTexturePipeline* pipeline);

// Allocates a GL_TEXTURE_EXTERNAL_OES name for an Android SurfaceTexture.
GLuint wlc_gles_external_texture_create(
        const WlcGlesExternalTextureContext& context);

// Copies the newest SurfaceTexture image into an Engine-owned RGBA framebuffer.
// The caller has already made the owning EGL context current and called
// SurfaceTexture.updateTexImage() on that same render thread.
bool wlc_gles_external_texture_copy(
        const WlcGlesExternalTextureContext& context,
        const WlcGlesExternalTexturePipeline& pipeline,
        GLuint externalTexture, GLuint framebuffer,
        uint32_t width, uint32_t height,
        int32_t parentWidth, int32_t parentHeight,
        const float transform[16]);

void wlc_gles_external_texture_delete(GLuint texture);
void wlc_gles_external_texture_pipeline_destroy(
        WlcGlesExternalTexturePipeline* pipeline);
