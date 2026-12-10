#pragma once

#include "wlc_gles_texture_pipeline_adapter.h"

#include <cstdint>

#include <GLES2/gl2.h>

struct WlcGlesTextureDrawContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    bool (*checkError)(void* userData, const char* operation) = nullptr;
};

// Executes the existing full-screen textured-quad presentation using the
// session-owned standard pipeline. Viewport dimensions are supplied by the
// graphics core; EGL presentation remains the caller's responsibility.
bool wlc_gles_texture_draw_fullscreen(
        const WlcGlesTextureDrawContext& context,
        const WlcGlesTexturePipeline& pipeline,
        GLuint texture,
        int32_t viewportWidth,
        int32_t viewportHeight,
        const char* drawError,
        bool sourceIsRenderTarget = false);
