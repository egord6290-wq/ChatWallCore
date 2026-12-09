#include "wlc_compositor_draw_packet.h"

#include <cmath>

namespace {
bool validUnit(float value) noexcept {
    return std::isfinite(value) && value >= 0.0f && value <= 1.0f;
}
}

bool wlc_compositor_build_draw_packet(const WlcCompositorDrawPacketInput& input,
                                      WlcCompositorDrawPacket* output) noexcept {
    if (output == nullptr
            || !validUnit(input.opacity)
            || !validUnit(input.tintRed)
            || !validUnit(input.tintGreen)
            || !validUnit(input.tintBlue)
            || !validUnit(input.tintAlpha)) {
        return false;
    }

    WlcCompositorDrawPacket packet{};
    if (!wlc_compositor_build_geometry(input.geometry, packet.vertices)
            || !wlc_compositor_build_mask_policy(input.mask, &packet.mask)
            || !wlc_compositor_build_blend_policy(input.blendMode,
                    input.sourcePremultiplied,
                    input.destinationIsRenderTarget,
                    &packet.blend)) {
        return false;
    }

    packet.opacity = input.opacity;
    packet.tintRed = input.tintRed;
    packet.tintGreen = input.tintGreen;
    packet.tintBlue = input.tintBlue;
    packet.tintAlpha = input.tintAlpha;
    *output = packet;
    return true;
}
