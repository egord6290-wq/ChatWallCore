#include "wlc_gles_renderer_session.h"

bool WlcGlesRendererSession::ensureTexturePipeline(
        const WlcGlesTexturePipelineContext& context) {
    return wlc_gles_texture_pipeline_ensure(context, &texturePipeline_);
}

void WlcGlesRendererSession::destroy() noexcept {
    wlc_gles_blur_destroy(&blur_);
    wlc_gles_texture_pipeline_destroy(&texturePipeline_);
}

GLuint WlcGlesRendererSession::defaultTexture() const noexcept {
    return texturePipeline_.defaultTexture;
}

GLuint WlcGlesRendererSession::vertexBuffer() const noexcept {
    return texturePipeline_.vertexBuffer;
}

bool WlcGlesRendererSession::drawFullscreen(
        const WlcGlesTextureDrawContext& context, GLuint texture,
        int32_t viewportWidth, int32_t viewportHeight, const char* drawError) {
    return wlc_gles_texture_draw_fullscreen(context, texturePipeline_, texture,
            viewportWidth, viewportHeight, drawError);
}

uint32_t WlcGlesRendererSession::blurWidth() const noexcept {
    return blur_.width;
}

uint32_t WlcGlesRendererSession::blurHeight() const noexcept {
    return blur_.height;
}

void WlcGlesRendererSession::destroyBlurScratch() noexcept {
    wlc_gles_blur_scratch_destroy(&blur_);
}

bool WlcGlesRendererSession::createBlurScratch(
        const WlcGlesBlurContext& context, uint32_t width, uint32_t height) {
    return wlc_gles_blur_scratch_create(context, &blur_, width, height);
}

bool WlcGlesRendererSession::executeBlur(
        const WlcGlesBlurContext& context, GLuint sourceTexture,
        uint32_t width, uint32_t height, int32_t radius,
        int32_t viewportWidth, int32_t viewportHeight,
        WlcGlesBlurTimings* timings) {
    if (texturePipeline_.vertexBuffer == 0) return false;
    return wlc_gles_blur_execute(context, &blur_, sourceTexture,
            texturePipeline_.vertexBuffer, width, height, radius,
            viewportWidth, viewportHeight, timings);
}

void WlcGlesRendererSession::populateCompositorContext(
        WlcGlesCompositorContext* context) const noexcept {
    if (context == nullptr) return;
    context->shaderProgram = texturePipeline_.shaderProgram;
    context->vertexBuffer = texturePipeline_.vertexBuffer;
    context->positionAttribute = texturePipeline_.positionAttribute;
    context->texCoordAttribute = texturePipeline_.texCoordAttribute;
    context->samplerUniform = texturePipeline_.samplerUniform;
    context->alphaUniform = texturePipeline_.alphaUniform;
    context->tintUniform = texturePipeline_.tintUniform;
    context->maskSamplerUniform = texturePipeline_.maskSamplerUniform;
    context->maskEnabledUniform = texturePipeline_.maskEnabledUniform;
    context->maskModeUniform = texturePipeline_.maskModeUniform;
    context->mask2SamplerUniform = texturePipeline_.mask2SamplerUniform;
    context->mask2EnabledUniform = texturePipeline_.mask2EnabledUniform;
    context->mask2ModeUniform = texturePipeline_.mask2ModeUniform;
    context->maskCombineUniform = texturePipeline_.maskCombineUniform;
    context->channelModeUniform = texturePipeline_.channelModeUniform;
    context->blendModeUniform = texturePipeline_.blendModeUniform;
}
