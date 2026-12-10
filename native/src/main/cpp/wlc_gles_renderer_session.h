#pragma once

#include "wlc_gles_blur_adapter.h"
#include "wlc_gles_compositor_adapter.h"
#include "wlc_gles_texture_draw_adapter.h"
#include "wlc_gles_texture_pipeline_adapter.h"

#include <cstdint>

// Session-scoped owner for GLES pipeline and blur resources. The Graphics Core
// owns this object, but does not inspect the concrete GL resource structures.
class WlcGlesRendererSession {
public:
    bool ensureTexturePipeline(const WlcGlesTexturePipelineContext& context);
    void destroyBlur() noexcept;
    void destroyTexturePipeline() noexcept;

    GLuint defaultTexture() const noexcept;
    bool drawFullscreen(const WlcGlesTextureDrawContext& context,
                        GLuint texture, int32_t viewportWidth,
                        int32_t viewportHeight, const char* drawError);

    uint32_t blurWidth() const noexcept;
    uint32_t blurHeight() const noexcept;
    void destroyBlurScratch() noexcept;
    bool createBlurScratch(const WlcGlesBlurContext& context,
                           uint32_t width, uint32_t height);
    bool executeBlur(const WlcGlesBlurContext& context, GLuint sourceTexture,
                     uint32_t width, uint32_t height, int32_t radius,
                     int32_t viewportWidth, int32_t viewportHeight,
                     WlcGlesBlurTimings* timings);

    void populateCompositorContext(WlcGlesCompositorContext* context) const noexcept;

private:
    WlcGlesTexturePipeline texturePipeline_{};
    WlcGlesBlurState blur_{};
};
