#include "wlc_gles_texture_format_adapter.h"

#define CHECK(condition) do { if (!(condition)) return __LINE__; } while (false)

int main() {
    WlcGlesTextureFormat format{};

    CHECK(wlc_gles_texture_format_resolve(0, &format));
    CHECK(format.internalFormat == GL_RGBA && format.externalFormat == GL_RGBA);
    CHECK(format.type == GL_UNSIGNED_BYTE && format.bytesPerPixel == 4);

    CHECK(wlc_gles_texture_format_resolve(1, &format));
    CHECK(format.internalFormat == GL_RGB && format.externalFormat == GL_RGB);
    CHECK(format.type == GL_UNSIGNED_BYTE && format.bytesPerPixel == 3);

    CHECK(wlc_gles_texture_format_resolve(2, &format));
    CHECK(format.internalFormat == 0x8229 && format.externalFormat == 0x1903);
    CHECK(format.type == GL_UNSIGNED_BYTE && format.bytesPerPixel == 1);

    CHECK(wlc_gles_texture_format_resolve(3, &format));
    CHECK(format.internalFormat == 0x822B && format.externalFormat == 0x8227);
    CHECK(format.type == GL_UNSIGNED_BYTE && format.bytesPerPixel == 2);

    const WlcGlesTextureFormat before = format;
    CHECK(!wlc_gles_texture_format_resolve(-1, &format));
    CHECK(!wlc_gles_texture_format_resolve(4, &format));
    CHECK(!wlc_gles_texture_format_resolve(0, nullptr));
    CHECK(format.internalFormat == before.internalFormat);
    CHECK(format.externalFormat == before.externalFormat);
    CHECK(format.type == before.type);
    CHECK(format.bytesPerPixel == before.bytesPerPixel);

    return 0;
}

#undef CHECK
