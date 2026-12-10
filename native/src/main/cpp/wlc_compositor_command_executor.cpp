#include "wlc_compositor_command_executor.h"

bool wlc_compositor_execute_draw_packet(
        const WlcCompositorDrawPacket& packet,
        const WlcCompositorDrawResources& resources,
        WlcCompositorCommandSink& sink) noexcept {
    if (resources.source.object == 0
            || (packet.mask.firstEnabled && resources.firstMask.object == 0)
            || (packet.mask.secondEnabled && resources.secondMask.object == 0)) {
        return false;
    }

    bool begun = false;
    const auto fail = [&sink, &begun]() noexcept {
        if (begun) sink.abort();
        return false;
    };

    if (!sink.begin()) return false;
    begun = true;
    if (!sink.bindTexture(0, resources.source)) return fail();
    if (packet.mask.firstEnabled && !sink.bindTexture(1, resources.firstMask)) return fail();
    if (packet.mask.secondEnabled && !sink.bindTexture(2, resources.secondMask)) return fail();
    if (!sink.applyUniforms(packet)) return fail();
    if (!sink.applyBlend(packet.blend)) return fail();
    if (!sink.uploadGeometry(packet.vertices)) return fail();
    if (!sink.drawTriangleStrip()) return fail();
    if (!sink.finish()) return fail();
    begun = false;
    return true;
}
