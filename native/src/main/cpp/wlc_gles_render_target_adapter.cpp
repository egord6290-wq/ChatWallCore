#include "wlc_gles_render_target_adapter.h"

#include "wlc_gles_framebuffer.h"
#include "wlc_gles_pass_state_adapter.h"
#include "wlc_gles_texture.h"

#include <limits>

namespace {
void setError(const WlcGlesRenderTargetContext& context, const char* message) {
    if (context.setError != nullptr) context.setError(context.userData, message);
}

bool validContext(const WlcGlesRenderTargetContext& context) {
    return context.setError != nullptr && context.checkError != nullptr;
}

bool checkError(const WlcGlesRenderTargetContext& context, const char* operation) {
    return context.checkError != nullptr
            && context.checkError(context.userData, operation);
}
}

bool wlc_gles_render_target_create(const WlcGlesRenderTargetContext& context,
        uint32_t width, uint32_t height, WlcGlesRenderTargetObjects* output) {
    if (!validContext(context)) return false;
    if (output == nullptr || width == 0 || height == 0) return false;
    const uint32_t maxDimension = static_cast<uint32_t>(
            std::numeric_limits<GLsizei>::max());
    if (width > maxDimension || height > maxDimension) {
        setError(context, "Render-target dimensions exceed GLES limits");
        return false;
    }
    WlcGlesRenderTargetObjects objects{};
    objects.textureId = wlc_gles_texture_create(WlcTextureSampling{});
    if (objects.textureId == 0) {
        setError(context, "glGenTextures failed for render target");
        return false;
    }
    wlc_gles_texture_allocate(GL_RGBA, static_cast<GLsizei>(width),
            static_cast<GLsizei>(height), GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
    if (!checkError(context, "Render-target texture allocation failed")) {
        wlc_gles_texture_delete(objects.textureId);
        return false;
    }
    objects.framebufferId = wlc_gles_framebuffer_create();
    if (objects.framebufferId == 0) {
        wlc_gles_texture_delete(objects.textureId);
        setError(context, "glGenFramebuffers failed for render target");
        return false;
    }
    wlc_gles_framebuffer_bind(objects.framebufferId);
    wlc_gles_framebuffer_attach_texture(objects.textureId);
    const GLenum status = wlc_gles_framebuffer_status();
    wlc_gles_framebuffer_bind(0);
    wlc_gles_texture_bind(GL_TEXTURE_2D, 0);
    if (status != GL_FRAMEBUFFER_COMPLETE
            || !checkError(context, "Render-target framebuffer setup failed")) {
        wlc_gles_render_target_destroy(objects);
        if (status != GL_FRAMEBUFFER_COMPLETE) {
            setError(context, "Render-target framebuffer is incomplete");
        }
        return false;
    }
    *output = objects;
    return true;
}

void wlc_gles_render_target_destroy(const WlcGlesRenderTargetObjects& objects) {
    if (objects.framebufferId != 0) wlc_gles_framebuffer_delete(objects.framebufferId);
    if (objects.textureId != 0) wlc_gles_texture_delete(objects.textureId);
}

bool wlc_gles_render_target_begin(const WlcGlesRenderTargetContext& context,
        GLuint framebuffer, uint32_t width, uint32_t height,
        float red, float green, float blue, float alpha) {
    if (!validContext(context)) return false;
    if (framebuffer == 0 || width == 0 || height == 0) return false;
    const uint32_t maxDimension = static_cast<uint32_t>(
            std::numeric_limits<GLsizei>::max());
    if (width > maxDimension || height > maxDimension) {
        setError(context, "Render-target dimensions exceed GLES limits");
        return false;
    }
    const WlcGlesPassStateContext stateContext{
        context.userData, context.setError, context.checkError};
    return wlc_gles_pass_state_begin_target(stateContext, framebuffer,
            width, height, red, green, blue, alpha,
            "Render-target begin/clear failed");
}

bool wlc_gles_render_target_restore(const WlcGlesRenderTargetContext& context,
        GLuint framebuffer, int32_t width, int32_t height) {
    if (!validContext(context)) return false;
    if (width <= 0 || height <= 0) return false;
    const WlcGlesPassStateContext stateContext{
        context.userData, context.setError, context.checkError};
    return wlc_gles_pass_state_restore_target(stateContext, framebuffer,
            static_cast<uint32_t>(width), static_cast<uint32_t>(height), true,
            "Render-target restore failed");
}
