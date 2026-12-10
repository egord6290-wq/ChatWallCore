#pragma once

#include <cmath>
#include <cstdint>
#include <cstring>

#include "wlc_effects_executor.h"

inline bool wlc_color_adjust_pass_valid(const WlcEffectsPass& pass) noexcept {
    return pass.id != nullptr && std::strcmp(pass.id, "color_adjust") == 0
            && pass.revision == 1 && pass.parameterCount == 3
            && pass.parameters != nullptr
            && std::isfinite(pass.parameters[0]) && pass.parameters[0] >= -1.0f
            && pass.parameters[0] <= 1.0f
            && std::isfinite(pass.parameters[1]) && pass.parameters[1] >= 0.0f
            && pass.parameters[1] <= 2.0f
            && std::isfinite(pass.parameters[2]) && pass.parameters[2] >= 0.0f
            && pass.parameters[2] <= 2.0f && pass.auxiliaryTargetCount == 0;
}
