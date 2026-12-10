#pragma once

#include "wlc_custom_shader_registry.h"

#include <cstdint>

// Optional GLES custom-shader capability. Kept separate from the renderer-
// neutral backend contract so GLSL profiles and descriptor types do not leak
// into the generic Graphics Core interface.
constexpr uint32_t WLC_RENDERER_CAPABILITY_CUSTOM_SHADER = 0x43534831U;

class WlcCustomShaderBackend {
public:
    virtual ~WlcCustomShaderBackend() = default;
    virtual bool registerCustomShader(const WlcCustomShaderDescriptor& descriptor,
                                      WlcCustomShaderId* output) = 0;
    virtual bool unregisterCustomShader(WlcCustomShaderId id) = 0;
    virtual const WlcCustomShaderDescriptor* findCustomShader(
            WlcCustomShaderId id) const noexcept = 0;
};
