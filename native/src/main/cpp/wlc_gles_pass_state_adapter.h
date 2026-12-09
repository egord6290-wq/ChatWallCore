#pragma once

#include <GLES2/gl2.h>

#include <cstdint>

// Shared explicit state transitions for beginning and restoring a render pass.
// The caller must own the current GLES context and render thread.
struct WlcGlesPassStateContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    bool (*checkError)(void* userData, const char* operation) = nullptr;
};

// Binds a target, applies its viewport, disables blending, and clears it.
// Framebuffer zero is valid for the default surface target.
bool wlc_gles_pass_state_begin_target(
        const WlcGlesPassStateContext& context,
        GLuint framebuffer,
        uint32_t width, uint32_t height,
        float red, float green, float blue, float alpha,
        const char* errorOperation);

// Restores a parent/default target and viewport. Blend reset is explicit so
// callers preserve the exact state contract of their existing path.
bool wlc_gles_pass_state_restore_target(
        const WlcGlesPassStateContext& context,
        GLuint framebuffer,
        uint32_t width, uint32_t height,
        bool disableBlend,
        const char* errorOperation);
