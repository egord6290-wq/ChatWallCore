#include "wlc_gles_texture_format_adapter.h"

#include <cassert>

int main() {
    WlcGlesTextureFormat format{};
    assert(wlc_gles_texture_format_resolve(0, &format));
    assert(format.internalFormat == GL_RGBA && format.externalFormat == GL_RGBA);
    assert(format.type == GL_UNSIGNED_BYTE && format.bytesPerPixel == 4);
    assert(wlc_gles_texture_format_resolve(1, &format));
    assert(format.internalFormat == GL_RGB && format.externalFormat == GL_RGB);
    assert(format.bytesPerPixel == 3);
    assert(wlc_gles_texture_format_resolve(2, &format));
    assert(format.internalFormat == 0x8229 && format.externalFormat == 0x1903);
    assert(format.bytesPerPixel == 1);
    assert(wlc_gles_texture_format_resolve(3, &format));
    assert(format.internalFormat == 0x822B && format.externalFormat == 0x8227);
    assert(format.bytesPerPixel == 2);
    const WlcGlesTextureFormat before = format;
    assert(!wlc_gles_texture_format_resolve(-1, &format));
    assert(!wlc_gles_texture_format_resolve(4, &format));
    assert(!wlc_gles_texture_format_resolve(0, nullptr));
    assert(format.internalFormat == before.internalFormat);
    assert(format.externalFormat == before.externalFormat);
    assert(format.type == before.type && format.bytesPerPixel == before.bytesPerPixel);
    return 0;
}
