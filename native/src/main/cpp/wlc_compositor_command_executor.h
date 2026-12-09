#pragma once

#include "wlc_compositor_draw_packet.h"

#include <cstdint>

struct WlcCompositorTextureBinding {
    uint32_t object = 0;
    int32_t minFilter = 0;
    int32_t magFilter = 0;
    int32_t wrapS = 0;
    int32_t wrapT = 0;
};

struct WlcCompositorDrawResources {
    WlcCompositorTextureBinding source{};
    WlcCompositorTextureBinding firstMask{};
    WlcCompositorTextureBinding secondMask{};
};

// Backend contract: every method runs on the render thread with its context current.
// Implementations translate these ordered operations to GLES, Vulkan, or a test sink.
class WlcCompositorCommandSink {
public:
    virtual ~WlcCompositorCommandSink() = default;
    virtual bool begin() = 0;
    virtual bool bindTexture(uint32_t unit, const WlcCompositorTextureBinding& texture) = 0;
    virtual bool applyUniforms(const WlcCompositorDrawPacket& packet) = 0;
    virtual bool applyBlend(const WlcCompositorBlendPolicy& blend) = 0;
    virtual bool uploadGeometry(const float vertices[16]) = 0;
    virtual bool drawTriangleStrip() = 0;
    virtual bool finish() = 0;
    virtual void abort() noexcept = 0;
};

// Executes the stable compositor command order. On any failure abort() is called
// exactly once; the sink owns backend-specific state cleanup.
bool wlc_compositor_execute_draw_packet(
        const WlcCompositorDrawPacket& packet,
        const WlcCompositorDrawResources& resources,
        WlcCompositorCommandSink& sink) noexcept;
