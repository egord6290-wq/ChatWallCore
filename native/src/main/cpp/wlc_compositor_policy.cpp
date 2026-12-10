#include "wlc_compositor_policy.h"

bool wlc_compositor_build_blend_policy(int requestedMode,
                                       bool sourcePremultiplied,
                                       bool destinationIsRenderTarget,
                                       WlcCompositorBlendPolicy* output) noexcept {
    if (output == nullptr || requestedMode < 0 || requestedMode > 3) return false;

    WlcCompositorBlendPolicy policy{};
    policy.shaderMode = requestedMode + (sourcePremultiplied ? 4 : 0);

    switch (policy.shaderMode) {
        case 0:
            policy.sourceColor = WlcCompositorBlendFactor::SourceAlpha;
            policy.destinationColor = WlcCompositorBlendFactor::OneMinusSourceAlpha;
            policy.separateAlpha = destinationIsRenderTarget;
            break;
        case 1:
            policy.sourceColor = WlcCompositorBlendFactor::SourceAlpha;
            policy.destinationColor = WlcCompositorBlendFactor::One;
            policy.sourceAlpha = WlcCompositorBlendFactor::One;
            policy.destinationAlpha = WlcCompositorBlendFactor::One;
            policy.separateAlpha = true;
            break;
        case 2:
            policy.sourceColor = WlcCompositorBlendFactor::DestinationColor;
            policy.destinationColor = WlcCompositorBlendFactor::OneMinusSourceAlpha;
            policy.separateAlpha = true;
            break;
        case 3:
            policy.sourceColor = WlcCompositorBlendFactor::One;
            policy.destinationColor = WlcCompositorBlendFactor::OneMinusSourceColor;
            policy.separateAlpha = true;
            break;
        case 4:
            policy.sourceColor = WlcCompositorBlendFactor::One;
            policy.destinationColor = WlcCompositorBlendFactor::OneMinusSourceAlpha;
            policy.separateAlpha = true;
            break;
        case 5:
            policy.sourceColor = WlcCompositorBlendFactor::One;
            policy.destinationColor = WlcCompositorBlendFactor::One;
            policy.sourceAlpha = WlcCompositorBlendFactor::One;
            policy.destinationAlpha = WlcCompositorBlendFactor::One;
            policy.separateAlpha = true;
            break;
        case 6:
            policy.sourceColor = WlcCompositorBlendFactor::DestinationColor;
            policy.destinationColor = WlcCompositorBlendFactor::OneMinusSourceAlpha;
            policy.separateAlpha = true;
            break;
        case 7:
            policy.sourceColor = WlcCompositorBlendFactor::One;
            policy.destinationColor = WlcCompositorBlendFactor::OneMinusSourceColor;
            policy.separateAlpha = true;
            break;
        default:
            return false;
    }

    *output = policy;
    return true;
}
