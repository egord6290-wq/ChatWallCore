#include "wlc_gles_effects_adapter.h"

#include "wlc_gles_buffer.h"
#include "wlc_gles_draw.h"
#include "wlc_gles_program.h"
#include "wlc_gles_framebuffer.h"
#include "wlc_gles_state.h"
#include "wlc_gles_texture.h"

#include <cstring>
#include "wlc_gles_shader_manager.h"

namespace {

void setError(const WlcGlesEffectsContext& context, const char* message) {
    if (context.setError != nullptr) context.setError(context.userData, message);
}

bool acquireIntermediate(void* userData, uint32_t width, uint32_t height,
                         WlcEffectsTarget* output) {
    auto* context = static_cast<WlcGlesEffectsContext*>(userData);
    if (context == nullptr || context->acquireTarget == nullptr
            || output == nullptr) return false;
    *output = {};
    return context->acquireTarget(context->targetUserData, width, height, output);
}

void releaseIntermediate(void* userData, const WlcEffectsTarget& target) {
    auto* context = static_cast<WlcGlesEffectsContext*>(userData);
    if (context == nullptr || context->releaseTarget == nullptr
            || context->shaderManager == nullptr
            || context->shaderManager->contextIsLost()) return;
    context->releaseTarget(context->targetUserData, target);
}

bool executePass(void* userData, const WlcEffectsPass& pass,
                 uint64_t inputTexture, const WlcEffectsTarget& output) {
    auto* context = static_cast<WlcGlesEffectsContext*>(userData);
    if (context == nullptr || context->shaderManager == nullptr
            || context->texturePipeline == nullptr || inputTexture == 0
            || inputTexture > static_cast<uint64_t>(std::numeric_limits<GLuint>::max()) || output.texture == 0
            || output.framebuffer == 0 || output.width == 0 || output.height == 0
            || context->shaderManager->contextIsLost()) return false;

    const WlcGlesTexturePipeline& pipeline = *context->texturePipeline;
    if (pipeline.shaderManager != context->shaderManager || pipeline.shaderHandle == 0
            || pipeline.vertexBuffer == 0 || pipeline.positionAttribute < 0
            || pipeline.texCoordAttribute < 0) {
        setError(*context, "Effects pass requires the initialized session texture pipeline");
        return false;
    }

    const bool isNormal = pass.id != nullptr && std::strcmp(pass.id, "normal") == 0;
    const bool isTint = pass.id != nullptr && std::strcmp(pass.id, "tint") == 0;
    if ((!isNormal && !isTint) || (isNormal && pass.parameterCount != 0)
            || (isTint && pass.parameterCount != 4)
            || (isTint && pass.parameters == nullptr)) {
        setError(*context, "Unsupported or invalid GLES built-in Effects pass");
        return false;
    }

    const WlcGlesRenderTargetContext targetContext{
        context->userData, context->setError, context->checkError};
    if (!wlc_gles_render_target_begin(targetContext,
            static_cast<GLuint>(output.framebuffer), output.width, output.height,
            0.0f, 0.0f, 0.0f, 0.0f)) return false;

    if (!context->shaderManager->bind(pipeline.shaderHandle)) return false;
    wlc_gles_viewport(0, 0, static_cast<GLsizei>(output.width),
                      static_cast<GLsizei>(output.height));
    wlc_gles_disable(GL_BLEND);
    wlc_gles_active_texture(GL_TEXTURE0);
    wlc_gles_texture_bind(GL_TEXTURE_2D, static_cast<GLuint>(inputTexture));
    wlc_gles_buffer_bind(GL_ARRAY_BUFFER, pipeline.vertexBuffer);

    const float tintR = isTint ? pass.parameters[0] : 1.0f;
    const float tintG = isTint ? pass.parameters[1] : 1.0f;
    const float tintB = isTint ? pass.parameters[2] : 1.0f;
    const float tintA = isTint ? pass.parameters[3] : 1.0f;
    const bool uniformsSet =
            context->shaderManager->setInt(pipeline.shaderHandle, "uTexture", 0)
            && context->shaderManager->setFloat(pipeline.shaderHandle, "uAlpha", 1.0f)
            && context->shaderManager->setVec4(pipeline.shaderHandle, "uTint",
                    tintR, tintG, tintB, tintA)
            && context->shaderManager->setFloat(pipeline.shaderHandle,
                    "uMaskEnabled", 0.0f)
            && context->shaderManager->setFloat(pipeline.shaderHandle,
                    "uMask2Enabled", 0.0f)
            && context->shaderManager->setFloat(pipeline.shaderHandle,
                    "uChannelMode", 0.0f)
            && context->shaderManager->setFloat(pipeline.shaderHandle,
                    "uBlendMode", 0.0f);
    const WlcGlesVertexAttribute attributes[] = {
        {static_cast<GLuint>(pipeline.positionAttribute), 2, GL_FLOAT, GL_FALSE,
         4 * sizeof(GLfloat), 0},
        {static_cast<GLuint>(pipeline.texCoordAttribute), 2, GL_FLOAT, GL_FALSE,
         4 * sizeof(GLfloat), 2 * sizeof(GLfloat)}
    };
    const bool drawn = uniformsSet && wlc_gles_draw_arrays(GL_TRIANGLE_STRIP, 0, 4,
            attributes, sizeof(attributes) / sizeof(attributes[0]));
    wlc_gles_buffer_bind(GL_ARRAY_BUFFER, 0);
    wlc_gles_texture_bind(GL_TEXTURE_2D, 0);
    context->shaderManager->unbind();
    if (!drawn) {
        setError(*context, "GLES Effects built-in pass draw failed");
        return false;
    }
    return context->checkError != nullptr
            && context->checkError(context->userData, "GLES Effects pass failed");
}

bool restoreParent(void* userData, uint64_t framebuffer,
                   int32_t width, int32_t height) {
    auto* context = static_cast<WlcGlesEffectsContext*>(userData);
    if (context == nullptr || context->shaderManager == nullptr
            || context->shaderManager->contextIsLost()
            || framebuffer > static_cast<uint64_t>(std::numeric_limits<GLuint>::max())
            || width <= 0 || height <= 0) return false;
    wlc_gles_framebuffer_bind(static_cast<GLuint>(framebuffer));
    wlc_gles_viewport(0, 0, width, height);
    wlc_gles_disable(GL_BLEND);
    wlc_gles_buffer_bind(GL_ARRAY_BUFFER, 0);
    wlc_gles_texture_bind(GL_TEXTURE_2D, 0);
    context->shaderManager->unbind();
    return context->checkError != nullptr
            && context->checkError(context->userData, "GLES Effects parent restore failed");
}

}  // namespace

WlcEffectsExecutionResult wlc_gles_effects_execute(
        const WlcGlesEffectsContext& context,
        const WlcEffectsExecution& execution) noexcept {
    WlcEffectsExecutionResult invalid{};
    invalid.status = WlcEffectsResult::InvalidArguments;
    if (context.setError == nullptr || context.checkError == nullptr
            || context.shaderManager == nullptr || context.texturePipeline == nullptr
            || context.acquireTarget == nullptr || context.releaseTarget == nullptr
            || context.shaderManager->contextIsLost()) {
        setError(context, "Invalid or lost GLES Effects execution context");
        return invalid;
    }
    WlcEffectsExecutorContext executor{
        const_cast<WlcGlesEffectsContext*>(&context),
        acquireIntermediate, releaseIntermediate, executePass, restoreParent
    };
    return wlc_effects_execute(executor, execution);
}
