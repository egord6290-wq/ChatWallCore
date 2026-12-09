#include "wlc_compositor_geometry.h"
#include "wlc_compositor_mask_policy.h"

#include <cmath>

namespace {
bool near(float a, float b) {
    return std::fabs(a - b) < 0.00001f;
}
}

bool wlc_compositor_geometry_mask_smoke_test() {
    WlcCompositorGeometryInput input{};
    input.x = 0.25f;
    input.y = 0.25f;
    input.width = 0.5f;
    input.height = 0.5f;
    input.pivotX = 0.5f;
    input.pivotY = 0.5f;
    float vertices[16]{};
    if (!wlc_compositor_build_geometry(input, vertices)) return false;
    if (!near(vertices[0], -0.5f) || !near(vertices[1], -0.5f)
            || !near(vertices[2], 0.0f) || !near(vertices[3], 1.0f)
            || !near(vertices[4], 0.5f) || !near(vertices[5], -0.5f)) return false;

    input.flipV = true;
    if (!wlc_compositor_build_geometry(input, vertices)) return false;
    if (!near(vertices[1], -0.5f) || !near(vertices[3], -0.5f)) return false;

    input.rotationRadians = 1.57079632679f;
    if (!wlc_compositor_build_geometry(input, vertices)) return false;
    if (!near(vertices[0], 0.5f) || !near(vertices[1], -0.5f)) return false;

    input.x = -0.1f;
    if (wlc_compositor_build_geometry(input, vertices)) return false;
    input.x = 0.25f;
    input.pivotX = 1.1f;
    if (wlc_compositor_build_geometry(input, vertices)) return false;
    input.pivotX = 0.5f;
    input.u1 = input.u0;
    if (wlc_compositor_build_geometry(input, vertices)) return false;
    if (wlc_compositor_build_geometry(input, nullptr)) return false;

    WlcCompositorMaskInput mask{};
    WlcCompositorMaskPolicy policy{};
    if (!wlc_compositor_build_mask_policy(mask, &policy)) return false;
    if (policy.firstEnabled || policy.secondEnabled || policy.channelMode != 0) return false;

    for (int first = 0; first <= 3; ++first) {
        for (int second = 0; second <= 3; ++second) {
            for (int combine = 0; combine <= 3; ++combine) {
                mask.firstEnabled = true;
                mask.secondEnabled = true;
                mask.firstMode = first;
                mask.secondMode = second;
                mask.combineMode = combine;
                mask.channelMode = combine;
                if (!wlc_compositor_build_mask_policy(mask, &policy)) return false;
                if (!policy.firstEnabled || !policy.secondEnabled
                        || policy.firstMode != first || policy.secondMode != second
                        || policy.combineMode != combine || policy.channelMode != combine) return false;
            }
        }
    }

    mask.firstMode = 4;
    if (wlc_compositor_build_mask_policy(mask, &policy)) return false;
    mask.firstMode = 0;
    mask.secondEnabled = true;
    mask.firstEnabled = false;
    if (wlc_compositor_build_mask_policy(mask, &policy)) return false;
    if (wlc_compositor_build_mask_policy(mask, nullptr)) return false;
    return true;
}

int main() {
    return wlc_compositor_geometry_mask_smoke_test() ? 0 : 1;
}
