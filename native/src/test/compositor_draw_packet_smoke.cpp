#include "wlc_compositor_draw_packet.h"

#include <cmath>

namespace {
bool near(float a, float b) {
    return std::fabs(a - b) < 0.00001f;
}
}

int main() {
    WlcCompositorDrawPacketInput input{};
    input.geometry.x = 0.2f;
    input.geometry.y = 0.1f;
    input.geometry.width = 0.5f;
    input.geometry.height = 0.6f;
    input.geometry.rotationRadians = 0.25f;
    input.geometry.pivotX = 0.3f;
    input.geometry.pivotY = 0.7f;
    input.geometry.u0 = 0.1f;
    input.geometry.v0 = 0.2f;
    input.geometry.u1 = 0.9f;
    input.geometry.v1 = 0.8f;
    input.geometry.flipV = true;
    input.mask.firstEnabled = true;
    input.mask.secondEnabled = true;
    input.mask.firstMode = 2;
    input.mask.secondMode = 3;
    input.mask.combineMode = 1;
    input.mask.channelMode = 2;
    input.blendMode = 3;
    input.sourcePremultiplied = true;
    input.destinationIsRenderTarget = true;
    input.opacity = 0.75f;
    input.tintRed = 0.2f;
    input.tintGreen = 0.4f;
    input.tintBlue = 0.6f;
    input.tintAlpha = 0.8f;

    WlcCompositorDrawPacket packet{};
    if (!wlc_compositor_build_draw_packet(input, &packet)) return 1;
    if (!near(packet.opacity, 0.75f)
            || !near(packet.tintRed, 0.2f)
            || !near(packet.tintGreen, 0.4f)
            || !near(packet.tintBlue, 0.6f)
            || !near(packet.tintAlpha, 0.8f)) return 2;
    if (!packet.mask.firstEnabled || !packet.mask.secondEnabled
            || packet.mask.firstMode != 2 || packet.mask.secondMode != 3
            || packet.mask.combineMode != 1 || packet.mask.channelMode != 2) return 3;
    if (packet.blend.shaderMode != 7) return 4;
    if (!near(packet.vertices[2], 0.1f) || !near(packet.vertices[3], 0.2f)) return 5;

    // Invalid input must not partially overwrite the caller's packet.
    WlcCompositorDrawPacket sentinel{};
    sentinel.opacity = 0.37f;
    input.tintGreen = 1.1f;
    if (wlc_compositor_build_draw_packet(input, &packet)) return 6;
    if (!near(packet.opacity, 0.75f)) return 7;
    input.tintGreen = 0.4f;
    input.geometry.width = 0.0f;
    if (wlc_compositor_build_draw_packet(input, nullptr)) return 8;
    if (wlc_compositor_build_draw_packet(input, &sentinel)) return 9;
    if (!near(sentinel.opacity, 0.37f)) return 10;

    input.geometry.width = 0.5f;
    input.blendMode = 4;
    if (wlc_compositor_build_draw_packet(input, &packet)) return 11;
    input.blendMode = 0;
    input.mask.channelMode = 9;
    if (wlc_compositor_build_draw_packet(input, &packet)) return 12;

    // The packet builder preserves a valid second-mask-only setup.
    input.mask.firstEnabled = false;
    input.mask.secondEnabled = true;
    input.mask.channelMode = 0;
    if (!wlc_compositor_build_draw_packet(input, &packet)) return 13;
    return 0;
}
