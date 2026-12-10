#include "wlc_gles_blur_adapter.h"

#include "wlc_gles_buffer.h"
#include "wlc_gles_draw.h"
#include "wlc_gles_framebuffer.h"
#include "wlc_gles_state.h"
#include "wlc_gles_texture.h"
#include "wlc_gles_shader_validation.h"
#include "wlc_gles_shader_manager.h"
#include "wlc_gles_render_target_adapter.h"

#include <algorithm>
#include <chrono>
#include <cmath>

namespace {

void setError(const WlcGlesBlurContext& context, const char* message) {
    if (context.setError != nullptr) {
        context.setError(context.userData, message);
    }
}

bool checkError(const WlcGlesBlurContext& context, const char* operation) {
    return context.checkError != nullptr
            && context.checkError(context.userData, operation);
}

void logMessage(const WlcGlesBlurContext& context, const char* message) {
    if (context.logMessage != nullptr) context.logMessage(context.userData, message);
}

void restoreDefaultTarget(const WlcGlesBlurContext& context,
                         int32_t viewportWidth, int32_t viewportHeight) {
    wlc_gles_buffer_bind(GL_ARRAY_BUFFER, 0);
    wlc_gles_texture_bind(GL_TEXTURE_2D, 0);
    if (context.shaderManager != nullptr) context.shaderManager->unbind();
    wlc_gles_framebuffer_bind(0);
    wlc_gles_viewport(0, 0, viewportWidth, viewportHeight);
}

const WlcGlesShaderDesc& blurShaderDescriptor() {
    static const char* vertexEs2 =
        "attribute vec2 aPosition;\n"
        "attribute vec2 aTexCoord;\n"
        "varying vec2 vTexCoord;\n"
        "void main(){ gl_Position=vec4(aPosition,0.0,1.0); vTexCoord=aTexCoord; }\n";
    static const char* fragmentEs2 =
        "#ifdef GL_FRAGMENT_PRECISION_HIGH\n"
        "precision highp float;\n"
        "#else\n"
        "precision mediump float;\n"
        "#endif\n"
        "varying vec2 vTexCoord; uniform sampler2D uTexture; uniform vec2 uTexelSize;"
        "uniform vec2 uDirection; uniform float uRadius; uniform float uWeights[7];"
        "vec4 pm(vec2 uv){ vec4 c=texture2D(uTexture,uv); c.rgb*=c.a; return c; }"
        "void main(){ vec2 d=uTexelSize*uDirection*uRadius; vec4 c=pm(vTexCoord)*uWeights[0];"
        " c+=(pm(vTexCoord+d)+pm(vTexCoord-d))*uWeights[1];"
        " c+=(pm(vTexCoord+d*2.0)+pm(vTexCoord-d*2.0))*uWeights[2];"
        " c+=(pm(vTexCoord+d*3.0)+pm(vTexCoord-d*3.0))*uWeights[3];"
        " c+=(pm(vTexCoord+d*4.0)+pm(vTexCoord-d*4.0))*uWeights[4];"
        " c+=(pm(vTexCoord+d*5.0)+pm(vTexCoord-d*5.0))*uWeights[5];"
        " c+=(pm(vTexCoord+d*6.0)+pm(vTexCoord-d*6.0))*uWeights[6];"
        " if(c.a>0.0001) c.rgb/=c.a; gl_FragColor=c; }\n";
    static const char* vertexEs3 =
        "#version 300 es\n"
        "in vec2 aPosition; in vec2 aTexCoord; out vec2 vTexCoord;"
        "void main(){ gl_Position=vec4(aPosition,0.0,1.0); vTexCoord=aTexCoord; }\n";
    static const char* fragmentEs3 =
        "#version 300 es\n"
        "precision highp float; in vec2 vTexCoord; out vec4 fragColor;"
        "uniform sampler2D uTexture; uniform vec2 uTexelSize; uniform vec2 uDirection;"
        "uniform float uRadius; uniform float uWeights[7];"
        "vec4 pm(vec2 uv){ vec4 c=texture(uTexture,uv); c.rgb*=c.a; return c; }"
        "void main(){ vec2 d=uTexelSize*uDirection*uRadius; vec4 c=pm(vTexCoord)*uWeights[0];"
        " c+=(pm(vTexCoord+d)+pm(vTexCoord-d))*uWeights[1];"
        " c+=(pm(vTexCoord+d*2.0)+pm(vTexCoord-d*2.0))*uWeights[2];"
        " c+=(pm(vTexCoord+d*3.0)+pm(vTexCoord-d*3.0))*uWeights[3];"
        " c+=(pm(vTexCoord+d*4.0)+pm(vTexCoord-d*4.0))*uWeights[4];"
        " c+=(pm(vTexCoord+d*5.0)+pm(vTexCoord-d*5.0))*uWeights[5];"
        " c+=(pm(vTexCoord+d*6.0)+pm(vTexCoord-d*6.0))*uWeights[6];"
        " if(c.a>0.0001) c.rgb/=c.a; fragColor=c; }\n";
    static const WlcGlesShaderAttributeDesc attributes[] = {
        {"aPosition", 0, true}, {"aTexCoord", 1, true}
    };
    static const WlcGlesShaderUniformDesc uniforms[] = {
        {"uTexture", WlcGlesUniformType::Int, true},
        {"uTexelSize", WlcGlesUniformType::Vec2, true},
        {"uDirection", WlcGlesUniformType::Vec2, true},
        {"uRadius", WlcGlesUniformType::Float, true},
        {"uWeights", WlcGlesUniformType::FloatArray, true}
    };
    static const WlcGlesShaderDesc descriptor = {
        "builtin.gaussian-blur.separable-13tap", 1,
        vertexEs2, fragmentEs2, vertexEs3, fragmentEs3,
        attributes, 2, uniforms, 5
    };
    return descriptor;
}
}  // namespace

void wlc_gles_blur_scratch_destroy(WlcGlesBlurState* state) {
    if (state == nullptr) return;
    if (state->framebuffer != 0) {
        wlc_gles_framebuffer_delete(state->framebuffer);
    }
    if (state->texture != 0) {
        wlc_gles_texture_delete(state->texture);
    }
    state->framebuffer = 0;
    state->texture = 0;
    state->width = 0;
    state->height = 0;
}

bool wlc_gles_blur_scratch_create(const WlcGlesBlurContext& context,
                                 WlcGlesBlurState* state,
                                 uint32_t width, uint32_t height) {
    if (context.setError == nullptr || context.checkError == nullptr
            || state == nullptr || width == 0 || height == 0
            || state->texture != 0 || state->framebuffer != 0) {
        setError(context, "Invalid Gaussian blur scratch target state");
        return false;
    }

    const GLuint texture = wlc_gles_texture_create(WlcTextureSampling{});
    if (texture == 0) {
        setError(context, "Unable to create Gaussian blur scratch texture");
        return false;
    }
    wlc_gles_texture_allocate(GL_RGBA, static_cast<GLsizei>(width),
            static_cast<GLsizei>(height), GL_RGBA, GL_UNSIGNED_BYTE, nullptr);

    const GLuint framebuffer = wlc_gles_framebuffer_create();
    if (framebuffer == 0) {
        wlc_gles_texture_delete(texture);
        setError(context, "Unable to create Gaussian blur scratch framebuffer");
        return false;
    }
    wlc_gles_framebuffer_bind(framebuffer);
    wlc_gles_framebuffer_attach_texture(texture);

    const GLenum framebufferStatus = wlc_gles_framebuffer_status();
    const bool allocationSucceeded = checkError(
            context, "Gaussian blur scratch allocation failed");
    if (framebufferStatus != GL_FRAMEBUFFER_COMPLETE || !allocationSucceeded) {
        wlc_gles_framebuffer_delete(framebuffer);
        wlc_gles_texture_delete(texture);
        wlc_gles_framebuffer_bind(0);
        setError(context, "Unable to allocate Gaussian blur scratch framebuffer");
        return false;
    }

    wlc_gles_framebuffer_bind(0);
    state->texture = texture;
    state->framebuffer = framebuffer;
    state->width = width;
    state->height = height;
    return true;
}

void wlc_gles_blur_destroy(const WlcGlesBlurContext& context, WlcGlesBlurState* state) {
    if (state == nullptr) return;
    wlc_gles_blur_scratch_destroy(state);
    if (state->shaderManager != nullptr && state->shaderManager == context.shaderManager
            && state->shaderHandle != 0 && !state->shaderManager->contextIsLost()) {
        state->shaderManager->release(state->shaderHandle);
    }
    state->shaderManager = nullptr;
    state->shaderHandle = 0;
    state->positionAttribute = -1;
    state->texCoordAttribute = -1;
    state->samplerUniform = -1;
    state->texelSizeUniform = -1;
    state->directionUniform = -1;
    state->radiusUniform = -1;
    state->weightsUniform = -1;
}

bool wlc_gles_blur_execute(const WlcGlesBlurContext& context,
                           WlcGlesBlurState* state,
                           GLuint sourceTexture,
                           GLuint vertexBuffer,
                           uint32_t width, uint32_t height,
                           int32_t radius,
                           int32_t viewportWidth, int32_t viewportHeight,
                           WlcGlesBlurTimings* timings) {
    if (context.setError == nullptr || context.checkError == nullptr
            || context.shaderManager == nullptr || state == nullptr || state->texture == 0 || state->framebuffer == 0
            || state->width != width || state->height != height
            || sourceTexture == 0 || vertexBuffer == 0
            || width == 0 || height == 0 || radius < 1 || radius > 24) {
        setError(context, "Invalid Gaussian blur adapter state or input");
        return false;
    }
    if (timings != nullptr) *timings = {};

    const auto programStart = std::chrono::steady_clock::now();
    if (state->shaderHandle == 0) {
        WlcGlesShaderHandle handle = 0;
        if (!context.shaderManager->resolve(blurShaderDescriptor(), &handle)) {
            logMessage(context, "Gaussian blur pipeline: Shader Manager resolution failed");
            restoreDefaultTarget(context, viewportWidth, viewportHeight);
            return false;
        }
        state->shaderManager = context.shaderManager;
        state->shaderHandle = handle;
        const bool bindingsValid = context.shaderManager->getAttributeLocation(
                handle, "aPosition", &state->positionAttribute)
            && context.shaderManager->getAttributeLocation(
                handle, "aTexCoord", &state->texCoordAttribute)
            && context.shaderManager->getUniformLocation(
                handle, "uTexture", &state->samplerUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uTexelSize", &state->texelSizeUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uDirection", &state->directionUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uRadius", &state->radiusUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uWeights", &state->weightsUniform);
        const int32_t locations[] = {
            state->positionAttribute, state->texCoordAttribute,
            state->samplerUniform, state->texelSizeUniform,
            state->directionUniform, state->radiusUniform, state->weightsUniform
        };
        if (!bindingsValid || !wlc_gles_shader_locations_valid(
                locations, sizeof(locations) / sizeof(locations[0]))) {
            context.shaderManager->release(handle);
            state->shaderManager = nullptr;
            state->shaderHandle = 0;
            setError(context, "Gaussian blur shader manager interface is incomplete");
            logMessage(context, "Gaussian blur pipeline: Shader Manager interface validation failed");
            restoreDefaultTarget(context, viewportWidth, viewportHeight);
            return false;
        }
    } else if (state->shaderManager != context.shaderManager) {
        setError(context, "Gaussian blur shader handle belongs to another session");
        restoreDefaultTarget(context, viewportWidth, viewportHeight);
        return false;
    }
    const double programMs = std::chrono::duration<double, std::milli>(
            std::chrono::steady_clock::now() - programStart).count();

    static const GLfloat vertices[] = {
        -1.0f, -1.0f, 0.0f, 1.0f,
         1.0f, -1.0f, 1.0f, 1.0f,
        -1.0f,  1.0f, 0.0f, 0.0f,
         1.0f,  1.0f, 1.0f, 0.0f
    };
    wlc_gles_disable(GL_BLEND);
    if (!context.shaderManager->bind(state->shaderHandle)) {
        restoreDefaultTarget(context, viewportWidth, viewportHeight);
        return false;
    }
    wlc_gles_buffer_bind(GL_ARRAY_BUFFER, vertexBuffer);
    wlc_gles_buffer_allocate(GL_ARRAY_BUFFER, sizeof(vertices), vertices, GL_DYNAMIC_DRAW);
    const WlcGlesVertexAttribute attributes[] = {
        {static_cast<GLuint>(state->positionAttribute), 2, GL_FLOAT, GL_FALSE,
         4 * sizeof(GLfloat), 0},
        {static_cast<GLuint>(state->texCoordAttribute), 2, GL_FLOAT, GL_FALSE,
         4 * sizeof(GLfloat), 2 * sizeof(GLfloat)}
    };
    if (!context.shaderManager->setInt(state->shaderHandle, "uTexture", 0)
            || !context.shaderManager->setVec2(state->shaderHandle, "uTexelSize",
                1.0f / static_cast<float>(width), 1.0f / static_cast<float>(height))) {
        restoreDefaultTarget(context, viewportWidth, viewportHeight);
        return false;
    }

    const int32_t iterations = radius > 8 ? 2 : 1;
    const float sigma = std::max(0.65f, static_cast<float>(radius) /
            (3.0f * std::sqrt(static_cast<float>(iterations))));
    const float sampleStep = std::max(0.75f, static_cast<float>(radius) /
            (6.0f * std::sqrt(static_cast<float>(iterations))));
    GLfloat weights[7];
    float weightSum = 0.0f;
    for (int i = 0; i <= 6; ++i) {
        const float distance = static_cast<float>(i) * sampleStep;
        weights[i] = std::exp(-(distance * distance) / (2.0f * sigma * sigma));
        weightSum += (i == 0 ? 1.0f : 2.0f) * weights[i];
    }
    for (int i = 0; i <= 6; ++i) weights[i] /= weightSum;
    if (!context.shaderManager->setFloat(state->shaderHandle, "uRadius", sampleStep)
            || !context.shaderManager->setFloatArray(
                state->shaderHandle, "uWeights", 7, weights)) {
        restoreDefaultTarget(context, viewportWidth, viewportHeight);
        return false;
    }
    wlc_gles_viewport(0, 0, static_cast<GLsizei>(width), static_cast<GLsizei>(height));

    const auto passesStart = std::chrono::steady_clock::now();
    for (int32_t pass = 0; pass < iterations; ++pass) {
        wlc_gles_framebuffer_bind(state->framebuffer);
        wlc_gles_framebuffer_attach_texture(state->texture);
        wlc_gles_active_texture(GL_TEXTURE0);
        wlc_gles_texture_bind(GL_TEXTURE_2D, sourceTexture);
        if (!context.shaderManager->setVec2(state->shaderHandle,
                "uDirection", 1.0f, 0.0f)) {
            restoreDefaultTarget(context, viewportWidth, viewportHeight);
            return false;
        }
        if (!wlc_gles_draw_arrays(GL_TRIANGLE_STRIP, 0, 4, attributes,
                sizeof(attributes) / sizeof(attributes[0]))) {
            setError(context, "Gaussian blur horizontal draw layout is invalid");
            restoreDefaultTarget(context, viewportWidth, viewportHeight);
            return false;
        }
        if (!checkError(context, "Gaussian blur horizontal pass failed")) {
            restoreDefaultTarget(context, viewportWidth, viewportHeight);
            return false;
        }

        wlc_gles_framebuffer_attach_texture(sourceTexture);
        if (wlc_gles_framebuffer_status() != GL_FRAMEBUFFER_COMPLETE) {
            setError(context, "Gaussian blur destination framebuffer is incomplete");
            restoreDefaultTarget(context, viewportWidth, viewportHeight);
            return false;
        }
        wlc_gles_texture_bind(GL_TEXTURE_2D, state->texture);
        if (!context.shaderManager->setVec2(state->shaderHandle,
                "uDirection", 0.0f, 1.0f)) {
            restoreDefaultTarget(context, viewportWidth, viewportHeight);
            return false;
        }
        if (!wlc_gles_draw_arrays(GL_TRIANGLE_STRIP, 0, 4, attributes,
                sizeof(attributes) / sizeof(attributes[0]))) {
            setError(context, "Gaussian blur vertical draw layout is invalid");
            restoreDefaultTarget(context, viewportWidth, viewportHeight);
            return false;
        }
        if (!checkError(context, "Gaussian blur vertical pass failed")) {
            restoreDefaultTarget(context, viewportWidth, viewportHeight);
            return false;
        }
    }

    restoreDefaultTarget(context, viewportWidth, viewportHeight);
    const bool cleanupSucceeded = checkError(context, "Gaussian blur vertical pass failed");
    const double passesMs = std::chrono::duration<double, std::milli>(
            std::chrono::steady_clock::now() - passesStart).count();
    if (timings != nullptr) {
        timings->programMs = programMs;
        timings->passesMs = passesMs;
        timings->iterations = iterations;
    }
    return cleanupSucceeded;
}


bool wlc_gles_blur_execute_to_target(const WlcGlesBlurContext& context,
                                     WlcGlesBlurState* state,
                                     GLuint sourceTexture,
                                     GLuint vertexBuffer,
                                     uint32_t width, uint32_t height,
                                     int32_t radius,
                                     GLuint scratchTexture,
                                     GLuint scratchFramebuffer,
                                     GLuint outputTexture,
                                     GLuint outputFramebuffer) {
    if (context.setError == nullptr || context.checkError == nullptr
            || context.shaderManager == nullptr || context.shaderManager->contextIsLost()
            || state == nullptr || sourceTexture == 0 || vertexBuffer == 0
            || width == 0 || height == 0 || radius < 1 || radius > 24
            || scratchTexture == 0 || scratchFramebuffer == 0
            || outputTexture == 0 || outputFramebuffer == 0
            || sourceTexture == scratchTexture || sourceTexture == outputTexture
            || scratchTexture == outputTexture || scratchFramebuffer == outputFramebuffer) {
        setError(context, "Invalid destination-preserving Gaussian blur pass");
        return false;
    }

    if (state->shaderHandle == 0) {
        WlcGlesShaderHandle handle = 0;
        if (!context.shaderManager->resolve(blurShaderDescriptor(), &handle)) {
            logMessage(context, "Gaussian blur pass: Shader Manager resolution failed");
            return false;
        }
        state->shaderManager = context.shaderManager;
        state->shaderHandle = handle;
        const bool bindingsValid = context.shaderManager->getAttributeLocation(
                handle, "aPosition", &state->positionAttribute)
            && context.shaderManager->getAttributeLocation(
                handle, "aTexCoord", &state->texCoordAttribute)
            && context.shaderManager->getUniformLocation(
                handle, "uTexture", &state->samplerUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uTexelSize", &state->texelSizeUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uDirection", &state->directionUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uRadius", &state->radiusUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uWeights", &state->weightsUniform);
        const int32_t locations[] = {
            state->positionAttribute, state->texCoordAttribute,
            state->samplerUniform, state->texelSizeUniform,
            state->directionUniform, state->radiusUniform, state->weightsUniform
        };
        if (!bindingsValid || !wlc_gles_shader_locations_valid(
                locations, sizeof(locations) / sizeof(locations[0]))) {
            context.shaderManager->release(handle);
            state->shaderManager = nullptr;
            state->shaderHandle = 0;
            setError(context, "Gaussian blur pass Shader Manager interface is incomplete");
            return false;
        }
    } else if (state->shaderManager != context.shaderManager) {
        setError(context, "Gaussian blur pass shader belongs to another session");
        return false;
    }

    const float sigma = std::max(0.65f, static_cast<float>(radius) / 3.0f);
    const float sampleStep = std::max(0.75f, static_cast<float>(radius) / 6.0f);
    GLfloat weights[7]{};
    float weightSum = 0.0f;
    for (int i = 0; i <= 6; ++i) {
        const float distance = static_cast<float>(i) * sampleStep;
        weights[i] = std::exp(-(distance * distance) / (2.0f * sigma * sigma));
        weightSum += (i == 0 ? 1.0f : 2.0f) * weights[i];
    }
    for (int i = 0; i <= 6; ++i) weights[i] /= weightSum;

    if (!context.shaderManager->bind(state->shaderHandle)) return false;
    const WlcGlesVertexAttribute attributes[] = {
        {static_cast<GLuint>(state->positionAttribute), 2, GL_FLOAT, GL_FALSE,
         4 * sizeof(GLfloat), 0},
        {static_cast<GLuint>(state->texCoordAttribute), 2, GL_FLOAT, GL_FALSE,
         4 * sizeof(GLfloat), 2 * sizeof(GLfloat)}
    };
    const bool uniformsSet =
            context.shaderManager->setInt(state->shaderHandle, "uTexture", 0)
            && context.shaderManager->setVec2(state->shaderHandle, "uTexelSize",
                    1.0f / static_cast<float>(width),
                    1.0f / static_cast<float>(height))
            && context.shaderManager->setFloat(state->shaderHandle,
                    "uRadius", sampleStep)
            && context.shaderManager->setFloatArray(state->shaderHandle,
                    "uWeights", 7, weights);
    if (!uniformsSet) {
        if (!context.shaderManager->contextIsLost()) context.shaderManager->unbind();
        return false;
    }

    const WlcGlesRenderTargetContext targetContext{
        context.userData, context.setError, context.checkError};
    if (!wlc_gles_render_target_begin(targetContext, scratchFramebuffer,
            width, height, 0.0f, 0.0f, 0.0f, 0.0f)) {
        if (!context.shaderManager->contextIsLost()) context.shaderManager->unbind();
        return false;
    }
    wlc_gles_viewport(0, 0, static_cast<GLsizei>(width), static_cast<GLsizei>(height));
    wlc_gles_disable(GL_BLEND);
    wlc_gles_buffer_bind(GL_ARRAY_BUFFER, vertexBuffer);
    wlc_gles_active_texture(GL_TEXTURE0);
    wlc_gles_texture_bind(GL_TEXTURE_2D, sourceTexture);
    if (!context.shaderManager->setVec2(state->shaderHandle,
            "uDirection", 1.0f, 0.0f)
            || !wlc_gles_draw_arrays(GL_TRIANGLE_STRIP, 0, 4, attributes,
                    sizeof(attributes) / sizeof(attributes[0]))
            || !checkError(context, "Gaussian blur horizontal destination pass failed")) {
        if (!context.shaderManager->contextIsLost()) {
            wlc_gles_buffer_bind(GL_ARRAY_BUFFER, 0);
            wlc_gles_texture_bind(GL_TEXTURE_2D, 0);
            context.shaderManager->unbind();
        }
        return false;
    }

    if (!wlc_gles_render_target_begin(targetContext, outputFramebuffer,
            width, height, 0.0f, 0.0f, 0.0f, 0.0f)) {
        if (!context.shaderManager->contextIsLost()) context.shaderManager->unbind();
        return false;
    }
    wlc_gles_viewport(0, 0, static_cast<GLsizei>(width), static_cast<GLsizei>(height));
    wlc_gles_disable(GL_BLEND);
    wlc_gles_buffer_bind(GL_ARRAY_BUFFER, vertexBuffer);
    wlc_gles_active_texture(GL_TEXTURE0);
    wlc_gles_texture_bind(GL_TEXTURE_2D, scratchTexture);
    const bool verticalDrawn = context.shaderManager->setVec2(state->shaderHandle,
            "uDirection", 0.0f, 1.0f)
            && wlc_gles_draw_arrays(GL_TRIANGLE_STRIP, 0, 4, attributes,
                    sizeof(attributes) / sizeof(attributes[0]));
    const bool verticalSucceeded = verticalDrawn
            && checkError(context, "Gaussian blur vertical destination pass failed");
    if (!context.shaderManager->contextIsLost()) {
        wlc_gles_buffer_bind(GL_ARRAY_BUFFER, 0);
        wlc_gles_texture_bind(GL_TEXTURE_2D, 0);
        context.shaderManager->unbind();
    }
    if (!verticalSucceeded) {
        setError(context, "Gaussian blur destination pass failed");
        return false;
    }
    return true;
}
