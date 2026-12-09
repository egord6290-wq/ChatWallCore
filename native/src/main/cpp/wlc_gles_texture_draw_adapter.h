#pragma once

#include "wlc_gles_texture_pipeline_adapter.h"

#include <GLES2/gl2.h>

struct WlcGlesTextureDrawContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    bool (*checkError)(void* userData, const char* operation) = nullptr;
};

// Executes the existing full-screen textured-quad presentation using the
// session-owned standard pipeline. The caller owns viewport and presentation.
bool wlc_gles_texture_draw_fullscreen(
        const WlcGlesTextureDrawContext& context,
        const WlcGlesTexturePipeline& pipeline,
        GLuint texture,
        const char* drawError);
