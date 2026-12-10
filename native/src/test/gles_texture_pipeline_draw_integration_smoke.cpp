#include "wlc_gles_texture_draw_adapter.h"
#include "wlc_gles_texture_pipeline_adapter.h"
#include "wlc_gles_buffer.h"
#include "wlc_gles_draw.h"
#include "wlc_gles_program.h"
#include "wlc_gles_state.h"
#include "wlc_gles_texture.h"

#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

#define CHECK(condition) do { if (!(condition)) return __LINE__; } while (0)

namespace {
struct Trace {
    GLuint nextShader = 1, nextProgram = 20, nextBuffer = 30, nextTexture = 40;
    GLuint currentProgram = 0, arrayBuffer = 0, boundTexture = 0;
    bool shaderCompileFails = false, programLinkFails = false;
    bool drawCheckFails = false;
    std::string error;
    std::vector<std::string> calls;
    int32_t enabledAttributes = 0, disabledAttributes = 0;
    int32_t uniform1iCalls = 0, uniform1fCalls = 0, uniform4fCalls = 0;
    int32_t draws = 0, viewportWidth = 0, viewportHeight = 0;
    int32_t lastCount = 0, lastFirst = -1;
    GLenum lastMode = 0, lastType = 0;
    GLsizei lastStride = 0;
    uintptr_t offsets[2] = {};
    GLuint indices[2] = {};
    GLint sizes[2] = {};
} *g = nullptr;

void setError(void* data, const char* message) {
    auto* t = static_cast<Trace*>(data);
    t->error = message ? message : "";
}
bool checkError(void* data, const char*) {
    return !static_cast<Trace*>(data)->drawCheckFails;
}
void logMessage(void*, const char*) {}
}

GLuint glCreateShader(GLenum) { return g ? g->nextShader++ : 0; }
void glShaderSource(GLuint, GLsizei, const GLchar* const*, const GLint*) {}
void glCompileShader(GLuint) {}
void glGetShaderiv(GLuint, GLenum pname, GLint* value) {
    if (value) *value = pname == GL_COMPILE_STATUS && !g->shaderCompileFails ? GL_TRUE : GL_FALSE;
}
void glGetShaderInfoLog(GLuint, GLsizei, GLsizei*, GLchar* output) {
    if (output) std::strcpy(output, "stub compile failure");
}
void glDeleteShader(GLuint) {}
GLuint glCreateProgram() { return g ? g->nextProgram++ : 0; }
void glAttachShader(GLuint, GLuint) {}
void glBindAttribLocation(GLuint, GLuint, const GLchar*) {}
void glLinkProgram(GLuint) {}
void glGetProgramiv(GLuint, GLenum pname, GLint* value) {
    if (value == nullptr) return;
    if (pname == GL_LINK_STATUS) {
        *value = g->programLinkFails ? GL_FALSE : GL_TRUE;
    } else if (pname == GL_ACTIVE_UNIFORMS) {
        *value = 17;
    } else if (pname == GL_ACTIVE_UNIFORM_MAX_LENGTH) {
        *value = 32;
    } else {
        *value = 0;
    }
}
void glGetProgramInfoLog(GLuint, GLsizei, GLsizei*, GLchar* output) {
    if (output) std::strcpy(output, "stub link failure");
}
void glDeleteProgram(GLuint) {}
void glEnableVertexAttribArray(GLuint index) {
    ++g->enabledAttributes;
    g->calls.push_back("enable:" + std::to_string(index));
}
void glDisableVertexAttribArray(GLuint index) {
    ++g->disabledAttributes;
    g->calls.push_back("disable:" + std::to_string(index));
}
void glVertexAttribPointer(GLuint index, GLint size, GLenum type, GLboolean,
                           GLsizei stride, const void* pointer) {
    const int slot = index < 2 ? static_cast<int>(index) : 0;
    g->indices[slot] = index;
    g->sizes[slot] = size;
    g->lastType = type;
    g->lastStride = stride;
    g->offsets[slot] = reinterpret_cast<uintptr_t>(pointer);
    g->calls.push_back("pointer:" + std::to_string(index));
}
void glDrawArrays(GLenum mode, GLint first, GLsizei count) {
    ++g->draws; g->lastMode = mode; g->lastFirst = first; g->lastCount = count;
    g->calls.push_back("draw");
}

GLuint wlc_gles_buffer_create(GLenum, GLsizeiptr, const void*, GLenum) { return g->nextBuffer++; }
void wlc_gles_buffer_delete(GLuint) {}
void wlc_gles_buffer_bind(GLenum, GLuint buffer) {
    g->arrayBuffer = buffer;
    g->calls.push_back("buffer:" + std::to_string(buffer));
}
GLuint wlc_gles_texture_create(const WlcTextureSampling&) { return g->nextTexture++; }
void wlc_gles_texture_delete(GLuint) {}
void wlc_gles_texture_bind(GLenum, GLuint texture) {
    g->boundTexture = texture;
    g->calls.push_back("texture:" + std::to_string(texture));
}
GLint wlc_gles_program_attribute_location(GLuint, const char* name) {
    return std::strcmp(name, "aPosition") == 0 ? 0 : 1;
}
GLint wlc_gles_program_uniform_location(GLuint, const char* name) {
    static const char* names[] = {"uTexture", "uAlpha", "uTint", "uMask",
        "uMask2", "uMask2Enabled", "uMask2Mode", "uMaskCombine",
        "uMaskEnabled", "uMaskMode", "uChannelMode", "uBlendMode"};
    for (GLint i = 0; i < 12; ++i) if (std::strcmp(name, names[i]) == 0) return i + 2;
    return -1;
}
void wlc_gles_program_use(GLuint program) {
    g->currentProgram = program;
    g->calls.push_back("program:" + std::to_string(program));
}
void wlc_gles_program_delete(GLuint) {}
void wlc_gles_uniform_1i(GLint, GLint) { ++g->uniform1iCalls; }
void wlc_gles_uniform_1f(GLint, GLfloat) { ++g->uniform1fCalls; }
void wlc_gles_uniform_4f(GLint, GLfloat, GLfloat, GLfloat, GLfloat) { ++g->uniform4fCalls; }
void wlc_gles_uniform_2f(GLint, GLfloat, GLfloat) {}
void wlc_gles_uniform_1fv(GLint, GLsizei, const GLfloat*) {}
void wlc_gles_viewport(GLint x, GLint y, GLsizei width, GLsizei height) {
    if (x == 0 && y == 0) { g->viewportWidth = width; g->viewportHeight = height; }
    g->calls.push_back("viewport");
}
void wlc_gles_active_texture(GLenum) { g->calls.push_back("active-texture"); }
void wlc_gles_disable(GLenum) { g->calls.push_back("disable-blend"); }

int main() {
    Trace trace;
    g = &trace;
    WlcGlesTexturePipeline pipeline{};
    const WlcGlesTexturePipelineContext pipelineContext{&trace, setError, logMessage, checkError};
    const WlcGlesTextureDrawContext drawContext{&trace, setError, checkError};

    // Build the real production pipeline, then pass that exact state to the real draw adapter.
    CHECK(wlc_gles_texture_pipeline_ensure(pipelineContext, &pipeline));
    CHECK(pipeline.shaderProgram != 0 && pipeline.vertexBuffer != 0
            && pipeline.defaultTexture != 0);
    const GLuint sourceTexture = 777;

    // Invalid viewport/resources are rejected before any GLES state mutation.
    const size_t callsBeforeInvalid = trace.calls.size();
    CHECK(!wlc_gles_texture_draw_fullscreen(drawContext, pipeline, sourceTexture,
            0, 480, "draw failed"));
    CHECK(trace.error == "Invalid GLES full-screen texture draw viewport");
    CHECK(trace.calls.size() == callsBeforeInvalid);
    CHECK(!wlc_gles_texture_draw_fullscreen(drawContext, pipeline, 0,
            640, 480, "draw failed"));
    CHECK(trace.calls.size() == callsBeforeInvalid);

    // Successful draw uses the pipeline's program/VBO/locations and requested viewport.
    CHECK(wlc_gles_texture_draw_fullscreen(drawContext, pipeline, sourceTexture,
            640, 480, "draw failed"));
    CHECK(trace.viewportWidth == 640 && trace.viewportHeight == 480);
    CHECK(trace.currentProgram == 0 && trace.arrayBuffer == 0);
    CHECK(trace.boundTexture == sourceTexture);
    CHECK(trace.draws == 1 && trace.lastMode == GL_TRIANGLE_STRIP
            && trace.lastFirst == 0 && trace.lastCount == 4);
    CHECK(trace.enabledAttributes == 2 && trace.disabledAttributes == 2);
    CHECK(trace.indices[0] == 0 && trace.indices[1] == 1);
    CHECK(trace.sizes[0] == 2 && trace.sizes[1] == 2);
    CHECK(trace.lastType == GL_FLOAT && trace.lastStride == 4 * static_cast<GLsizei>(sizeof(GLfloat)));
    CHECK(trace.offsets[0] == 0 && trace.offsets[1] == 2 * sizeof(GLfloat));
    CHECK(trace.uniform1iCalls == 1 && trace.uniform1fCalls == 4
            && trace.uniform4fCalls == 1);
    CHECK(trace.calls.front() == "viewport");
    CHECK(trace.calls[1] == "program:" + std::to_string(pipeline.shaderProgram));
    CHECK(trace.calls.back() == "program:0");

    // A post-draw GL error is propagated, but transient program/VBO bindings are still released.
    trace.drawCheckFails = true;
    const int32_t drawsBeforeError = trace.draws;
    CHECK(!wlc_gles_texture_draw_fullscreen(drawContext, pipeline, sourceTexture,
            320, 240, "expected draw error"));
    CHECK(trace.draws == drawsBeforeError + 1);
    CHECK(trace.currentProgram == 0 && trace.arrayBuffer == 0);
    trace.drawCheckFails = false;

    // Missing error callback and invalid pipeline are rejected without drawing.
    const int32_t drawsBeforeReject = trace.draws;
    CHECK(!wlc_gles_texture_draw_fullscreen(
            {&trace, setError, nullptr}, pipeline, sourceTexture, 320, 240, "unused"));
    WlcGlesTexturePipeline invalid = pipeline;
    invalid.positionAttribute = -1;
    CHECK(!wlc_gles_texture_draw_fullscreen(drawContext, invalid, sourceTexture,
            320, 240, "unused"));
    CHECK(trace.draws == drawsBeforeReject);

    wlc_gles_texture_pipeline_destroy(&pipeline);
    CHECK(pipeline.shaderProgram == 0 && pipeline.vertexBuffer == 0
            && pipeline.defaultTexture == 0);
    g = nullptr;
    return 0;
}
