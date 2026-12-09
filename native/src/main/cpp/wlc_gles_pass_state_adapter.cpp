#include "wlc_gles_pass_state_adapter.h"

#include "wlc_gles_framebuffer.h"
#include "wlc_gles_state.h"

namespace {

bool hasErrorContract(const WlcGlesPassStateContext& context) {
    return context.setError != nullptr && context.checkError != nullptr;
}

void setError(const WlcGlesPassStateContext& context, const char* message) {
    if (context.setError != nullptr) {
        context.setError(context.userData, message);
    }
}

bool checkError(const WlcGlesPassStateContext& context, const char* operation) {
    return context.checkError != nullptr
            && context.checkError(context.userData, operation);
}

bool validDimensions(uint32_t width, uint32_t height) {
    return width != 0 && height != 0;
}

}  // namespace

bool wlc_gles_pass_state_begin_target(
        const WlcGlesPassStateContext& context,
        GLuint framebuffer,
        uint32_t width, uint32_t height,
        float red, float green, float blue, float alpha,
        const char* errorOperation) {
    if (!hasErrorContract(context)) {
        setError(context, "GLES pass-state adapter has no GL error callback");
        return false;
    }
    if (!validDimensions(width, height)) {
        setError(context, "GLES pass-state adapter received invalid target dimensions");
        return false;
    }

    wlc_gles_framebuffer_bind(framebuffer);
    wlc_gles_viewport(0, 0, static_cast<GLsizei>(width), static_cast<GLsizei>(height));
    wlc_gles_disable(GL_BLEND);
    wlc_gles_clear_color(red, green, blue, alpha);
    wlc_gles_clear(GL_COLOR_BUFFER_BIT);
    return checkError(context, errorOperation == nullptr
            ? "GLES render-pass begin failed" : errorOperation);
}

bool wlc_gles_pass_state_restore_target(
        const WlcGlesPassStateContext& context,
        GLuint framebuffer,
        uint32_t width, uint32_t height,
        bool disableBlend,
        const char* errorOperation) {
    if (!hasErrorContract(context)) {
        setError(context, "GLES pass-state adapter has no GL error callback");
        return false;
    }
    if (!validDimensions(width, height)) {
        setError(context, "GLES pass-state adapter received invalid restore dimensions");
        return false;
    }

    wlc_gles_framebuffer_bind(framebuffer);
    wlc_gles_viewport(0, 0, static_cast<GLsizei>(width), static_cast<GLsizei>(height));
    if (disableBlend) {
        wlc_gles_disable(GL_BLEND);
    }
    return checkError(context, errorOperation == nullptr
            ? "GLES render-pass restore failed" : errorOperation);
}
