#include "wlc_compositor_command_executor.h"

#include <cstdint>
#include <vector>

namespace {
enum : int { Begin = 1, Source = 2, FirstMask = 3, SecondMask = 4,
             Uniforms = 5, Blend = 6, Geometry = 7, Draw = 8, Finish = 9, Abort = 10 };

class RecordingSink final : public WlcCompositorCommandSink {
public:
    std::vector<int> calls;
    int failAt = 0;
    bool record(int value) { calls.push_back(value); return failAt != value; }
    bool begin() override { return record(Begin); }
    bool bindTexture(uint32_t unit, const WlcCompositorTextureBinding&) override {
        return record(unit == 0 ? Source : (unit == 1 ? FirstMask : SecondMask));
    }
    bool applyUniforms(const WlcCompositorDrawPacket&) override { return record(Uniforms); }
    bool applyBlend(const WlcCompositorBlendPolicy&) override { return record(Blend); }
    bool uploadGeometry(const float vertices[16]) override {
        if (vertices == nullptr) return false;
        return record(Geometry);
    }
    bool drawTriangleStrip() override { return record(Draw); }
    bool finish() override { return record(Finish); }
    void abort() noexcept override { calls.push_back(Abort); }
};
}

int main() {
    WlcCompositorDrawPacket packet{};
    packet.mask.firstEnabled = true;
    packet.mask.secondEnabled = true;
    WlcCompositorDrawResources resources{};
    resources.source.object = 11;
    resources.firstMask.object = 12;
    resources.secondMask.object = 13;

    RecordingSink success;
    if (!wlc_compositor_execute_draw_packet(packet, resources, success)) return 1;
    const std::vector<int> expected{Begin, Source, FirstMask, SecondMask,
                                    Uniforms, Blend, Geometry, Draw, Finish};
    if (success.calls != expected) return 2;

    RecordingSink failed;
    failed.failAt = Blend;
    if (wlc_compositor_execute_draw_packet(packet, resources, failed)) return 3;
    const std::vector<int> expectedFailure{Begin, Source, FirstMask, SecondMask,
                                           Uniforms, Blend, Abort};
    if (failed.calls != expectedFailure) return 4;

    WlcCompositorDrawResources missing = resources;
    missing.secondMask.object = 0;
    RecordingSink notStarted;
    if (wlc_compositor_execute_draw_packet(packet, missing, notStarted)) return 5;
    if (!notStarted.calls.empty()) return 6;

    packet.mask.firstEnabled = false;
    packet.mask.secondEnabled = false;
    RecordingSink single;
    if (!wlc_compositor_execute_draw_packet(packet, resources, single)) return 7;
    const std::vector<int> expectedSingle{Begin, Source, Uniforms, Blend,
                                          Geometry, Draw, Finish};
    if (single.calls != expectedSingle) return 8;
    return 0;
}
