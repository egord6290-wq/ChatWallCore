#pragma once

#include <cstdint>

enum class WlcCompositorBlendFactor : uint8_t {
    Zero = 0,
    One,
    SourceAlpha,
    OneMinusSourceAlpha,
    DestinationColor,
    OneMinusSourceColor
};

struct WlcCompositorBlendPolicy {
    int shaderMode = 0;
    WlcCompositorBlendFactor sourceColor = WlcCompositorBlendFactor::SourceAlpha;
    WlcCompositorBlendFactor destinationColor = WlcCompositorBlendFactor::OneMinusSourceAlpha;
    WlcCompositorBlendFactor sourceAlpha = WlcCompositorBlendFactor::One;
    WlcCompositorBlendFactor destinationAlpha = WlcCompositorBlendFactor::OneMinusSourceAlpha;
    bool separateAlpha = false;
};

// Pure composition policy: no GLES types, calls, or context dependency.
// requestedMode: Normal, Additive, Multiply, Screen (0..3).
// sourcePremultiplied selects shader modes 4..7. destinationIsRenderTarget
// preserves the legacy alpha-channel behavior for normal blending into a target.
bool wlc_compositor_build_blend_policy(int requestedMode,
                                       bool sourcePremultiplied,
                                       bool destinationIsRenderTarget,
                                       WlcCompositorBlendPolicy* output) noexcept;
