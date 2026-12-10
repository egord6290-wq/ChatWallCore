#include "wlc_gles_texture_sampling_adapter.h"

#include <GLES2/gl2.h>

bool wlc_gles_texture_sampling_resolve(
        const WlcTextureSampling& sampling,
        WlcGlesTextureSampling* output) {
    if (output == nullptr) return false;

    WlcGlesTextureSampling resolved{};
    switch (sampling.minFilter) {
        case WlcTextureFilter::Nearest: resolved.minFilter = GL_NEAREST; break;
        case WlcTextureFilter::Linear: resolved.minFilter = GL_LINEAR; break;
        default: return false;
    }
    switch (sampling.magFilter) {
        case WlcTextureFilter::Nearest: resolved.magFilter = GL_NEAREST; break;
        case WlcTextureFilter::Linear: resolved.magFilter = GL_LINEAR; break;
        default: return false;
    }
    switch (sampling.wrapS) {
        case WlcTextureWrap::ClampToEdge: resolved.wrapS = GL_CLAMP_TO_EDGE; break;
        case WlcTextureWrap::Repeat: resolved.wrapS = GL_REPEAT; break;
        case WlcTextureWrap::MirroredRepeat: resolved.wrapS = GL_MIRRORED_REPEAT; break;
        default: return false;
    }
    switch (sampling.wrapT) {
        case WlcTextureWrap::ClampToEdge: resolved.wrapT = GL_CLAMP_TO_EDGE; break;
        case WlcTextureWrap::Repeat: resolved.wrapT = GL_REPEAT; break;
        case WlcTextureWrap::MirroredRepeat: resolved.wrapT = GL_MIRRORED_REPEAT; break;
        default: return false;
    }

    *output = resolved;
    return true;
}
