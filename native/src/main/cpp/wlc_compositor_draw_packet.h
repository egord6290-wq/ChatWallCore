#pragma once

#include "wlc_compositor_geometry.h"
#include "wlc_compositor_mask_policy.h"
#include "wlc_compositor_policy.h"

struct WlcCompositorDrawPacketInput {
    WlcCompositorGeometryInput geometry{};
    WlcCompositorMaskInput mask{};
    int blendMode = 0;
    bool sourcePremultiplied = false;
    bool destinationIsRenderTarget = false;
    float opacity = 1.0f;
    float tintRed = 1.0f;
    float tintGreen = 1.0f;
    float tintBlue = 1.0f;
    float tintAlpha = 1.0f;
};

struct WlcCompositorDrawPacket {
    float vertices[16]{};
    WlcCompositorMaskPolicy mask{};
    WlcCompositorBlendPolicy blend{};
    float opacity = 1.0f;
    float tintRed = 1.0f;
    float tintGreen = 1.0f;
    float tintBlue = 1.0f;
    float tintAlpha = 1.0f;
};

// Resolves all backend-neutral state for one layer draw atomically.
// Texture lookup, GPU handles, thread ownership and command emission remain
// responsibilities of the graphics backend.
bool wlc_compositor_build_draw_packet(const WlcCompositorDrawPacketInput& input,
                                      WlcCompositorDrawPacket* output) noexcept;
