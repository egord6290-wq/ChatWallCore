#pragma once

#include "wlc_compositor_command_executor.h"

#include <cstdint>

class WlcGlesShaderManager;

struct WlcGlesCompositorContext {
    void* userData = nullptr;
    bool (*prepare)(void*, WlcGlesCompositorContext*) = nullptr;
    void (*setError)(void*, const char*) = nullptr;
    bool (*checkError)(void*, const char*) = nullptr;
    uint32_t shaderProgram = 0;
    WlcGlesShaderManager* shaderManager = nullptr;
    uint64_t shaderHandle = 0;
    uint32_t vertexBuffer = 0;
    int32_t positionAttribute = -1;
    int32_t texCoordAttribute = -1;
    int32_t samplerUniform = -1;
    int32_t alphaUniform = -1;
    int32_t tintUniform = -1;
    int32_t maskSamplerUniform = -1;
    int32_t maskEnabledUniform = -1;
    int32_t maskModeUniform = -1;
    int32_t mask2SamplerUniform = -1;
    int32_t mask2EnabledUniform = -1;
    int32_t mask2ModeUniform = -1;
    int32_t maskCombineUniform = -1;
    int32_t channelModeUniform = -1;
    int32_t blendModeUniform = -1;
};

class WlcGlesCompositorAdapter final : public WlcCompositorCommandSink {
public:
    explicit WlcGlesCompositorAdapter(const WlcGlesCompositorContext& context);
    bool begin() override;
    bool bindTexture(uint32_t unit, const WlcCompositorTextureBinding& texture) override;
    bool applyUniforms(const WlcCompositorDrawPacket& packet) override;
    bool applyBlend(const WlcCompositorBlendPolicy& blend) override;
    bool uploadGeometry(const float vertices[16]) override;
    bool drawTriangleStrip() override;
    bool finish() override;
    void abort() noexcept override;
private:
    void cleanup() noexcept;
    void setError(const char* message) const;
    bool checkError(const char* operation) const;
    WlcGlesCompositorContext context_;
};
