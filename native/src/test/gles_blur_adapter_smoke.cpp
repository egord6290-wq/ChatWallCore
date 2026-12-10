#include "wlc_gles_blur_adapter.h"

#include "wlc_gles_buffer.h"
#include "wlc_gles_draw.h"
#include "wlc_gles_framebuffer.h"
#include "wlc_gles_program.h"
#include "wlc_gles_shader.h"
#include "wlc_gles_state.h"
#include "wlc_gles_texture.h"
#include "wlc_gles_shader_manager.h"

#include <cstdint>
#include <cstdio>
#include <algorithm>
#include <cstring>
#include <string>
#include <vector>

#define CHECK(condition) do { if (!(condition)) { std::fprintf(stderr, "CHECK failed at %d: %s\\n", __LINE__, #condition); return __LINE__; } } while (0)

namespace {

struct Trace {
    GLuint nextTexture = 10;
    GLuint nextFramebuffer = 20;
    GLuint nextProgram = 30;
    bool framebufferComplete = true;
    bool failShaderCompile = false;
    bool failProgramLink = false;
    bool drawFails = false;
    int32_t drawFailAt = -1;
    int32_t drawCalls = 0;
    int32_t checkCalls = 0;
    int32_t failCheckAt = -1;
    int32_t attributeQueries = 0;
    int32_t uniformQueries = 0;
    int32_t programDeletes = 0;
    int32_t textureDeletes = 0;
    int32_t framebufferDeletes = 0;
    int32_t scratchAllocations = 0;
    int32_t textureBinds = 0;
    int32_t framebufferBinds = 0;
    int32_t viewportCalls = 0;
    int32_t programCreateCalls = 0;
    int32_t shaderCompileCalls = 0;
    int32_t shaderDeletes = 0;
    int32_t failedProgramDeletes = 0;
    GLuint nextShader = 100;
    int32_t programUses = 0;
    int32_t bufferAllocations = 0;
    int32_t uniformCalls = 0;
    GLuint boundFramebuffer = 0;
    GLuint boundTexture = 0;
    GLuint attachedTexture = 0;
    GLuint lastProgram = 0;
    GLint lastViewportWidth = 0;
    GLint lastViewportHeight = 0;
    std::vector<GLuint> attachedTextures;
    std::vector<GLuint> sampledTextures;
    std::vector<GLuint> drawFramebuffers;
    std::string shaderSourceText;
    std::string lastError;
    std::string lastLog;
    std::string missingLocation;
};

Trace* gTrace = nullptr;

void setError(void* userData, const char* message) {
    auto* trace = static_cast<Trace*>(userData);
    if (trace) trace->lastError = message ? message : "";
}
bool isContextLost(void*) { return false; }
bool checkError(void* userData, const char*) {
    auto* trace = static_cast<Trace*>(userData);
    if (!trace) return false;
    ++trace->checkCalls;
    return trace->failCheckAt != trace->checkCalls;
}
void logMessage(void* userData, const char* message) {
    auto* trace = static_cast<Trace*>(userData);
    if (trace) trace->lastLog = message ? message : "";
}

}  // namespace

GLuint glCreateShader(GLenum) {
    return gTrace ? gTrace->nextShader++ : 0;
}
void glShaderSource(GLuint, GLsizei count, const GLchar* const* sources, const GLint*) {
    if (gTrace && sources != nullptr) {
        for (GLsizei i = 0; i < count; ++i) {
            if (sources[i] != nullptr) gTrace->shaderSourceText += sources[i];
        }
    }
}
void glCompileShader(GLuint) {
    if (gTrace) ++gTrace->shaderCompileCalls;
}
void glGetShaderiv(GLuint, GLenum pname, GLint* params) {
    if (!gTrace || !params) return;
    *params = (pname == GL_COMPILE_STATUS && !gTrace->failShaderCompile) ? GL_TRUE : GL_FALSE;
}
void glGetShaderInfoLog(GLuint, GLsizei, GLsizei*, GLchar* output) {
    if (output) std::strcpy(output, "synthetic shader compile failure");
}
void glDeleteShader(GLuint shader) {
    if (gTrace && shader) ++gTrace->shaderDeletes;
}
GLuint glCreateProgram(void) {
    if (!gTrace) return 0;
    ++gTrace->programCreateCalls;
    return gTrace->nextProgram++;
}
void glAttachShader(GLuint, GLuint) {}
void glBindAttribLocation(GLuint, GLuint, const GLchar*) {}
void glLinkProgram(GLuint) {}
void glGetProgramiv(GLuint, GLenum pname, GLint* params) {
    if (!gTrace || !params) return;
    if (pname == GL_LINK_STATUS) {
        *params = gTrace->failProgramLink ? GL_FALSE : GL_TRUE;
    } else if (pname == GL_ACTIVE_UNIFORMS) {
        *params = 5;
    } else if (pname == GL_ACTIVE_UNIFORM_MAX_LENGTH) {
        *params = 16;
    } else {
        *params = 0;
    }
}
void glGetProgramInfoLog(GLuint, GLsizei, GLsizei*, GLchar* output) {
    if (output) std::strcpy(output, "synthetic program link failure");
}
void glDeleteProgram(GLuint program) {
    if (gTrace && program) ++gTrace->failedProgramDeletes;
}

GLuint wlc_gles_texture_create(const WlcTextureSampling&) {
    return gTrace ? gTrace->nextTexture++ : 0;
}
void wlc_gles_texture_delete(GLuint texture) {
    if (gTrace && texture) ++gTrace->textureDeletes;
}
void wlc_gles_texture_bind(GLenum, GLuint texture) {
    if (!gTrace) return;
    ++gTrace->textureBinds;
    gTrace->boundTexture = texture;
    if (gTrace->boundFramebuffer != 0 && texture != 0) gTrace->sampledTextures.push_back(texture);
}
void wlc_gles_texture_allocate(GLint, GLsizei, GLsizei, GLenum, GLenum, const void*) {
    if (gTrace) ++gTrace->scratchAllocations;
}

GLuint wlc_gles_framebuffer_create(void) {
    return gTrace ? gTrace->nextFramebuffer++ : 0;
}
void wlc_gles_framebuffer_delete(GLuint framebuffer) {
    if (gTrace && framebuffer) ++gTrace->framebufferDeletes;
}
void wlc_gles_framebuffer_bind(GLuint framebuffer) {
    if (!gTrace) return;
    ++gTrace->framebufferBinds;
    gTrace->boundFramebuffer = framebuffer;
}
void wlc_gles_framebuffer_attach_texture(GLuint texture) {
    if (!gTrace) return;
    gTrace->attachedTexture = texture;
    gTrace->attachedTextures.push_back(texture);
}
GLenum wlc_gles_framebuffer_status(void) {
    return gTrace && gTrace->framebufferComplete ? GL_FRAMEBUFFER_COMPLETE : 0;
}

void wlc_gles_buffer_bind(GLenum, GLuint) {}
void wlc_gles_buffer_allocate(GLenum, GLsizeiptr, const void*, GLenum) {
    if (gTrace) ++gTrace->bufferAllocations;
}
void wlc_gles_program_use(GLuint program) {
    if (!gTrace) return;
    ++gTrace->programUses;
    gTrace->lastProgram = program;
}
void wlc_gles_program_delete(GLuint program) {
    if (gTrace && program) ++gTrace->programDeletes;
}
GLint wlc_gles_program_attribute_location(GLuint, const char* name) {
    if (!gTrace) return -1;
    ++gTrace->attributeQueries;
    return gTrace->missingLocation == name ? -1 : (std::strcmp(name, "aPosition") == 0 ? 0 : 1);
}
GLint wlc_gles_program_uniform_location(GLuint, const char* name) {
    if (!gTrace) return -1;
    ++gTrace->uniformQueries;
    return gTrace->missingLocation == name ? -1 : 2 + gTrace->uniformQueries;
}
void wlc_gles_uniform_1i(GLint, GLint) { if (gTrace) ++gTrace->uniformCalls; }
void wlc_gles_uniform_1f(GLint, GLfloat) { if (gTrace) ++gTrace->uniformCalls; }
void wlc_gles_uniform_2f(GLint, GLfloat, GLfloat) { if (gTrace) ++gTrace->uniformCalls; }
void wlc_gles_uniform_4f(GLint, GLfloat, GLfloat, GLfloat, GLfloat) { if (gTrace) ++gTrace->uniformCalls; }
void wlc_gles_uniform_1fv(GLint, GLsizei count, const GLfloat*) {
    if (gTrace && count == 7) ++gTrace->uniformCalls;
}
void wlc_gles_disable(GLenum) {}
void wlc_gles_clear_color(GLfloat, GLfloat, GLfloat, GLfloat) {}
void wlc_gles_clear(GLbitfield) {}
void wlc_gles_viewport(GLint, GLint, GLsizei width, GLsizei height) {
    if (!gTrace) return;
    ++gTrace->viewportCalls;
    gTrace->lastViewportWidth = width;
    gTrace->lastViewportHeight = height;
}
void wlc_gles_active_texture(GLenum) {}
bool wlc_gles_draw_arrays(GLenum, GLint, GLsizei,
                          const WlcGlesVertexAttribute* attributes, size_t count) {
    if (!gTrace || !attributes || count != 2) return false;
    ++gTrace->drawCalls;
    gTrace->drawFramebuffers.push_back(gTrace->boundFramebuffer);
    return gTrace->drawFailAt != gTrace->drawCalls;
}

int main() {
    Trace trace;
    gTrace = &trace;
    WlcGlesShaderManager manager({&trace, setError, checkError, isContextLost});
    CHECK(manager.initialize(WlcGlesShaderProfile::GLES2, 1));
    const WlcGlesBlurContext context{&trace, setError, checkError, &manager, logMessage};

    // Scratch target creation validates completeness and rolls back partial resources.
    WlcGlesBlurState scratch{};
    trace.framebufferComplete = false;
    CHECK(!wlc_gles_blur_scratch_create(context, &scratch, 64, 32));
    CHECK(scratch.texture == 0 && scratch.framebuffer == 0);
    CHECK(trace.textureDeletes == 1 && trace.framebufferDeletes == 1);
    CHECK(trace.boundFramebuffer == 0);
    trace.framebufferComplete = true;
    CHECK(wlc_gles_blur_scratch_create(context, &scratch, 64, 32));
    CHECK(scratch.texture != 0 && scratch.framebuffer != 0);
    CHECK(scratch.width == 64 && scratch.height == 32);

    // Invalid adapter input must not compile shaders or issue draws.
    CHECK(!wlc_gles_blur_execute(context, &scratch, 0, 7, 64, 32, 4, 800, 600, nullptr));
    CHECK(trace.programCreateCalls == 0 && trace.drawCalls == 0);

    // Shader build failure is reported and restores the default framebuffer/viewport.
    trace.failShaderCompile = true;
    CHECK(!wlc_gles_blur_execute(context, &scratch, 41, 7, 64, 32, 4, 800, 600, nullptr));
    CHECK(trace.programCreateCalls == 0);
    CHECK(trace.lastError.find("synthetic shader compile failure") != std::string::npos);
    CHECK(trace.boundFramebuffer == 0 && trace.lastViewportWidth == 800
            && trace.lastViewportHeight == 600);
    trace.failShaderCompile = false;

    // Program link failure deletes the partially created GL program.
    trace.failProgramLink = true;
    CHECK(!wlc_gles_blur_execute(context, &scratch, 41, 7, 64, 32, 4, 800, 600, nullptr));
    CHECK(trace.failedProgramDeletes == 1);
    CHECK(trace.lastError.find("synthetic program link failure") != std::string::npos);
    trace.failProgramLink = false;

    // Missing required interface locations rejects and deletes the linked program.
    trace.missingLocation = "uDirection";
    CHECK(!wlc_gles_blur_execute(context, &scratch, 41, 7, 64, 32, 4, 800, 600, nullptr));
    CHECK(trace.programDeletes == 1);
    CHECK(scratch.shaderHandle == 0 && scratch.directionUniform == -1);
    CHECK(trace.lastError.find("Required shader uniform is unavailable after link") != std::string::npos);
    trace.missingLocation.clear();

    // A valid program is cached; radius <= 8 uses one horizontal/vertical pair.
    WlcGlesBlurTimings timings{};
    CHECK(wlc_gles_blur_execute(context, &scratch, 41, 7, 64, 32, 8, 800, 600, &timings));
    CHECK(scratch.shaderHandle != 0 && trace.programCreateCalls == 3);
    CHECK(trace.attributeQueries == 4 && trace.uniformQueries == 8);
    CHECK(trace.drawCalls == 2 && timings.iterations == 1);
    CHECK(trace.drawFramebuffers.size() == 2);
    CHECK(trace.drawFramebuffers[0] == scratch.framebuffer
            && trace.drawFramebuffers[1] == scratch.framebuffer);
    CHECK(trace.attachedTextures[trace.attachedTextures.size() - 2] == scratch.texture);
    CHECK(trace.attachedTextures.back() == 41);
    CHECK(trace.sampledTextures[trace.sampledTextures.size() - 2] == 41);
    CHECK(trace.sampledTextures.back() == scratch.texture);
    CHECK(timings.programMs >= 0.0 && timings.passesMs >= 0.0);
    CHECK(trace.boundFramebuffer == 0 && trace.lastViewportWidth == 800
            && trace.lastViewportHeight == 600);

    // The Effects pass writes horizontal output to a caller-owned auxiliary
    // target and vertical output to the caller-owned destination. The source
    // is sampled but never attached or modified.
    const size_t attachedBeforeDestinationPass = trace.attachedTextures.size();
    const int32_t drawsBeforeDestinationPass = trace.drawCalls;
    CHECK(wlc_gles_blur_execute_to_target(context, &scratch, 41, 7,
            64, 32, 6, 51, 61, 52, 62));
    CHECK(trace.drawCalls == drawsBeforeDestinationPass + 2);
    CHECK(trace.drawFramebuffers[trace.drawFramebuffers.size() - 2] == 61
            && trace.drawFramebuffers.back() == 62);
    CHECK(trace.sampledTextures[trace.sampledTextures.size() - 2] == 41
            && trace.sampledTextures.back() == 51);
    CHECK(trace.attachedTextures.size() == attachedBeforeDestinationPass);
    CHECK(trace.boundFramebuffer == 62);
    CHECK(!wlc_gles_blur_execute_to_target(context, &scratch, 41, 7,
            64, 32, 6, 41, 61, 52, 62));
    CHECK(trace.drawCalls == drawsBeforeDestinationPass + 2);

    // Cached program is reused; larger radius performs two separable iterations.
    CHECK(wlc_gles_blur_execute(context, &scratch, 41, 7, 64, 32, 9, 800, 600, &timings));
    CHECK(trace.programCreateCalls == 3 && trace.drawCalls == 8);
    CHECK(timings.iterations == 2);

    // Horizontal draw failure restores default target and reports a useful error.
    trace.drawFailAt = trace.drawCalls + 1;
    CHECK(!wlc_gles_blur_execute(context, &scratch, 41, 7, 64, 32, 4, 800, 600, nullptr));
    CHECK(trace.boundFramebuffer == 0);
    CHECK(trace.lastError.find("horizontal draw layout is invalid") != std::string::npos);
    trace.drawFailAt = -1;

    // A failed GL error check after a pass also restores state.
    trace.failCheckAt = trace.checkCalls + 1;
    CHECK(!wlc_gles_blur_execute(context, &scratch, 41, 7, 64, 32, 4, 800, 600, nullptr));
    CHECK(trace.boundFramebuffer == 0);
    trace.failCheckAt = -1;

    // Program and scratch resources are released exactly once.
    const int32_t programDeletesBeforeDestroy = trace.programDeletes;
    wlc_gles_blur_destroy(context, &scratch);
    CHECK(scratch.shaderHandle == 0 && scratch.texture == 0 && scratch.framebuffer == 0);
    CHECK(trace.programDeletes == programDeletesBeforeDestroy + 1);
    CHECK(trace.textureDeletes == 2 && trace.framebufferDeletes == 2);
    wlc_gles_blur_destroy(context, &scratch);
    CHECK(trace.programDeletes == programDeletesBeforeDestroy + 1);
    CHECK(trace.textureDeletes == 2 && trace.framebufferDeletes == 2);

    manager.shutdown(true);

    // The same built-in descriptor must select its explicit GLES 3.0 source variant.
    CHECK(manager.initialize(WlcGlesShaderProfile::GLES3, 2));
    trace.shaderSourceText.clear();
    WlcGlesBlurState es3Scratch{};
    CHECK(wlc_gles_blur_scratch_create(context, &es3Scratch, 64, 32));
    CHECK(wlc_gles_blur_execute(context, &es3Scratch, 42, 8, 64, 32, 4,
            800, 600, nullptr));
    CHECK(es3Scratch.shaderHandle != 0);
    CHECK(trace.shaderSourceText.find("#version 300 es") != std::string::npos);
    CHECK(trace.shaderSourceText.find("texture(") != std::string::npos);
    CHECK(trace.shaderSourceText.find("texture2D(") == std::string::npos);
    wlc_gles_blur_destroy(context, &es3Scratch);
    manager.shutdown(true);
    gTrace = nullptr;
    return 0;
}
