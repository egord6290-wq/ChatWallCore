#include "wlc_compositor_policy.h"

namespace {
bool expect(int mode, bool premultiplied, bool target, int shaderMode,
            WlcCompositorBlendFactor src, WlcCompositorBlendFactor dst,
            WlcCompositorBlendFactor srcAlpha, WlcCompositorBlendFactor dstAlpha,
            bool separate) {
    WlcCompositorBlendPolicy policy{};
    if (!wlc_compositor_build_blend_policy(mode, premultiplied, target, &policy)) return false;
    return policy.shaderMode == shaderMode
            && policy.sourceColor == src
            && policy.destinationColor == dst
            && policy.sourceAlpha == srcAlpha
            && policy.destinationAlpha == dstAlpha
            && policy.separateAlpha == separate;
}
}

bool wlc_compositor_policy_smoke_test() {
    using F = WlcCompositorBlendFactor;
    if (!expect(0, false, false, 0, F::SourceAlpha, F::OneMinusSourceAlpha,
                F::One, F::OneMinusSourceAlpha, false)) return false;
    if (!expect(0, false, true, 0, F::SourceAlpha, F::OneMinusSourceAlpha,
                F::One, F::OneMinusSourceAlpha, true)) return false;
    if (!expect(1, false, false, 1, F::SourceAlpha, F::One,
                F::One, F::One, true)) return false;
    if (!expect(2, false, false, 2, F::DestinationColor, F::OneMinusSourceAlpha,
                F::One, F::OneMinusSourceAlpha, true)) return false;
    if (!expect(3, false, false, 3, F::One, F::OneMinusSourceColor,
                F::One, F::OneMinusSourceAlpha, true)) return false;
    if (!expect(0, true, false, 4, F::One, F::OneMinusSourceAlpha,
                F::One, F::OneMinusSourceAlpha, true)) return false;
    if (!expect(1, true, false, 5, F::One, F::One,
                F::One, F::One, true)) return false;
    if (!expect(2, true, false, 6, F::DestinationColor, F::OneMinusSourceAlpha,
                F::One, F::OneMinusSourceAlpha, true)) return false;
    if (!expect(3, true, false, 7, F::One, F::OneMinusSourceColor,
                F::One, F::OneMinusSourceAlpha, true)) return false;

    WlcCompositorBlendPolicy policy{};
    if (wlc_compositor_build_blend_policy(-1, false, false, &policy)) return false;
    if (wlc_compositor_build_blend_policy(4, false, false, &policy)) return false;
    if (wlc_compositor_build_blend_policy(0, false, false, nullptr)) return false;
    return true;
}

int main() {
    return wlc_compositor_policy_smoke_test() ? 0 : 1;
}
