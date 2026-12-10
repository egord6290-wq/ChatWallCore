#include "wlc_gles_texture_pipeline_adapter.h"

#include "wlc_gles_buffer.h"
#include "wlc_gles_program.h"
#include "wlc_gles_shader.h"
#include "wlc_gles_texture.h"

#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

#define CHECK(condition) do { if (!(condition)) return __LINE__; } while (0)

namespace {

struct Trace {
    GLuint nextShader = 10;
    GLuint nextProgram = 20;
    GLuint nextBuffer = 30;
    GLuint nextTexture = 40;
    bool shaderCreateFails = false;
    bool shaderCompileFails = false;
    bool programCreateFails = false;
    bool programLinkFails = false;
    bool bufferCreateFails = false;
    bool textureCreateFails = false;
    bool errorCheckFails = false;
    std::string missingLocation;
    std::string lastError;
    std::string lastLog;
    std::string shaderSourceText;
    std::vector<std::vector<GLfloat>> createdBufferVertices;
    int32_t shaderCreates = 0;
    int32_t shaderCompiles = 0;
    int32_t shaderDeletes = 0;
    int32_t programCreates = 0;
    int32_t programDeletes = 0;
    int32_t bufferCreates = 0;
    int32_t bufferDeletes = 0;
    int32_t textureCreates = 0;
    int32_t textureDeletes = 0;
    int32_t attributeQueries = 0;
    int32_t uniformQueries = 0;
    int32_t errorChecks = 0;
    int32_t attributeBinds = 0;
    int32_t shaderAttaches = 0;
    int32_t bufferSize = 0;
    GLenum bufferTarget = 0;
    GLenum bufferUsage = 0;
    GLuint deletedProgram = 0;
    GLuint deletedBuffer = 0;
    GLuint deletedTexture = 0;
};

Trace* gTrace = nullptr;

void setError(void* userData, const char* message) {
    auto* trace = static_cast<Trace*>(userData);
    if (trace) trace->lastError = message ? message : "";
}
void logMessage(void* userData, const char* message) {
    auto* trace = static_cast<Trace*>(userData);
    if (trace) trace->lastLog = message ? message : "";
}
bool checkError(void* userData, const char*) {
    auto* trace = static_cast<Trace*>(userData);
    if (!trace) return false;
    ++trace->errorChecks;
    return !trace->errorCheckFails;
}

}  // namespace

GLuint glCreateShader(GLenum) {
    if (!gTrace) return 0;
    ++gTrace->shaderCreates;
    return gTrace->shaderCreateFails ? 0 : gTrace->nextShader++;
}
void glShaderSource(GLuint, GLsizei count, const GLchar* const* strings, const GLint* lengths) {
    if (!gTrace || !strings) return;
    for (GLsizei i = 0; i < count; ++i) {
        if (!strings[i]) continue;
        const size_t length = lengths && lengths[i] >= 0
                ? static_cast<size_t>(lengths[i]) : std::strlen(strings[i]);
        gTrace->shaderSourceText.append(strings[i], length);
    }
}
void glCompileShader(GLuint) {
    if (gTrace) ++gTrace->shaderCompiles;
}
void glGetShaderiv(GLuint, GLenum pname, GLint* params) {
    if (gTrace && params) {
        *params = pname == GL_COMPILE_STATUS && !gTrace->shaderCompileFails
                ? GL_TRUE : GL_FALSE;
    }
}
void glGetShaderInfoLog(GLuint, GLsizei, GLsizei*, GLchar* output) {
    if (output) std::strcpy(output, "pipeline shader compile failure");
}
void glDeleteShader(GLuint shader) {
    if (gTrace && shader) ++gTrace->shaderDeletes;
}
GLuint glCreateProgram(void) {
    if (!gTrace) return 0;
    ++gTrace->programCreates;
    return gTrace->programCreateFails ? 0 : gTrace->nextProgram++;
}
void glAttachShader(GLuint, GLuint) {
    if (gTrace) ++gTrace->shaderAttaches;
}
void glBindAttribLocation(GLuint, GLuint, const GLchar*) {
    if (gTrace) ++gTrace->attributeBinds;
}
void glLinkProgram(GLuint) {}
void glGetProgramiv(GLuint, GLenum pname, GLint* params) {
    if (!gTrace || params == nullptr) return;
    if (pname == GL_LINK_STATUS) {
        *params = gTrace->programLinkFails ? GL_FALSE : GL_TRUE;
    } else if (pname == GL_ACTIVE_UNIFORMS) {
        *params = 17;
    } else if (pname == GL_ACTIVE_UNIFORM_MAX_LENGTH) {
        *params = 32;
    } else {
        *params = 0;
    }
}
void glGetProgramInfoLog(GLuint, GLsizei, GLsizei*, GLchar* output) {
    if (output) std::strcpy(output, "pipeline program link failure");
}
void glDeleteProgram(GLuint program) {
    if (gTrace && program) {
        ++gTrace->programDeletes;
        gTrace->deletedProgram = program;
    }
}

GLuint wlc_gles_buffer_create(GLenum target, GLsizeiptr size,
                              const void* data, GLenum usage) {
    if (!gTrace) return 0;
    ++gTrace->bufferCreates;
    gTrace->bufferTarget = target;
    gTrace->bufferSize = size;
    gTrace->bufferUsage = usage;
    if (data != nullptr && size > 0) {
        const auto* values = static_cast<const GLfloat*>(data);
        gTrace->createdBufferVertices.emplace_back(values,
                values + size / static_cast<GLsizeiptr>(sizeof(GLfloat)));
    } else {
        gTrace->createdBufferVertices.emplace_back();
    }
    return gTrace->bufferCreateFails ? 0 : gTrace->nextBuffer++;
}
void wlc_gles_buffer_delete(GLuint buffer) {
    if (gTrace && buffer) {
        ++gTrace->bufferDeletes;
        gTrace->deletedBuffer = buffer;
    }
}
GLuint wlc_gles_texture_create(const WlcTextureSampling&) {
    if (!gTrace) return 0;
    ++gTrace->textureCreates;
    return gTrace->textureCreateFails ? 0 : gTrace->nextTexture++;
}
void wlc_gles_texture_delete(GLuint texture) {
    if (gTrace && texture) {
        ++gTrace->textureDeletes;
        gTrace->deletedTexture = texture;
    }
}
GLint wlc_gles_program_attribute_location(GLuint, const char* name) {
    if (!gTrace) return -1;
    ++gTrace->attributeQueries;
    if (gTrace->missingLocation == name) return -1;
    return std::strcmp(name, "aPosition") == 0 ? 0 : 1;
}
GLint wlc_gles_program_uniform_location(GLuint, const char* name) {
    if (!gTrace) return -1;
    ++gTrace->uniformQueries;
    if (gTrace->missingLocation == name) return -1;
    return gTrace->uniformQueries + 1;
}
void wlc_gles_program_delete(GLuint program) {
    if (gTrace && program) {
        ++gTrace->programDeletes;
        gTrace->deletedProgram = program;
    }
}
void wlc_gles_program_use(GLuint) {}
void wlc_gles_uniform_1i(GLint, GLint) {}
void wlc_gles_uniform_1f(GLint, GLfloat) {}
void wlc_gles_uniform_2f(GLint, GLfloat, GLfloat) {}
void wlc_gles_uniform_4f(GLint, GLfloat, GLfloat, GLfloat, GLfloat) {}
void wlc_gles_uniform_1fv(GLint, GLsizei, const GLfloat*) {}

int main() {
    Trace trace;
    gTrace = &trace;
    const WlcGlesTexturePipelineContext context{&trace, setError, logMessage, checkError};

    WlcGlesTexturePipeline pipeline{};
    CHECK(!wlc_gles_texture_pipeline_ensure(
            {&trace, nullptr, logMessage, checkError}, &pipeline));
    CHECK(!wlc_gles_texture_pipeline_ensure(
            {&trace, setError, logMessage, nullptr}, &pipeline));
    CHECK(!wlc_gles_texture_pipeline_ensure(context, nullptr));
    CHECK(trace.shaderCreates == 0 && trace.bufferCreates == 0
            && trace.textureCreates == 0);

    // Shader creation and compilation failures leave no partial pipeline objects.
    trace.shaderCreateFails = true;
    CHECK(!wlc_gles_texture_pipeline_ensure(context, &pipeline));
    CHECK(trace.lastError == "glCreateShader failed");
    CHECK(trace.programCreates == 0 && trace.bufferCreates == 0);
    trace.shaderCreateFails = false;

    trace.shaderCompileFails = true;
    CHECK(!wlc_gles_texture_pipeline_ensure(context, &pipeline));
    CHECK(trace.lastError.find("pipeline shader compile failure") != std::string::npos);
    CHECK(trace.shaderDeletes == 1 && trace.programCreates == 0);
    CHECK(trace.lastLog.find("Texture pipeline:") == 0);
    trace.shaderCompileFails = false;

    // Program allocation/link failures clean up shaders and any partial program.
    trace.programCreateFails = true;
    CHECK(!wlc_gles_texture_pipeline_ensure(context, &pipeline));
    CHECK(trace.shaderDeletes == 3 && trace.programCreates == 1);
    trace.programCreateFails = false;

    trace.programLinkFails = true;
    CHECK(!wlc_gles_texture_pipeline_ensure(context, &pipeline));
    CHECK(trace.programDeletes == 1 && trace.shaderDeletes == 5);
    CHECK(trace.lastError.find("pipeline program link failure") != std::string::npos);
    trace.programLinkFails = false;

    // Every required attribute and uniform must exist before allocating the VBO/texture.
    trace.missingLocation = "uMask2";
    CHECK(!wlc_gles_texture_pipeline_ensure(context, &pipeline));
    CHECK(trace.programDeletes == 2);
    CHECK(trace.bufferCreates == 0 && trace.textureCreates == 0);
    CHECK(trace.lastError == "Required texture shader attributes are unavailable");
    CHECK(pipeline.shaderProgram == 0 && pipeline.positionAttribute == -1
            && pipeline.texCoordAttribute == -1 && pipeline.blendModeUniform == -1);
    trace.missingLocation.clear();

    // Buffer allocation failure releases the linked program.
    trace.bufferCreateFails = true;
    CHECK(!wlc_gles_texture_pipeline_ensure(context, &pipeline));
    CHECK(trace.programDeletes == 3);
    CHECK(trace.bufferCreates == 2 && trace.textureCreates == 1);
    CHECK(trace.textureDeletes == 1);
    trace.bufferCreateFails = false;

    // Default texture allocation failure releases both buffer and program.
    trace.textureCreateFails = true;
    CHECK(!wlc_gles_texture_pipeline_ensure(context, &pipeline));
    CHECK(trace.programDeletes == 4 && trace.bufferDeletes == 2);
    trace.textureCreateFails = false;

    // GL error after all allocations also rolls the complete bundle back.
    trace.errorCheckFails = true;
    CHECK(!wlc_gles_texture_pipeline_ensure(context, &pipeline));
    CHECK(trace.programDeletes == 5 && trace.bufferDeletes == 4);
    CHECK(trace.textureDeletes == 2);
    CHECK(pipeline.shaderProgram == 0 && pipeline.vertexBuffer == 0
            && pipeline.renderTargetVertexBuffer == 0 && pipeline.defaultTexture == 0);
    CHECK(pipeline.positionAttribute == -1 && pipeline.alphaUniform == -1
            && pipeline.blendModeUniform == -1);
    trace.errorCheckFails = false;

    // A successful pipeline publishes all handles and all required locations.
    CHECK(wlc_gles_texture_pipeline_ensure(context, &pipeline));
    // Channel mode 2 preserves source RGB while moving red into alpha.
    // Channel mode 4 previews the red-derived alpha mask as opaque grayscale.
    CHECK(trace.shaderSourceText.find("color=vec4(color.rgb,color.r)") != std::string::npos);
    CHECK(trace.shaderSourceText.find("color=vec4(color.r,color.r,color.r,1.0)") != std::string::npos);
    CHECK(trace.shaderSourceText.find("color=vec4(1.0,1.0,1.0,color.r)") == std::string::npos);
    CHECK(pipeline.shaderProgram != 0 && pipeline.vertexBuffer != 0
            && pipeline.renderTargetVertexBuffer != 0
            && pipeline.renderTargetVertexBuffer != pipeline.vertexBuffer
            && pipeline.defaultTexture != 0);
    CHECK(trace.createdBufferVertices.size() >= 2);
    const auto& presentationVertices = trace.createdBufferVertices[
            trace.createdBufferVertices.size() - 2];
    const auto& renderTargetVertices = trace.createdBufferVertices.back();
    CHECK(presentationVertices.size() == 16 && renderTargetVertices.size() == 16);
    CHECK(presentationVertices[3] == 1.0f && presentationVertices[7] == 1.0f
            && presentationVertices[11] == 0.0f && presentationVertices[15] == 0.0f);
    CHECK(renderTargetVertices[3] == 0.0f && renderTargetVertices[7] == 0.0f
            && renderTargetVertices[11] == 1.0f && renderTargetVertices[15] == 1.0f);
    CHECK(pipeline.positionAttribute == 0 && pipeline.texCoordAttribute == 1);
    CHECK(pipeline.samplerUniform >= 0 && pipeline.alphaUniform >= 0
            && pipeline.tintUniform >= 0 && pipeline.maskSamplerUniform >= 0
            && pipeline.mask2SamplerUniform >= 0 && pipeline.mask2EnabledUniform >= 0
            && pipeline.mask2ModeUniform >= 0 && pipeline.maskCombineUniform >= 0
            && pipeline.maskEnabledUniform >= 0 && pipeline.maskModeUniform >= 0
            && pipeline.channelModeUniform >= 0 && pipeline.blendModeUniform >= 0);
    CHECK(trace.attributeQueries == 10 && trace.uniformQueries == 60);
    CHECK(trace.bufferTarget == GL_ARRAY_BUFFER && trace.bufferUsage == GL_STATIC_DRAW);
    CHECK(trace.bufferSize == 16 * static_cast<int32_t>(sizeof(GLfloat)));
    CHECK(trace.errorChecks == 2);

    // Ensure is idempotent for a complete pipeline: no extra GL object allocation.
    const int32_t shadersBeforeCache = trace.shaderCreates;
    const int32_t buffersBeforeCache = trace.bufferCreates;
    const int32_t texturesBeforeCache = trace.textureCreates;
    CHECK(wlc_gles_texture_pipeline_ensure(context, &pipeline));
    CHECK(trace.shaderCreates == shadersBeforeCache
            && trace.bufferCreates == buffersBeforeCache
            && trace.textureCreates == texturesBeforeCache);

    // A partial bundle is not silently accepted: it is cleaned and reported for retry.
    WlcGlesTexturePipeline partial{};
    partial.shaderProgram = 900;
    partial.defaultTexture = 901;
    partial.alphaUniform = 12;
    const int32_t programDeletesBeforePartial = trace.programDeletes;
    const int32_t textureDeletesBeforePartial = trace.textureDeletes;
    CHECK(!wlc_gles_texture_pipeline_ensure(context, &partial));
    CHECK(trace.programDeletes == programDeletesBeforePartial + 1);
    CHECK(trace.textureDeletes == textureDeletesBeforePartial + 1);
    CHECK(partial.shaderProgram == 0 && partial.defaultTexture == 0);
    CHECK(partial.alphaUniform == -1);
    CHECK(trace.lastError.find("partial resources") != std::string::npos);

    // Destroy resets every handle and location and is safe to repeat.
    CHECK(wlc_gles_texture_pipeline_ensure(context, &pipeline));
    wlc_gles_texture_pipeline_destroy(&pipeline);
    CHECK(pipeline.shaderProgram == 0 && pipeline.vertexBuffer == 0
            && pipeline.renderTargetVertexBuffer == 0 && pipeline.defaultTexture == 0);
    CHECK(pipeline.positionAttribute == -1 && pipeline.texCoordAttribute == -1
            && pipeline.samplerUniform == -1 && pipeline.alphaUniform == -1
            && pipeline.tintUniform == -1 && pipeline.maskSamplerUniform == -1
            && pipeline.mask2SamplerUniform == -1 && pipeline.mask2EnabledUniform == -1
            && pipeline.mask2ModeUniform == -1 && pipeline.maskCombineUniform == -1
            && pipeline.maskEnabledUniform == -1 && pipeline.maskModeUniform == -1
            && pipeline.channelModeUniform == -1 && pipeline.blendModeUniform == -1);
    const int32_t programsAfterDestroy = trace.programDeletes;
    const int32_t buffersAfterDestroy = trace.bufferDeletes;
    const int32_t texturesAfterDestroy = trace.textureDeletes;
    wlc_gles_texture_pipeline_destroy(&pipeline);
    CHECK(trace.programDeletes == programsAfterDestroy
            && trace.bufferDeletes == buffersAfterDestroy
            && trace.textureDeletes == texturesAfterDestroy);
    wlc_gles_texture_pipeline_destroy(nullptr);

    gTrace = nullptr;
    return 0;
}
