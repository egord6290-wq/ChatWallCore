#include "wlc_gles_effects_adapter.h"

#include "wlc_gles_buffer.h"
#include "wlc_gles_draw.h"
#include "wlc_gles_program.h"
#include "wlc_gles_framebuffer.h"
#include "wlc_gles_state.h"
#include "wlc_gles_texture.h"
#include "wlc_gles_render_target_adapter.h"

#include <limits>

#include <cstring>
#include "wlc_gles_shader_manager.h"

#include <cmath>

namespace {

const WlcGlesShaderDesc& colorAdjustShaderDescriptor() {
    static const char* vertexEs2 =
        "attribute vec2 aPosition; attribute vec2 aTexCoord; varying vec2 vTexCoord;"
        "void main(){ gl_Position=vec4(aPosition,0.0,1.0); vTexCoord=aTexCoord; }";
    static const char* fragmentEs2 =
        "#ifdef GL_FRAGMENT_PRECISION_HIGH\nprecision highp float;\n#else\nprecision mediump float;\n#endif\n"
        "varying vec2 vTexCoord; uniform sampler2D uTexture;"
        "uniform float uBrightness; uniform float uContrast; uniform float uSaturation;"
        "void main(){ vec4 c=texture2D(uTexture,vTexCoord);"
        "float l=dot(c.rgb,vec3(0.299,0.587,0.114));"
        "vec3 rgb=mix(vec3(l),c.rgb,uSaturation);"
        "rgb=(rgb-vec3(0.5))*uContrast+vec3(0.5+uBrightness);"
        "gl_FragColor=vec4(clamp(rgb,0.0,1.0),c.a); }";
    static const char* vertexEs3 =
        "#version 300 es\nin vec2 aPosition; in vec2 aTexCoord; out vec2 vTexCoord;"
        "void main(){ gl_Position=vec4(aPosition,0.0,1.0); vTexCoord=aTexCoord; }";
    static const char* fragmentEs3 =
        "#version 300 es\nprecision highp float; in vec2 vTexCoord; out vec4 fragColor;"
        "uniform sampler2D uTexture; uniform float uBrightness;"
        "uniform float uContrast; uniform float uSaturation;"
        "void main(){ vec4 c=texture(uTexture,vTexCoord);"
        "float l=dot(c.rgb,vec3(0.299,0.587,0.114));"
        "vec3 rgb=mix(vec3(l),c.rgb,uSaturation);"
        "rgb=(rgb-vec3(0.5))*uContrast+vec3(0.5+uBrightness);"
        "fragColor=vec4(clamp(rgb,0.0,1.0),c.a); }";
    static const WlcGlesShaderAttributeDesc attributes[] = {
        {"aPosition", 0, true}, {"aTexCoord", 1, true}
    };
    static const WlcGlesShaderUniformDesc uniforms[] = {
        {"uTexture", WlcGlesUniformType::Int, true},
        {"uBrightness", WlcGlesUniformType::Float, true},
        {"uContrast", WlcGlesUniformType::Float, true},
        {"uSaturation", WlcGlesUniformType::Float, true}
    };
    static const WlcGlesShaderDesc descriptor = {
        "builtin.color-adjust", 1, vertexEs2, fragmentEs2, vertexEs3, fragmentEs3,
        attributes, 2, uniforms, 4
    };
    return descriptor;
}

bool validColorAdjustPass(const WlcEffectsPass& pass) {
    return pass.id != nullptr && std::strcmp(pass.id, "color_adjust") == 0
            && pass.revision == 1 && pass.parameterCount == 3
            && pass.parameters != nullptr
            && std::isfinite(pass.parameters[0]) && pass.parameters[0] >= -1.0f
            && pass.parameters[0] <= 1.0f
            && std::isfinite(pass.parameters[1]) && pass.parameters[1] >= 0.0f
            && pass.parameters[1] <= 2.0f
            && std::isfinite(pass.parameters[2]) && pass.parameters[2] >= 0.0f
            && pass.parameters[2] <= 2.0f && pass.auxiliaryTargetCount == 0;
}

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
                 uint64_t inputTexture, bool inputIsRenderTarget,
                 const WlcEffectsTarget& output,
                 const WlcEffectsTarget* auxiliaryTargets,
                 uint32_t auxiliaryTargetCount) {
    auto* context = static_cast<WlcGlesEffectsContext*>(userData);
    if (context == nullptr || context->shaderManager == nullptr
            || context->texturePipeline == nullptr || inputTexture == 0
            || inputTexture > static_cast<uint64_t>(std::numeric_limits<GLuint>::max()) || output.texture == 0
            || output.framebuffer == 0 || output.width == 0 || output.height == 0
            || context->shaderManager->contextIsLost()) return false;

    const WlcGlesTexturePipeline& pipeline = *context->texturePipeline;
    if (pipeline.shaderManager != context->shaderManager || pipeline.shaderHandle == 0
            || pipeline.vertexBuffer == 0 || pipeline.renderTargetVertexBuffer == 0
            || pipeline.positionAttribute < 0
            || pipeline.texCoordAttribute < 0) {
        setError(*context, "Effects pass requires the initialized session texture pipeline");
        return false;
    }

    const bool isNormal = pass.id != nullptr && std::strcmp(pass.id, "normal") == 0;
    const bool isTint = pass.id != nullptr && std::strcmp(pass.id, "tint") == 0;
    const bool isBlur = pass.id != nullptr && std::strcmp(pass.id, "gaussian_blur") == 0;
    const bool isColorAdjust = pass.id != nullptr
            && std::strcmp(pass.id, "color_adjust") == 0;
    if (isColorAdjust) {
        if (!validColorAdjustPass(pass) || auxiliaryTargetCount != 0
                || output.texture > static_cast<uint64_t>(std::numeric_limits<GLuint>::max())
                || output.framebuffer > static_cast<uint64_t>(std::numeric_limits<GLuint>::max())) {
            setError(*context, "Invalid Color Adjust Effects pass");
            return false;
        }
        WlcGlesShaderHandle handle = 0;
        if (!context->shaderManager->resolve(colorAdjustShaderDescriptor(), &handle)) return false;
        GLint position = -1, texCoord = -1;
        const bool interfaceValid =
                context->shaderManager->getAttributeLocation(handle, "aPosition", &position)
                && context->shaderManager->getAttributeLocation(handle, "aTexCoord", &texCoord);
        const WlcGlesRenderTargetContext targetContext{
            context->userData, context->setError, context->checkError};
        if (!interfaceValid || position < 0 || texCoord < 0
                || !wlc_gles_render_target_begin(targetContext,
                    static_cast<GLuint>(output.framebuffer), output.width, output.height,
                    0.0f, 0.0f, 0.0f, 0.0f)
                || !context->shaderManager->bind(handle)) return false;
        wlc_gles_viewport(0, 0, static_cast<GLsizei>(output.width),
                          static_cast<GLsizei>(output.height));
        wlc_gles_disable(GL_BLEND);
        wlc_gles_active_texture(GL_TEXTURE0);
        wlc_gles_texture_bind(GL_TEXTURE_2D, static_cast<GLuint>(inputTexture));
        wlc_gles_buffer_bind(GL_ARRAY_BUFFER, inputIsRenderTarget
                ? pipeline.renderTargetVertexBuffer : pipeline.vertexBuffer);
        const bool uniformsSet =
                context->shaderManager->setInt(handle, "uTexture", 0)
                && context->shaderManager->setFloat(handle, "uBrightness", pass.parameters[0])
                && context->shaderManager->setFloat(handle, "uContrast", pass.parameters[1])
                && context->shaderManager->setFloat(handle, "uSaturation", pass.parameters[2]);
        const WlcGlesVertexAttribute attributes[] = {
            {static_cast<GLuint>(position), 2, GL_FLOAT, GL_FALSE, 4 * sizeof(GLfloat), 0},
            {static_cast<GLuint>(texCoord), 2, GL_FLOAT, GL_FALSE, 4 * sizeof(GLfloat), 2 * sizeof(GLfloat)}
        };
        const bool drawn = uniformsSet && wlc_gles_draw_arrays(GL_TRIANGLE_STRIP, 0, 4,
                attributes, sizeof(attributes) / sizeof(attributes[0]));
        wlc_gles_buffer_bind(GL_ARRAY_BUFFER, 0);
        wlc_gles_texture_bind(GL_TEXTURE_2D, 0);
        context->shaderManager->unbind();
        if (!drawn) {
            setError(*context, "GLES Color Adjust pass draw failed");
            return false;
        }
        return context->checkError != nullptr
                && context->checkError(context->userData, "GLES Color Adjust pass failed");
    }
    if (isBlur) {
        if (context->blurState == nullptr || pass.parameterCount != 1
                || pass.parameters == nullptr || !std::isfinite(pass.parameters[0])
                || pass.parameters[0] < 1.0f || pass.parameters[0] > 24.0f
                || std::floor(pass.parameters[0]) != pass.parameters[0]
                || auxiliaryTargetCount != 1 || auxiliaryTargets == nullptr
                || auxiliaryTargets[0].texture == 0
                || auxiliaryTargets[0].framebuffer == 0
                || auxiliaryTargets[0].texture > static_cast<uint64_t>(
                        std::numeric_limits<GLuint>::max())
                || auxiliaryTargets[0].framebuffer > static_cast<uint64_t>(
                        std::numeric_limits<GLuint>::max())
                || output.texture > static_cast<uint64_t>(
                        std::numeric_limits<GLuint>::max())
                || output.framebuffer > static_cast<uint64_t>(
                        std::numeric_limits<GLuint>::max())) {
            setError(*context, "Invalid Gaussian Blur Effects pass or auxiliary target");
            return false;
        }
        const WlcGlesBlurContext blurContext{
            context->userData, context->setError, context->checkError,
            context->shaderManager, nullptr
        };
        return wlc_gles_blur_execute_to_target(blurContext, context->blurState,
                static_cast<GLuint>(inputTexture),
                inputIsRenderTarget
                        ? context->texturePipeline->renderTargetVertexBuffer
                        : context->texturePipeline->vertexBuffer,
                output.width, output.height,
                static_cast<int32_t>(pass.parameters[0]),
                static_cast<GLuint>(auxiliaryTargets[0].texture),
                static_cast<GLuint>(auxiliaryTargets[0].framebuffer),
                static_cast<GLuint>(output.texture),
                static_cast<GLuint>(output.framebuffer));
    }
    if ((!isNormal && !isTint) || (isNormal && pass.parameterCount != 0)
            || (isTint && pass.parameterCount != 4)
            || (isTint && pass.parameters == nullptr)
            || pass.auxiliaryTargetCount != 0 || auxiliaryTargetCount != 0) {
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
    wlc_gles_buffer_bind(GL_ARRAY_BUFFER, inputIsRenderTarget
            ? pipeline.renderTargetVertexBuffer : pipeline.vertexBuffer);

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
    const WlcGlesRenderTargetContext targetContext{
        context->userData, context->setError, context->checkError};
    return wlc_gles_render_target_restore(targetContext,
            static_cast<GLuint>(framebuffer), width, height);
}

}  // namespace

WlcEffectsExecutionResult wlc_gles_effects_execute(
        const WlcGlesEffectsContext& context,
        const WlcEffectsExecution& execution) noexcept {
    WlcEffectsExecutionResult invalid{};
    invalid.status = WlcEffectsResult::InvalidArguments;
    if (context.setError == nullptr || context.checkError == nullptr
            || context.shaderManager == nullptr || context.texturePipeline == nullptr
            || context.blurState == nullptr
            || context.acquireTarget == nullptr || context.releaseTarget == nullptr
            || context.shaderManager->contextIsLost()) {
        setError(context, "Invalid or lost GLES Effects execution context");
        return invalid;
    }
    for (uint32_t i = 0; i < execution.passCount; ++i) {
        const WlcEffectsPass& pass = execution.passes[i];
        if (pass.id != nullptr && std::strcmp(pass.id, "color_adjust") == 0
                && !validColorAdjustPass(pass)) {
            setError(context, "Color Adjust pass parameters are outside the validated contract");
            invalid.status = WlcEffectsResult::InvalidPass;
            return invalid;
        }
    }
    WlcGlesEffectsContext callbackContext = context;
    WlcEffectsExecutorContext executor{
        &callbackContext, acquireIntermediate, releaseIntermediate,
        executePass, restoreParent
    };
    return wlc_effects_execute(executor, execution);
}
