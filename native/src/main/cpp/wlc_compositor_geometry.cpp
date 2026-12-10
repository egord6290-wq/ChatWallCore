#include "wlc_compositor_geometry.h"

#include <cmath>

bool wlc_compositor_build_geometry(const WlcCompositorGeometryInput& input,
                                   float outputVertices[16]) noexcept {
    if (outputVertices == nullptr
            || !std::isfinite(input.x) || !std::isfinite(input.y)
            || !std::isfinite(input.width) || !std::isfinite(input.height)
            || !std::isfinite(input.rotationRadians)
            || !std::isfinite(input.pivotX) || !std::isfinite(input.pivotY)
            || !std::isfinite(input.u0) || !std::isfinite(input.v0)
            || !std::isfinite(input.u1) || !std::isfinite(input.v1)
            || input.x < 0.0f || input.y < 0.0f
            || input.width <= 0.0f || input.height <= 0.0f
            || input.x + input.width > 1.0f || input.y + input.height > 1.0f
            || input.pivotX < 0.0f || input.pivotX > 1.0f
            || input.pivotY < 0.0f || input.pivotY > 1.0f
            || input.u0 < 0.0f || input.v0 < 0.0f
            || input.u1 > 1.0f || input.v1 > 1.0f
            || input.u1 <= input.u0 || input.v1 <= input.v0) {
        return false;
    }

    const float left = -1.0f + 2.0f * input.x;
    const float right = -1.0f + 2.0f * (input.x + input.width);
    const float top = 1.0f - 2.0f * input.y;
    const float bottom = 1.0f - 2.0f * (input.y + input.height);
    const float centerX = left + (right - left) * input.pivotX;
    const float centerY = top + (bottom - top) * input.pivotY;
    const float cosine = std::cos(input.rotationRadians);
    const float sine = std::sin(input.rotationRadians);
    const float corners[8] = {
        left, bottom, right, bottom, left, top, right, top
    };
    const float vTop = input.flipV ? input.v0 : input.v1;
    const float vBottom = input.flipV ? input.v1 : input.v0;
    const float uv[8] = {
        input.u0, vTop, input.u1, vTop,
        input.u0, vBottom, input.u1, vBottom
    };

    for (int i = 0; i < 4; ++i) {
        const float dx = corners[i * 2] - centerX;
        const float dy = corners[i * 2 + 1] - centerY;
        outputVertices[i * 4] = centerX + dx * cosine - dy * sine;
        outputVertices[i * 4 + 1] = centerY + dx * sine + dy * cosine;
        outputVertices[i * 4 + 2] = uv[i * 2];
        outputVertices[i * 4 + 3] = uv[i * 2 + 1];
    }
    return true;
}
