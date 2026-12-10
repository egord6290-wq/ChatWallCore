#pragma once

#include <GLES2/gl2.h>

#include <cstdint>

class WlcGlesShaderManager;

// Per-session GLES resources for the separable Gaussian blur pipeline.
// The graphics session owns this state and its lifetime; the adapter performs
// the GLES commands and stores the per-session shader locations.
struct WlcGlesBlurState {
    WlcGlesShaderManager* shaderManager = nullptr;
    uint64_t shaderHandle = 0;
    GLuint framebuffer = 0;
    GLuint texture = 0;
    GLint positionAttribute = -1;
    GLint texCoordAttribute = -1;
    GLint samplerUniform = -1;
    GLint texelSizeUniform = -1;
    GLint directionUniform = -1;
    GLint radiusUniform = -1;
    GLint weightsUniform = -1;
    uint32_t width = 0;
    uint32_t height = 0;
};

struct WlcGlesBlurContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    bool (*checkError)(void* userData, const char* operation) = nullptr;
    WlcGlesShaderManager* shaderManager = nullptr;
    void (*logMessage)(void* userData, const char* message) = nullptr;
};

struct WlcGlesBlurTimings {
    double programMs = 0.0;
    double passesMs = 0.0;
    int32_t iterations = 0;
};

// Scratch storage can be resized independently from the cached shader program.
void wlc_gles_blur_scratch_destroy(WlcGlesBlurState* state);
bool wlc_gles_blur_scratch_create(const WlcGlesBlurContext& context,
                                 WlcGlesBlurState* state,
                                 uint32_t width, uint32_t height);
void wlc_gles_blur_destroy(const WlcGlesBlurContext& context, WlcGlesBlurState* state);

// Runs the existing separable 13-tap Gaussian pipeline against an independent
// RGBA8 texture. The caller owns validation, memory admission, context/thread
// activation, and the destination texture's update accounting.
bool wlc_gles_blur_execute(const WlcGlesBlurContext& context,
                           WlcGlesBlurState* state,
                           GLuint sourceTexture,
                           GLuint vertexBuffer,
                           uint32_t width, uint32_t height,
                           int32_t radius,
                           int32_t viewportWidth, int32_t viewportHeight,
                           WlcGlesBlurTimings* timings);

 
// Executes a destination-preserving separable Gaussian pass. The caller supplies
// ResourceManager-owned scratch and output targets; source is never attached.
bool wlc_gles_blur_execute_to_target(const WlcGlesBlurContext& context,
                                     WlcGlesBlurState* state,
                                     GLuint sourceTexture,
                                     GLuint vertexBuffer,
                                     uint32_t width, uint32_t height,
                                     int32_t radius,
                                     GLuint scratchTexture,
                                     GLuint scratchFramebuffer,
                                     GLuint outputTexture,
                                     GLuint outputFramebuffer);
