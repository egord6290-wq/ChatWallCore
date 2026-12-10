#include "wlc_compositor_geometry.h"
#include "wlc_compositor_mask_policy.h"

#include <cmath>
#include <cstdio>

#define CHECK_TRUE(condition) do { if (!(condition)) { std::fprintf(stderr, "geometry/mask smoke failure at line %d\\n", __LINE__); return false; } } while (0)
#define CHECK_FALSE(condition) do { if (condition) { std::fprintf(stderr, "geometry/mask smoke unexpected success at line %d\\n", __LINE__); return false; } } while (0)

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

    CHECK_TRUE(wlc_compositor_build_geometry(input, vertices));
    CHECK_TRUE(near(vertices[0], -0.5f) && near(vertices[1], -0.5f));
    CHECK_TRUE(near(vertices[2], 0.0f) && near(vertices[3], 1.0f));
    CHECK_TRUE(near(vertices[4], 0.5f) && near(vertices[5], -0.5f));

    input.flipV = true;
    CHECK_TRUE(wlc_compositor_build_geometry(input, vertices));
    CHECK_TRUE(near(vertices[1], -0.5f) && near(vertices[3], 0.0f));

    input.rotationRadians = 1.57079632679f;
    CHECK_TRUE(wlc_compositor_build_geometry(input, vertices));
    CHECK_TRUE(near(vertices[0], 0.5f) && near(vertices[1], -0.5f));

    input.x = -0.1f;
    CHECK_FALSE(wlc_compositor_build_geometry(input, vertices));
    input.x = 0.25f;
    input.pivotX = 1.1f;
    CHECK_FALSE(wlc_compositor_build_geometry(input, vertices));
    input.pivotX = 0.5f;
    input.u1 = input.u0;
    CHECK_FALSE(wlc_compositor_build_geometry(input, vertices));
    CHECK_FALSE(wlc_compositor_build_geometry(input, nullptr));

    WlcCompositorMaskInput mask{};
    WlcCompositorMaskPolicy policy{};
    CHECK_TRUE(wlc_compositor_build_mask_policy(mask, &policy));
    CHECK_TRUE(!policy.firstEnabled && !policy.secondEnabled && policy.channelMode == 0);

    for (int first = 0; first <= 3; ++first) {
        for (int second = 0; second <= 3; ++second) {
            for (int combine = 0; combine <= 3; ++combine) {
                mask.firstEnabled = true;
                mask.secondEnabled = true;
                mask.firstMode = first;
                mask.secondMode = second;
                mask.combineMode = combine;
                mask.channelMode = combine;
                CHECK_TRUE(wlc_compositor_build_mask_policy(mask, &policy));
                CHECK_TRUE(policy.firstEnabled && policy.secondEnabled);
                CHECK_TRUE(policy.firstMode == first && policy.secondMode == second);
                CHECK_TRUE(policy.combineMode == combine && policy.channelMode == combine);
            }
        }
    }

    // Texture channel interpretation supports mode 4 (opaque red-channel preview).
    mask.firstEnabled = false;
    mask.secondEnabled = true;
    mask.firstMode = 0;
    mask.secondMode = 2;
    mask.combineMode = 0;
    mask.channelMode = 4;
    CHECK_TRUE(wlc_compositor_build_mask_policy(mask, &policy));
    CHECK_TRUE(!policy.firstEnabled && policy.secondEnabled
            && policy.secondMode == 2 && policy.channelMode == 4);

    // Mask channel selectors and combine mode retain their narrower 0..3 range.
    mask.firstEnabled = true;
    mask.firstMode = 4;
    CHECK_FALSE(wlc_compositor_build_mask_policy(mask, &policy));
    mask.firstMode = 0;
    mask.secondMode = 4;
    CHECK_FALSE(wlc_compositor_build_mask_policy(mask, &policy));
    mask.secondMode = 0;
    mask.combineMode = 4;
    CHECK_FALSE(wlc_compositor_build_mask_policy(mask, &policy));
    mask.combineMode = 0;
    mask.channelMode = 5;
    CHECK_FALSE(wlc_compositor_build_mask_policy(mask, &policy));
    CHECK_FALSE(wlc_compositor_build_mask_policy(mask, nullptr));
    return true;
}

int main() {
    return wlc_compositor_geometry_mask_smoke_test() ? 0 : 1;
}
