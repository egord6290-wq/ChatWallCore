#include "wlc_gles_version.h"

#define WLC_CHECK(condition) do { if (!(condition)) return __LINE__; } while (false)

int main() {
    WLC_CHECK(!wlc_gles_version_supports_es3(nullptr));
    WLC_CHECK(!wlc_gles_version_supports_es3(""));
    WLC_CHECK(!wlc_gles_version_supports_es3("OpenGL ES 2.0"));
    WLC_CHECK(!wlc_gles_version_supports_es3("OpenGL ES-CM 1.1"));
    WLC_CHECK(!wlc_gles_version_supports_es3("OpenGL ES 3"));
    WLC_CHECK(!wlc_gles_version_supports_es3("OpenGL ES 3.-1"));
    WLC_CHECK(wlc_gles_version_supports_es3("OpenGL ES 3.0"));
    WLC_CHECK(wlc_gles_version_supports_es3("OpenGL ES 3.2 V@145.0"));
    WLC_CHECK(wlc_gles_version_supports_es3("OpenGL ES 4.0 Vendor"));
    return 0;
}
