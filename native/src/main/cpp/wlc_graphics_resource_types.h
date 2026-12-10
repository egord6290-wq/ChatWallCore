#pragma once

#include <cstdint>

// Backend object identifiers are opaque to the resource registry. A concrete
// renderer translates them to its native handles only at its adapter boundary.
using WlcBackendTextureHandle = uint64_t;
using WlcBackendFramebufferHandle = uint64_t;

enum class WlcTextureFilter : uint8_t {
    Nearest = 0,
    Linear = 1
};

enum class WlcTextureWrap : uint8_t {
    ClampToEdge = 0,
    Repeat = 1,
    MirroredRepeat = 2
};

struct WlcTextureSampling {
    WlcTextureFilter minFilter = WlcTextureFilter::Linear;
    WlcTextureFilter magFilter = WlcTextureFilter::Linear;
    WlcTextureWrap wrapS = WlcTextureWrap::ClampToEdge;
    WlcTextureWrap wrapT = WlcTextureWrap::ClampToEdge;
};
