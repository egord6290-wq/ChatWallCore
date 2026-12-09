#pragma once

#include <cstdint>

struct WlcGlesFrameContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    bool (*checkError)(void* userData, const char* operation) = nullptr;
    void (*clearErrors)(void* userData) = nullptr;
};

// Clears the standalone surface before the platform presentation step.
bool wlc_gles_frame_clear_surface(
        const WlcGlesFrameContext& context,
        int32_t width, int32_t height,
        float red, float green, float blue, float alpha);

// Initializes the default framebuffer and clear state for a compositor frame.
bool wlc_gles_frame_begin(
        const WlcGlesFrameContext& context,
        int32_t width, int32_t height,
        float red, float green, float blue, float alpha);

// Releases transient GLES bindings before the platform buffer swap.
void wlc_gles_frame_prepare_present();

// Preserves the existing post-present blend-state cleanup.
void wlc_gles_frame_finish_present();
