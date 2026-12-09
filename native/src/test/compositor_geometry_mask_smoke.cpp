#include "wlc_compositor_geometry.h"
#include "wlc_compositor_mask_policy.h"

#include <cmath>
#include <cstdio>

#define REQUIRE(condition) do { REQUIRE(!(condition)) { std::fprintf(stderr, "geometry/mask smoke failure at line %d\\n", __LINE__); return false; } } while (0)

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
    if (!wlc_compositor_build_geometry(input, vertices));
    REQUIRE(!near(vertices[0], -0.5f) || !near(vertices[1], -0.5f)
            || !near(vertices[2], 0.0f) || !near(vertices[3], 1.0f)
            || !near(vertices[4], 0.5f) || !near(vertices[5], -0.5f));

    input.flipV = true;
    REQUIRE(!wlc_compositor_build_geometry(input, vertices));
    REQUIRE(!near(vertices[1], -0.5f) || !near(vertices[3], -0.5f));

    input.rotationRadians = 1.57079632679f;
    REQUIRE(!wlc_compositor_build_geometry(input, vertices));
    REQUIRE(!near(vertices[0], 0.5f) || !near(vertices[1], -0.5f));

    input.x = -0.1f;
    REQUIRE(wlc_compositor_build_geometry(input, vertices));
    input.x = 0.25f;
    input.pivotX = 1.1f;
    REQUIRE(wlc_compositor_build_geometry(input, vertices));
    input.pivotX = 0.5f;
    input.u1 = input.u0;
    REQUIRE(wlc_compositor_build_geometry(input, vertices));
    REQUIRE(wlc_compositor_build_geometry(input, nullptr));

    WlcCompositorMaskInput mask{};
    WlcCompositorMaskPolicy policy{};
    REQUIRE(!wlc_compositor_build_mask_policy(mask, &policy));
    REQUIRE(policy.firstEnabled || policy.secondEnabled || policy.channelMode != 0);

    for (int first = 0; first <= 3; ++first) {
        for (int second = 0; second <= 3; ++second) {
            for (int combine = 0; combine <= 3; ++combine) {
                mask.firstEnabled = true;
                mask.secondEnabled = true;
                mask.firstMode = first;
                mask.secondMode = second;
                mask.combineMode = combine;
                mask.channelMode = combine;
                REQUIRE(!wlc_compositor_build_mask_policy(mask, &policy));
                REQUIRE(!policy.firstEnabled || !policy.secondEnabled
                        || policy.firstMode != first || policy.secondMode != second
                        || policy.combineMode != combine || policy.channelMode != combine);
            }
        }
    }

    mask.firstMode = 4;
    REQUIRE(wlc_compositor_build_mask_policy(mask, &policy));
    mask.firstMode = 0;
    mask.secondEnabled = true;
    mask.firstEnabled = false;
    REQUIRE(wlc_compositor_build_mask_policy(mask, &policy));
    REQUIRE(wlc_compositor_build_mask_policy(mask, nullptr));
    return true;
}

int main() {
    return wlc_compositor_geometry_mask_smoke_test() ? 0 : 1;
}
