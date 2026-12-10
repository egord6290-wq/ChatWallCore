#include "wlc_gles_frame_adapter.h"

#include "wlc_gles_buffer.h"
#include "wlc_gles_framebuffer.h"
#include "wlc_gles_pass_state_adapter.h"
#include "wlc_gles_program.h"
#include "wlc_gles_state.h"

#include <GLES2/gl2.h>

namespace {

bool hasErrorContract(const WlcGlesFrameContext& context) {
    return context.setError != nullptr && context.checkError != nullptr;
}

void setError(const WlcGlesFrameContext& context, const char* message) {
    if (context.setError != nullptr) {
        context.setError(context.userData, message);
    }
}

bool checkError(const WlcGlesFrameContext& context, const char* operation) {
    return context.checkError != nullptr
            && context.checkError(context.userData, operation);
}

}  // namespace

bool wlc_gles_frame_clear_surface(
        const WlcGlesFrameContext& context,
        int32_t width, int32_t height,
        float red, float green, float blue, float alpha) {
    if (!hasErrorContract(context) || context.clearErrors == nullptr) {
        setError(context, "GLES frame adapter has no complete clear error contract");
        return false;
    }
    if (width <= 0 || height <= 0) {
        setError(context, "GLES frame adapter received invalid clear dimensions");
        return false;
    }

    // Preserve the standalone clear path's stale-error isolation and check
    // each state/clear command independently before the platform swap.
    if (!context.clearErrors(context.userData)) return false;
    wlc_gles_viewport(0, 0, width, height);
    if (!checkError(context, "glViewport failed")) return false;
    wlc_gles_clear_color(red, green, blue, alpha);
    if (!checkError(context, "glClearColor failed")) return false;
    wlc_gles_clear(GL_COLOR_BUFFER_BIT);
    return checkError(context, "glClear failed");
}

bool wlc_gles_frame_begin(
        const WlcGlesFrameContext& context,
        int32_t width, int32_t height,
        float red, float green, float blue, float alpha) {
    if (!hasErrorContract(context)) {
        setError(context, "GLES frame adapter has no GL error callback");
        return false;
    }
    if (width <= 0 || height <= 0) {
        setError(context, "GLES frame adapter received invalid frame dimensions");
        return false;
    }

    const WlcGlesPassStateContext stateContext{
        context.userData, context.setError, context.checkError};
    return wlc_gles_pass_state_begin_target(stateContext, 0,
            static_cast<uint32_t>(width), static_cast<uint32_t>(height),
            red, green, blue, alpha, "Compositor frame begin failed");
}

void wlc_gles_frame_prepare_present() {
    wlc_gles_framebuffer_bind(0);
    wlc_gles_program_use(0);
    wlc_gles_disable(GL_BLEND);
    wlc_gles_buffer_bind(GL_ARRAY_BUFFER, 0);
}

void wlc_gles_frame_finish_present() {
    wlc_gles_disable(GL_BLEND);
}
