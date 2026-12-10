#pragma once

#include "wlc_compositor_draw_packet.h"
#include "wlc_graphics_resource_types.h"

#include <cstdint>

struct WlcCompositorTextureBinding {
    WlcBackendTextureHandle object = 0;
    WlcTextureSampling sampling{};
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
