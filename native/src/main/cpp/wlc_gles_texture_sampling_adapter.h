#pragma once

#include "wlc_graphics_resource_types.h"

#include <cstdint>

// GLES-specific numeric parameters resolved from backend-neutral sampling modes.
struct WlcGlesTextureSampling {
    int32_t minFilter = 0;
    int32_t magFilter = 0;
    int32_t wrapS = 0;
    int32_t wrapT = 0;
};

bool wlc_gles_texture_sampling_resolve(
        const WlcTextureSampling& sampling,
        WlcGlesTextureSampling* output);
