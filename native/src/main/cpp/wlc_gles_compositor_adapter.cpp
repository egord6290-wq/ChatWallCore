#include "wlc_gles_compositor_adapter.h"

#include "wlc_gles_buffer.h"
#include "wlc_gles_draw.h"
#include "wlc_gles_program.h"
#include "wlc_gles_shader_manager.h"
#include "wlc_gles_state.h"
#include "wlc_gles_texture.h"
#include "wlc_gles_shader_validation.h"

#include <GLES2/gl2.h>

WlcGlesCompositorAdapter::WlcGlesCompositorAdapter(
        const WlcGlesCompositorContext& context) : context_(context) {}

void WlcGlesCompositorAdapter::setError(const char* message) const {
    if (context_.setError != nullptr) context_.setError(context_.userData, message);
}

bool WlcGlesCompositorAdapter::checkError(const char* operation) const {
    return context_.checkError != nullptr
            && context_.checkError(context_.userData, operation);
}

bool WlcGlesCompositorAdapter::begin() {
    if (context_.setError == nullptr || context_.checkError == nullptr
            || context_.prepare == nullptr) {
        setError("Compositor adapter has an incomplete begin contract");
        return false;
    }
    if (!context_.prepare(context_.userData, &context_)) {
        // Preparation owns its detailed failure reporting. Do not overwrite it
        // with a generic adapter message.
        return false;
    }
    const int32_t locations[] = {
        context_.positionAttribute, context_.texCoordAttribute,
        context_.samplerUniform, context_.alphaUniform, context_.tintUniform,
        context_.maskSamplerUniform, context_.maskEnabledUniform,
        context_.maskModeUniform, context_.mask2SamplerUniform,
        context_.mask2EnabledUniform, context_.mask2ModeUniform,
        context_.maskCombineUniform, context_.channelModeUniform,
        context_.blendModeUniform
    };
    if (context_.shaderProgram == 0 || context_.vertexBuffer == 0
            || !wlc_gles_shader_locations_valid(
                    locations, sizeof(locations) / sizeof(locations[0]))) {
        setError("Compositor pipeline has incomplete shader bindings");
        return false;
    }
    if (context_.shaderManager != nullptr && context_.shaderHandle != 0) {
        if (!context_.shaderManager->bind(context_.shaderHandle)) return false;
    } else {
        wlc_gles_program_use(static_cast<GLuint>(context_.shaderProgram));
    }
    return checkError("Compositor program activation failed");
}

bool WlcGlesCompositorAdapter::bindTexture(
        uint32_t unit, const WlcCompositorTextureBinding& texture) {
    if (unit > 2 || texture.object == 0) {
        setError("Compositor texture binding rejected: invalid texture unit or zero object");
        return false;
    }
    wlc_gles_active_texture(static_cast<GLenum>(GL_TEXTURE0 + unit));
    wlc_gles_texture_bind(GL_TEXTURE_2D, static_cast<GLuint>(texture.object));
    const bool sampled = wlc_gles_texture_apply_sampling(GL_TEXTURE_2D, texture.sampling);
    wlc_gles_active_texture(GL_TEXTURE0);
    if (!sampled) {
        setError("Invalid stored compositor texture sampling descriptor");
        return false;
    }
    return checkError("Compositor texture sampling setup failed");
}

bool WlcGlesCompositorAdapter::applyUniforms(
        const WlcCompositorDrawPacket& packet) {
    wlc_gles_uniform_1i(context_.samplerUniform, 0);
    wlc_gles_uniform_1f(context_.alphaUniform, packet.opacity);
    wlc_gles_uniform_4f(context_.tintUniform, packet.tintRed, packet.tintGreen,
            packet.tintBlue, packet.tintAlpha);
    wlc_gles_uniform_1i(context_.maskSamplerUniform, 1);
    wlc_gles_uniform_1f(context_.maskEnabledUniform,
            packet.mask.firstEnabled ? 1.0f : 0.0f);
    wlc_gles_uniform_1f(context_.maskModeUniform,
            static_cast<float>(packet.mask.firstMode));
    wlc_gles_uniform_1i(context_.mask2SamplerUniform, 2);
    wlc_gles_uniform_1f(context_.mask2EnabledUniform,
            packet.mask.secondEnabled ? 1.0f : 0.0f);
    wlc_gles_uniform_1f(context_.mask2ModeUniform,
            static_cast<float>(packet.mask.secondMode));
    wlc_gles_uniform_1f(context_.maskCombineUniform,
            static_cast<float>(packet.mask.combineMode));
    wlc_gles_uniform_1f(context_.channelModeUniform,
            static_cast<float>(packet.mask.channelMode));
    wlc_gles_uniform_1f(context_.blendModeUniform,
            static_cast<float>(packet.blend.shaderMode));
    return checkError("Compositor uniform submission failed");
}

namespace {
GLenum toGlesBlendFactor(WlcCompositorBlendFactor factor) {
    switch (factor) {
        case WlcCompositorBlendFactor::Zero: return GL_ZERO;
        case WlcCompositorBlendFactor::One: return GL_ONE;
        case WlcCompositorBlendFactor::SourceAlpha: return GL_SRC_ALPHA;
        case WlcCompositorBlendFactor::OneMinusSourceAlpha: return GL_ONE_MINUS_SRC_ALPHA;
        case WlcCompositorBlendFactor::DestinationColor: return GL_DST_COLOR;
        case WlcCompositorBlendFactor::OneMinusSourceColor: return GL_ONE_MINUS_SRC_COLOR;
    }
    return GL_ONE;
}
}

bool WlcGlesCompositorAdapter::applyBlend(
        const WlcCompositorBlendPolicy& blend) {
    wlc_gles_enable(GL_BLEND);
    const GLenum sourceColor = toGlesBlendFactor(blend.sourceColor);
    const GLenum destinationColor = toGlesBlendFactor(blend.destinationColor);
    if (blend.separateAlpha) {
        wlc_gles_blend_func_separate(sourceColor, destinationColor,
                toGlesBlendFactor(blend.sourceAlpha),
                toGlesBlendFactor(blend.destinationAlpha));
    } else {
        wlc_gles_blend_func(sourceColor, destinationColor);
    }
    return checkError("Compositor blend-state setup failed");
}

bool WlcGlesCompositorAdapter::uploadGeometry(const float vertices[16]) {
    if (vertices == nullptr || context_.vertexBuffer == 0) {
        setError("Compositor geometry upload rejected: missing vertices or vertex buffer");
        return false;
    }
    wlc_gles_buffer_bind(GL_ARRAY_BUFFER, static_cast<GLuint>(context_.vertexBuffer));
    wlc_gles_buffer_update(GL_ARRAY_BUFFER, 0, sizeof(float) * 16, vertices);
    if (!checkError("Compositor vertex upload failed")) {
        wlc_gles_buffer_bind(GL_ARRAY_BUFFER, 0);
        return false;
    }
    return true;
}

bool WlcGlesCompositorAdapter::drawTriangleStrip() {
    const WlcGlesVertexAttribute attributes[] = {
        {static_cast<GLuint>(context_.positionAttribute), 2, GL_FLOAT, GL_FALSE,
         4 * sizeof(GLfloat), 0},
        {static_cast<GLuint>(context_.texCoordAttribute), 2, GL_FLOAT, GL_FALSE,
         4 * sizeof(GLfloat), 2 * sizeof(GLfloat)}
    };
    if (!wlc_gles_draw_arrays(GL_TRIANGLE_STRIP, 0, 4, attributes,
                              sizeof(attributes) / sizeof(attributes[0]))) {
        setError("Invalid GLES vertex layout");
        return false;
    }
    return checkError("Compositor layer draw failed");
}

void WlcGlesCompositorAdapter::cleanup() noexcept {
    static const GLfloat fullScreenVertices[] = {
        -1.0f, -1.0f, 0.0f, 1.0f,
         1.0f, -1.0f, 1.0f, 1.0f,
        -1.0f,  1.0f, 0.0f, 0.0f,
         1.0f,  1.0f, 1.0f, 0.0f
    };
    if (context_.vertexBuffer != 0) {
        wlc_gles_buffer_bind(GL_ARRAY_BUFFER, static_cast<GLuint>(context_.vertexBuffer));
        wlc_gles_buffer_update(GL_ARRAY_BUFFER, 0, sizeof(fullScreenVertices),
                               fullScreenVertices);
        wlc_gles_buffer_bind(GL_ARRAY_BUFFER, 0);
    }
    if (context_.shaderManager != nullptr && context_.shaderHandle != 0) {
        context_.shaderManager->unbind();
    } else {
        wlc_gles_program_use(0);
    }
    wlc_gles_active_texture(GL_TEXTURE1);
    wlc_gles_texture_bind(GL_TEXTURE_2D, 0);
    wlc_gles_active_texture(GL_TEXTURE2);
    wlc_gles_texture_bind(GL_TEXTURE_2D, 0);
    wlc_gles_active_texture(GL_TEXTURE0);
}

bool WlcGlesCompositorAdapter::finish() {
    cleanup();
    return checkError("Compositor layer cleanup failed");
}

void WlcGlesCompositorAdapter::abort() noexcept {
    cleanup();
}
