#pragma once

#include <GLES2/gl2.h>

#include <cstdint>

class WlcGlesShaderManager;

struct WlcGlesTexturePipeline {
    WlcGlesShaderManager* shaderManager = nullptr;
    uint64_t shaderHandle = 0;
    GLuint shaderProgram = 0;
    GLuint vertexBuffer = 0;
    // Uses GL-native bottom-left UVs when copying between Render Targets.
    GLuint renderTargetVertexBuffer = 0;
    GLuint defaultTexture = 0;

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
};

struct WlcGlesTexturePipelineContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    void (*logMessage)(void* userData, const char* message) = nullptr;
    bool (*checkError)(void* userData, const char* operation) = nullptr;
    WlcGlesShaderManager* shaderManager = nullptr;
};

// Creates the session's standard textured-quad program and its fixed vertex
// buffer/default texture. The renderer's Shader Manager owns the program when supplied.
bool wlc_gles_texture_pipeline_ensure(
        const WlcGlesTexturePipelineContext& context,
        WlcGlesTexturePipeline* pipeline);

// Releases any partially or fully initialized pipeline objects.
void wlc_gles_texture_pipeline_destroy(WlcGlesTexturePipeline* pipeline);
