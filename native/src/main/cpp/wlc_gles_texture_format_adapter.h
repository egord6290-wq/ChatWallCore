#pragma once

#include <GLES2/gl2.h>

#include <cstdint>

// GLES-specific translation of the stable public pixel-format identifiers.
// The graphics core owns public API validation and ES-version policy.
struct WlcGlesTextureFormat {
    GLint internalFormat = 0;
    GLenum externalFormat = 0;
    GLenum type = 0;
    uint32_t bytesPerPixel = 0;
};

// Public WlcPixelFormat numeric values: RGBA8=0, RGB8=1, R8=2, RG8=3.
// Returns false without modifying output for an unsupported value.
bool wlc_gles_texture_format_resolve(int32_t publicFormat, WlcGlesTextureFormat* output);
