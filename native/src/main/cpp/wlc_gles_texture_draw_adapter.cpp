#include "wlc_gles_texture_draw_adapter.h"

#include "wlc_gles_buffer.h"
#include "wlc_gles_draw.h"
#include "wlc_gles_program.h"
#include "wlc_gles_shader_manager.h"
#include "wlc_gles_state.h"
#include "wlc_gles_texture.h"

#include <GLES2/gl2.h>

namespace {

void setError(const WlcGlesTextureDrawContext& context, const char* message) {
    if (context.setError != nullptr) {
        context.setError(context.userData, message);
    }
}

bool checkError(const WlcGlesTextureDrawContext& context, const char* operation) {
    return context.checkError != nullptr
            && context.checkError(context.userData, operation);
}

}  // namespace

bool wlc_gles_texture_draw_fullscreen(
        const WlcGlesTextureDrawContext& context,
        const WlcGlesTexturePipeline& pipeline,
        GLuint texture,
        int32_t viewportWidth,
        int32_t viewportHeight,
        const char* drawError,
        bool sourceIsRenderTarget) {
    if (viewportWidth <= 0 || viewportHeight <= 0) {
        setError(context, "Invalid GLES full-screen texture draw viewport");
        return false;
    }
    const GLuint vertexBuffer = sourceIsRenderTarget
            ? pipeline.renderTargetVertexBuffer : pipeline.vertexBuffer;
    if (texture == 0 || pipeline.shaderProgram == 0 || vertexBuffer == 0
            || pipeline.positionAttribute < 0 || pipeline.texCoordAttribute < 0) {
        setError(context, "Invalid GLES full-screen texture draw resources");
        return false;
    }
    if (context.checkError == nullptr) {
        setError(context, "GLES texture draw adapter has no GL error callback");
        return false;
    }

    wlc_gles_viewport(0, 0, viewportWidth, viewportHeight);
    if (pipeline.shaderManager != nullptr && pipeline.shaderHandle != 0) {
        if (!pipeline.shaderManager->bind(pipeline.shaderHandle)) return false;
    } else {
        wlc_gles_program_use(pipeline.shaderProgram);
    }
    wlc_gles_active_texture(GL_TEXTURE0);
    wlc_gles_texture_bind(GL_TEXTURE_2D, texture);
    wlc_gles_uniform_1i(pipeline.samplerUniform, 0);
    wlc_gles_uniform_1f(pipeline.alphaUniform, 1.0f);
    wlc_gles_uniform_4f(pipeline.tintUniform, 1.0f, 1.0f, 1.0f, 1.0f);
    wlc_gles_uniform_1f(pipeline.maskEnabledUniform, 0.0f);
    wlc_gles_uniform_1f(pipeline.channelModeUniform, 0.0f);
    wlc_gles_uniform_1f(pipeline.blendModeUniform, 0.0f);
    wlc_gles_disable(GL_BLEND);
    wlc_gles_buffer_bind(GL_ARRAY_BUFFER, vertexBuffer);

    const WlcGlesVertexAttribute attributes[] = {
        {static_cast<GLuint>(pipeline.positionAttribute), 2, GL_FLOAT, GL_FALSE,
         4 * sizeof(GLfloat), 0},
        {static_cast<GLuint>(pipeline.texCoordAttribute), 2, GL_FLOAT, GL_FALSE,
         4 * sizeof(GLfloat), 2 * sizeof(GLfloat)}
    };
    const bool drawn = wlc_gles_draw_arrays(GL_TRIANGLE_STRIP, 0, 4, attributes,
            sizeof(attributes) / sizeof(attributes[0]));

    // Always release transient bindings, including when vertex-layout setup fails.
    wlc_gles_buffer_bind(GL_ARRAY_BUFFER, 0);
    if (pipeline.shaderManager != nullptr && pipeline.shaderHandle != 0) {
        pipeline.shaderManager->unbind();
    } else {
        wlc_gles_program_use(0);
    }

    if (!drawn) {
        setError(context, "Invalid GLES vertex layout");
        return false;
    }
    return checkError(context, drawError);
}
