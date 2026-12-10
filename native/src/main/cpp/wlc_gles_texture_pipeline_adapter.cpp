#include "wlc_gles_texture_pipeline_adapter.h"

#include "wlc_gles_buffer.h"
#include "wlc_gles_program.h"
#include "wlc_gles_shader.h"
#include "wlc_gles_shader_manager.h"
#include "wlc_gles_texture.h"
#include "wlc_gles_shader_validation.h"

#include <cstdio>

namespace {

void setError(const WlcGlesTexturePipelineContext& context, const char* message) {
    if (context.setError != nullptr) context.setError(context.userData, message);
}

void logMessage(const WlcGlesTexturePipelineContext& context, const char* message) {
    if (context.logMessage != nullptr) context.logMessage(context.userData, message);
}

bool checkError(const WlcGlesTexturePipelineContext& context, const char* operation) {
    return context.checkError != nullptr
            && context.checkError(context.userData, operation);
}

void destroyObjects(WlcGlesTexturePipeline* pipeline) {
    if (pipeline == nullptr) return;
    const bool contextCurrent = pipeline->shaderManager == nullptr
            || !pipeline->shaderManager->contextIsLost();
    if (contextCurrent && pipeline->defaultTexture != 0) {
        wlc_gles_texture_delete(pipeline->defaultTexture);
    }
    pipeline->defaultTexture = 0;
    if (contextCurrent && pipeline->vertexBuffer != 0) {
        wlc_gles_buffer_delete(pipeline->vertexBuffer);
    }
    pipeline->vertexBuffer = 0;
    if (contextCurrent && pipeline->renderTargetVertexBuffer != 0) {
        wlc_gles_buffer_delete(pipeline->renderTargetVertexBuffer);
    }
    pipeline->renderTargetVertexBuffer = 0;
    if (pipeline->shaderHandle != 0 && pipeline->shaderManager != nullptr) {
        if (contextCurrent) pipeline->shaderManager->release(pipeline->shaderHandle);
        pipeline->shaderHandle = 0;
        pipeline->shaderManager = nullptr;
        pipeline->shaderProgram = 0;
    } else {
        if (contextCurrent && pipeline->shaderProgram != 0) {
            wlc_gles_program_delete(pipeline->shaderProgram);
        }
        pipeline->shaderProgram = 0;
    }
}

}  // namespace

bool wlc_gles_texture_pipeline_ensure(
        const WlcGlesTexturePipelineContext& context,
        WlcGlesTexturePipeline* pipeline) {
    if (pipeline == nullptr || context.setError == nullptr
            || context.checkError == nullptr) {
        setError(context, "Invalid GLES texture pipeline context or output");
        return false;
    }
    if (pipeline->shaderProgram != 0 && pipeline->vertexBuffer != 0
            && pipeline->renderTargetVertexBuffer != 0 && pipeline->defaultTexture != 0) {
        return true;
    }
    if (pipeline->shaderProgram != 0 || pipeline->shaderHandle != 0 || pipeline->vertexBuffer != 0
            || pipeline->renderTargetVertexBuffer != 0 || pipeline->defaultTexture != 0) {
        wlc_gles_texture_pipeline_destroy(pipeline);
        setError(context, "Texture pipeline contained partial resources; reset before retry");
        return false;
    }

    static const char* vertexSource =
        "attribute vec2 aPosition;\n"
        "attribute vec2 aTexCoord;\n"
        "varying vec2 vTexCoord;\n"
        "void main(){ gl_Position=vec4(aPosition,0.0,1.0); vTexCoord=aTexCoord; }";
    static const char* fragmentSource =
        "precision mediump float;\n"
        "varying vec2 vTexCoord;\n"
        "uniform sampler2D uTexture;\n"
        "uniform float uAlpha;\n"
        "uniform vec4 uTint;\n"
        "uniform sampler2D uMask;\n"
        "uniform float uMaskEnabled;\n"
        "uniform float uMaskMode;\n"
        "uniform sampler2D uMask2;\n"
        "uniform float uMask2Enabled;\n"
        "uniform float uMask2Mode;\n"
        "uniform float uMaskCombine;\n"
        "uniform float uChannelMode;\n"
        "uniform float uBlendMode;\n"
        "float sampleMask(vec4 c,float mode){ if(mode<0.5) return c.a; if(mode<1.5) return dot(c.rgb,vec3(0.299,0.587,0.114)); if(mode<2.5) return c.r; return c.g; }\n"
        "void main(){ vec4 color=texture2D(uTexture,vTexCoord); if(uChannelMode>0.5){ if(uChannelMode<1.5) color=vec4(color.r,color.r,color.r,1.0); else if(uChannelMode<2.5) color=vec4(color.rgb,color.r); else if(uChannelMode<3.5) color=vec4(color.r,color.r,color.r,color.g); else color=vec4(color.r,color.r,color.r,1.0); } float m1=1.0; float m2=1.0; if(uMaskEnabled>0.5) m1=sampleMask(texture2D(uMask,vTexCoord),uMaskMode); if(uMask2Enabled>0.5) m2=sampleMask(texture2D(uMask2,vTexCoord),uMask2Mode); float maskValue=m1; if(uMask2Enabled>0.5){ if(uMaskCombine<0.5) maskValue=m1*m2; else if(uMaskCombine<1.5) maskValue=min(m1,m2); else if(uMaskCombine<2.5) maskValue=max(m1,m2); else maskValue=min(1.0,m1+m2); } float outAlpha=color.a*uAlpha*uTint.a*maskValue; vec3 outRgb=color.rgb*uTint.rgb; if(uBlendMode>2.5 && uBlendMode<3.5) outRgb*=outAlpha; else if(uBlendMode>3.5) outRgb*=uAlpha*uTint.a*maskValue; gl_FragColor=vec4(outRgb,outAlpha); }";

    if (context.shaderManager != nullptr) {
        static const char* vertexSourceEs3 =
            "#version 300 es\n"
            "in vec2 aPosition;\n"
            "in vec2 aTexCoord;\n"
            "out vec2 vTexCoord;\n"
            "void main(){ gl_Position=vec4(aPosition,0.0,1.0); vTexCoord=aTexCoord; }";
        static const char* fragmentSourceEs3 =
            "#version 300 es\n"
            "precision mediump float;\n"
            "in vec2 vTexCoord;\n"
            "out vec4 fragColor;\n"
            "uniform sampler2D uTexture;\n"
            "uniform float uAlpha;\n"
            "uniform vec4 uTint;\n"
            "uniform sampler2D uMask;\n"
            "uniform float uMaskEnabled;\n"
            "uniform float uMaskMode;\n"
            "uniform sampler2D uMask2;\n"
            "uniform float uMask2Enabled;\n"
            "uniform float uMask2Mode;\n"
            "uniform float uMaskCombine;\n"
            "uniform float uChannelMode;\n"
            "uniform float uBlendMode;\n"
            "float sampleMask(vec4 c,float mode){ if(mode<0.5) return c.a; if(mode<1.5) return dot(c.rgb,vec3(0.299,0.587,0.114)); if(mode<2.5) return c.r; return c.g; }\n"
            "void main(){ vec4 color=texture(uTexture,vTexCoord); if(uChannelMode>0.5){ if(uChannelMode<1.5) color=vec4(color.r,color.r,color.r,1.0); else if(uChannelMode<2.5) color=vec4(color.rgb,color.r); else if(uChannelMode<3.5) color=vec4(color.r,color.r,color.r,color.g); else color=vec4(color.r,color.r,color.r,1.0); } float m1=1.0; float m2=1.0; if(uMaskEnabled>0.5) m1=sampleMask(texture(uMask,vTexCoord),uMaskMode); if(uMask2Enabled>0.5) m2=sampleMask(texture(uMask2,vTexCoord),uMask2Mode); float maskValue=m1; if(uMask2Enabled>0.5){ if(uMaskCombine<0.5) maskValue=m1*m2; else if(uMaskCombine<1.5) maskValue=min(m1,m2); else if(uMaskCombine<2.5) maskValue=max(m1,m2); else maskValue=min(1.0,m1+m2); } float outAlpha=color.a*uAlpha*uTint.a*maskValue; vec3 outRgb=color.rgb*uTint.rgb; if(uBlendMode>2.5 && uBlendMode<3.5) outRgb*=outAlpha; else if(uBlendMode>3.5) outRgb*=uAlpha*uTint.a*maskValue; fragColor=vec4(outRgb,outAlpha); }";

        static const WlcGlesShaderAttributeDesc attributes[] = {
            {"aPosition", 0, true},
            {"aTexCoord", 1, true}
        };
        static const WlcGlesShaderUniformDesc uniforms[] = {
            {"uTexture", WlcGlesUniformType::Sampler2D, true},
            {"uAlpha", WlcGlesUniformType::Float, true},
            {"uTint", WlcGlesUniformType::Vec4, true},
            {"uMask", WlcGlesUniformType::Sampler2D, true},
            {"uMaskEnabled", WlcGlesUniformType::Float, true},
            {"uMaskMode", WlcGlesUniformType::Float, true},
            {"uMask2", WlcGlesUniformType::Sampler2D, true},
            {"uMask2Enabled", WlcGlesUniformType::Float, true},
            {"uMask2Mode", WlcGlesUniformType::Float, true},
            {"uMaskCombine", WlcGlesUniformType::Float, true},
            {"uChannelMode", WlcGlesUniformType::Float, true},
            {"uBlendMode", WlcGlesUniformType::Float, true}
        };
        const WlcGlesShaderDesc descriptor = {
            "builtin.texture.quad",
            1,
            vertexSource,
            fragmentSource,
            vertexSourceEs3,
            fragmentSourceEs3,
            attributes,
            static_cast<uint32_t>(sizeof(attributes) / sizeof(attributes[0])),
            uniforms,
            static_cast<uint32_t>(sizeof(uniforms) / sizeof(uniforms[0]))
        };
        WlcGlesShaderHandle handle = 0;
        if (!context.shaderManager->resolve(descriptor, &handle)) {
            setError(context, "Unable to resolve standard texture shader");
            logMessage(context, "Texture pipeline: Shader Manager resolution failed");
            return false;
        }
        pipeline->shaderManager = context.shaderManager;
        pipeline->shaderHandle = handle;
        bool bindingsValid = context.shaderManager->getProgramObject(
                handle, &pipeline->shaderProgram)
            && context.shaderManager->getAttributeLocation(
                handle, "aPosition", &pipeline->positionAttribute)
            && context.shaderManager->getAttributeLocation(
                handle, "aTexCoord", &pipeline->texCoordAttribute)
            && context.shaderManager->getUniformLocation(
                handle, "uTexture", &pipeline->samplerUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uAlpha", &pipeline->alphaUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uTint", &pipeline->tintUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uMask", &pipeline->maskSamplerUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uMask2", &pipeline->mask2SamplerUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uMask2Enabled", &pipeline->mask2EnabledUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uMask2Mode", &pipeline->mask2ModeUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uMaskCombine", &pipeline->maskCombineUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uMaskEnabled", &pipeline->maskEnabledUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uMaskMode", &pipeline->maskModeUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uChannelMode", &pipeline->channelModeUniform)
            && context.shaderManager->getUniformLocation(
                handle, "uBlendMode", &pipeline->blendModeUniform);
        if (!bindingsValid) {
            wlc_gles_texture_pipeline_destroy(pipeline);
            return false;
        }
    } else {
        char diagnostic[512] = {};
        pipeline->shaderProgram = wlc_gles_build_program(
                vertexSource, fragmentSource, diagnostic, sizeof(diagnostic));
        if (pipeline->shaderProgram == 0) {
            const char* message = diagnostic[0] == '\0'
                    ? "OpenGL ES program creation failed" : diagnostic;
            setError(context, message);
            char log[640] = {};
            std::snprintf(log, sizeof(log), "Texture pipeline: %s", message);
            logMessage(context, log);
            return false;
        }

        const GLuint program = pipeline->shaderProgram;
        pipeline->positionAttribute = wlc_gles_program_attribute_location(program, "aPosition");
        pipeline->texCoordAttribute = wlc_gles_program_attribute_location(program, "aTexCoord");
        pipeline->samplerUniform = wlc_gles_program_uniform_location(program, "uTexture");
        pipeline->alphaUniform = wlc_gles_program_uniform_location(program, "uAlpha");
        pipeline->tintUniform = wlc_gles_program_uniform_location(program, "uTint");
        pipeline->maskSamplerUniform = wlc_gles_program_uniform_location(program, "uMask");
        pipeline->mask2SamplerUniform = wlc_gles_program_uniform_location(program, "uMask2");
        pipeline->mask2EnabledUniform = wlc_gles_program_uniform_location(program, "uMask2Enabled");
        pipeline->mask2ModeUniform = wlc_gles_program_uniform_location(program, "uMask2Mode");
        pipeline->maskCombineUniform = wlc_gles_program_uniform_location(program, "uMaskCombine");
        pipeline->maskEnabledUniform = wlc_gles_program_uniform_location(program, "uMaskEnabled");
        pipeline->maskModeUniform = wlc_gles_program_uniform_location(program, "uMaskMode");
        pipeline->channelModeUniform = wlc_gles_program_uniform_location(program, "uChannelMode");
        pipeline->blendModeUniform = wlc_gles_program_uniform_location(program, "uBlendMode");
    }
    const int32_t locations[] = {
        pipeline->positionAttribute, pipeline->texCoordAttribute,
        pipeline->samplerUniform, pipeline->alphaUniform, pipeline->tintUniform,
        pipeline->maskSamplerUniform, pipeline->mask2SamplerUniform,
        pipeline->mask2EnabledUniform, pipeline->mask2ModeUniform,
        pipeline->maskCombineUniform, pipeline->maskEnabledUniform,
        pipeline->maskModeUniform, pipeline->channelModeUniform,
        pipeline->blendModeUniform
    };
    if (!wlc_gles_shader_locations_valid(
            locations, sizeof(locations) / sizeof(locations[0]))) {
        setError(context, "Required texture shader attributes are unavailable");
        wlc_gles_texture_pipeline_destroy(pipeline);
        return false;
    }

    static const GLfloat vertices[] = {
        -1.0f, -1.0f, 0.0f, 1.0f,
         1.0f, -1.0f, 1.0f, 1.0f,
        -1.0f,  1.0f, 0.0f, 0.0f,
         1.0f,  1.0f, 1.0f, 0.0f
    };
    // Presentation geometry treats uploaded Android pixel row zero as the top.
    // Render-target copies instead preserve GL's native bottom-left texture origin.
    static const GLfloat renderTargetVertices[] = {
        -1.0f, -1.0f, 0.0f, 0.0f,
         1.0f, -1.0f, 1.0f, 0.0f,
        -1.0f,  1.0f, 0.0f, 1.0f,
         1.0f,  1.0f, 1.0f, 1.0f
    };
    pipeline->vertexBuffer = wlc_gles_buffer_create(
            GL_ARRAY_BUFFER, sizeof(vertices), vertices, GL_STATIC_DRAW);
    pipeline->renderTargetVertexBuffer = wlc_gles_buffer_create(
            GL_ARRAY_BUFFER, sizeof(renderTargetVertices), renderTargetVertices, GL_STATIC_DRAW);
    pipeline->defaultTexture = wlc_gles_texture_create(WlcTextureSampling{});
    if (pipeline->vertexBuffer == 0 || pipeline->renderTargetVertexBuffer == 0
            || pipeline->defaultTexture == 0) {
        setError(context, "Unable to allocate texture pipeline resources");
        wlc_gles_texture_pipeline_destroy(pipeline);
        return false;
    }
    if (!checkError(context, "Texture pipeline initialization failed")) {
        wlc_gles_texture_pipeline_destroy(pipeline);
        return false;
    }
    return true;
}

void wlc_gles_texture_pipeline_destroy(WlcGlesTexturePipeline* pipeline) {
    if (pipeline == nullptr) return;
    destroyObjects(pipeline);
    pipeline->positionAttribute = -1;
    pipeline->texCoordAttribute = -1;
    pipeline->samplerUniform = -1;
    pipeline->alphaUniform = -1;
    pipeline->tintUniform = -1;
    pipeline->maskSamplerUniform = -1;
    pipeline->mask2SamplerUniform = -1;
    pipeline->mask2EnabledUniform = -1;
    pipeline->mask2ModeUniform = -1;
    pipeline->maskCombineUniform = -1;
    pipeline->maskEnabledUniform = -1;
    pipeline->maskModeUniform = -1;
    pipeline->channelModeUniform = -1;
    pipeline->blendModeUniform = -1;
    pipeline->shaderHandle = 0;
    pipeline->shaderManager = nullptr;
}
