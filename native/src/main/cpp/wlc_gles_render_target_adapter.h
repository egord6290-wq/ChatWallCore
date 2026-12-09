#pragma once

#include <GLES2/gl2.h>
#include <cstdint>

struct WlcGlesRenderTargetContext {
    void* userData = nullptr;
    void (*setError)(void*, const char*) = nullptr;
    bool (*checkError)(void*, const char*) = nullptr;
};

struct WlcGlesRenderTargetObjects {
    GLuint textureId = 0;
    GLuint framebufferId = 0;
};

bool wlc_gles_render_target_create(const WlcGlesRenderTargetContext& context,
        uint32_t width, uint32_t height, WlcGlesRenderTargetObjects* output);
void wlc_gles_render_target_destroy(const WlcGlesRenderTargetObjects& objects);
bool wlc_gles_render_target_begin(const WlcGlesRenderTargetContext& context,
        GLuint framebuffer, uint32_t width, uint32_t height,
        float red, float green, float blue, float alpha);
bool wlc_gles_render_target_restore(const WlcGlesRenderTargetContext& context,
        GLuint framebuffer, int32_t width, int32_t height);
