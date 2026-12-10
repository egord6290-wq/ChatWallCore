#include "wlc_gles_texture_format_adapter.h"

namespace {
constexpr GLenum kGlRed = 0x1903;
constexpr GLenum kGlRg = 0x8227;
constexpr GLint kGlR8 = 0x8229;
constexpr GLint kGlRg8 = 0x822B;
}  // namespace

bool wlc_gles_texture_format_resolve(int32_t publicFormat, WlcGlesTextureFormat* output) {
    if (output == nullptr) return false;
    WlcGlesTextureFormat resolved{};
    resolved.type = GL_UNSIGNED_BYTE;
    switch (publicFormat) {
        case 0:
            resolved.internalFormat = GL_RGBA;
            resolved.externalFormat = GL_RGBA;
            resolved.bytesPerPixel = 4;
            break;
        case 1:
            resolved.internalFormat = GL_RGB;
            resolved.externalFormat = GL_RGB;
            resolved.bytesPerPixel = 3;
            break;
        case 2:
            resolved.internalFormat = kGlR8;
            resolved.externalFormat = kGlRed;
            resolved.bytesPerPixel = 1;
            break;
        case 3:
            resolved.internalFormat = kGlRg8;
            resolved.externalFormat = kGlRg;
            resolved.bytesPerPixel = 2;
            break;
        default:
            return false;
    }
    *output = resolved;
    return true;
}
