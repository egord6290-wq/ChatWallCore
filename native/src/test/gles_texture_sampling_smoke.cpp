#include "wlc_gles_texture_sampling_adapter.h"

#include <GLES2/gl2.h>

int main() {
    WlcGlesTextureSampling output{91, 92, 93, 94};
    WlcTextureSampling sampling{};
    if (!wlc_gles_texture_sampling_resolve(sampling, &output)) return 1;
    if (output.minFilter != GL_LINEAR || output.magFilter != GL_LINEAR
            || output.wrapS != GL_CLAMP_TO_EDGE || output.wrapT != GL_CLAMP_TO_EDGE) return 2;

    sampling.minFilter = WlcTextureFilter::Nearest;
    sampling.magFilter = WlcTextureFilter::Nearest;
    sampling.wrapS = WlcTextureWrap::Repeat;
    sampling.wrapT = WlcTextureWrap::MirroredRepeat;
    if (!wlc_gles_texture_sampling_resolve(sampling, &output)) return 3;
    if (output.minFilter != GL_NEAREST || output.magFilter != GL_NEAREST
            || output.wrapS != GL_REPEAT || output.wrapT != GL_MIRRORED_REPEAT) return 4;

    const WlcGlesTextureSampling before = output;
    sampling.minFilter = static_cast<WlcTextureFilter>(255);
    if (wlc_gles_texture_sampling_resolve(sampling, &output)) return 5;
    if (output.minFilter != before.minFilter || output.magFilter != before.magFilter
            || output.wrapS != before.wrapS || output.wrapT != before.wrapT) return 6;
    if (wlc_gles_texture_sampling_resolve(WlcTextureSampling{}, nullptr)) return 7;
    return 0;
}
