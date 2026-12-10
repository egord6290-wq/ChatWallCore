#pragma once

struct WlcCompositorGeometryInput {
    float x = 0.0f;
    float y = 0.0f;
    float width = 0.0f;
    float height = 0.0f;
    float rotationRadians = 0.0f;
    float pivotX = 0.5f;
    float pivotY = 0.5f;
    float u0 = 0.0f;
    float v0 = 0.0f;
    float u1 = 1.0f;
    float v1 = 1.0f;
    bool flipV = false;
};

// Produces interleaved clip-space XY + UV vertices in triangle-strip order.
// This is pure geometry policy and has no graphics API dependency.
bool wlc_compositor_build_geometry(const WlcCompositorGeometryInput& input,
                                   float outputVertices[16]) noexcept;
