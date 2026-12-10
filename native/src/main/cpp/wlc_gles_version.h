#pragma once

#include <cstdio>

inline bool wlc_gles_version_supports_es3(const char* version) noexcept {
    if (version == nullptr) return false;
    int majorVersion = 0;
    int minorVersion = 0;
    return std::sscanf(version, "OpenGL ES %d.%d",
            &majorVersion, &minorVersion) == 2
            && majorVersion >= 3 && minorVersion >= 0;
}
