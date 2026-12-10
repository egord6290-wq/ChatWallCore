#pragma once

#include <cstddef>
#include <cstdint>

// GL attribute/uniform locations are signed: -1 means the shader interface
// does not expose the requested symbol. Validate before converting to GLuint.
inline bool wlc_gles_shader_locations_valid(
        const int32_t* locations, size_t count) noexcept {
    if (locations == nullptr || count == 0) return false;
    for (size_t i = 0; i < count; ++i) {
        if (locations[i] < 0) return false;
    }
    return true;
}
