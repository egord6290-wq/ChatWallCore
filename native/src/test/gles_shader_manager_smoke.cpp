#include "wlc_gles_shader_manager.h"
#include "wlc_gles_texture_pipeline_adapter.h"
#include "wlc_gles_buffer.h"
#include "wlc_gles_texture.h"

#include <GLES2/gl2.h>

#ifdef NDEBUG
#undef NDEBUG
#endif
#include <cassert>
#include <cstring>

namespace {
GLuint nextObject = 1;
GLuint currentProgram = 0;
unsigned int createCalls = 0;
unsigned int deleteProgramCalls = 0;
unsigned int bindAttributeCalls = 0;
unsigned int uniformCalls = 0;
unsigned int bufferCreateCalls = 0;
unsigned int bufferDeleteCalls = 0;
unsigned int textureCreateCalls = 0;
unsigned int textureDeleteCalls = 0;
bool compileFails = false;
bool linkFails = false;
bool missingUniform = false;
bool contextLost = false;
char lastError[256] = {};

void setError(void*, const char* message) {
    std::strncpy(lastError, message == nullptr ? "" : message, sizeof(lastError) - 1);
}
bool checkError(void*, const char*) { return !contextLost; }
bool isContextLost(void*) { return contextLost; }
void logMessage(void*, const char*) {}
}

extern "C" {
GLuint glCreateShader(GLenum) { ++createCalls; return nextObject++; }
void glShaderSource(GLuint, GLsizei, const GLchar* const*, const GLint*) {}
void glCompileShader(GLuint) {}
void glGetShaderiv(GLuint, GLenum pname, GLint* value) {
    *value = pname == GL_COMPILE_STATUS && !compileFails ? GL_TRUE : GL_FALSE;
}
void glGetShaderInfoLog(GLuint, GLsizei, GLsizei*, GLchar* log) {
    std::strcpy(log, "compile failed");
}
void glDeleteShader(GLuint) {}
GLuint glCreateProgram(void) { ++createCalls; return nextObject++; }
void glAttachShader(GLuint, GLuint) {}
void glBindAttribLocation(GLuint, GLuint, const GLchar*) { ++bindAttributeCalls; }
void glLinkProgram(GLuint) {}
void glGetProgramiv(GLuint, GLenum pname, GLint* value) {
    *value = pname == GL_LINK_STATUS && !linkFails ? GL_TRUE : GL_FALSE;
}
void glGetProgramInfoLog(GLuint, GLsizei, GLsizei*, GLchar* log) {
    std::strcpy(log, "link failed");
}
void glDeleteProgram(GLuint) { ++deleteProgramCalls; }
GLint glGetAttribLocation(GLuint, const GLchar* name) {
    return std::strcmp(name, "aPosition") == 0 ? 0 : 1;
}
GLint glGetUniformLocation(GLuint, const GLchar* name) {
    if (missingUniform && std::strcmp(name, "uAmount") == 0) return -1;
    return 7;
}
void glUseProgram(GLuint program) { currentProgram = program; }
void glUniform1i(GLint, GLint) { ++uniformCalls; }
void glUniform1f(GLint, GLfloat) { ++uniformCalls; }
void glUniform2f(GLint, GLfloat, GLfloat) { ++uniformCalls; }
void glUniform4f(GLint, GLfloat, GLfloat, GLfloat, GLfloat) { ++uniformCalls; }
void glUniform1fv(GLint, GLsizei, const GLfloat*) { ++uniformCalls; }
GLuint wlc_gles_buffer_create(GLenum, GLsizeiptr, const void*, GLenum) {
    ++bufferCreateCalls;
    return nextObject++;
}
void wlc_gles_buffer_delete(GLuint) { ++bufferDeleteCalls; }
GLuint wlc_gles_texture_create(const WlcTextureSampling&) {
    ++textureCreateCalls;
    return nextObject++;
}
void wlc_gles_texture_delete(GLuint) { ++textureDeleteCalls; }
}

int main() {
    const WlcGlesShaderManagerContext context{nullptr, setError, checkError, isContextLost};
    WlcGlesShaderManager manager(context, 2);
    assert(manager.initialize(WlcGlesShaderProfile::GLES2, 1));

    compileFails = true;
    WlcGlesShaderHandle compileFailure = 99;
    assert(!manager.resolve(WlcGlesShaderDesc{"compile-fail", 1, "v", "f"}, &compileFailure));
    assert(compileFailure == 0);
    compileFails = false;

    linkFails = true;
    WlcGlesShaderHandle linkFailure = 99;
    const unsigned int linkDeletes = deleteProgramCalls;
    assert(!manager.resolve(WlcGlesShaderDesc{"link-fail", 1, "v", "f"}, &linkFailure));
    assert(linkFailure == 0 && deleteProgramCalls == linkDeletes + 1);
    linkFails = false;

    static const char* vertex = "attribute vec2 aPosition; void main(){gl_Position=vec4(aPosition,0.0,1.0);}";
    static const char* fragment = "precision mediump float; uniform float uAmount; void main(){gl_FragColor=vec4(uAmount);}";
    const WlcGlesShaderAttributeDesc attributes[] = {{"aPosition", 0, true}};
    const WlcGlesShaderUniformDesc uniforms[] = {{"uAmount", WlcGlesUniformType::Float, true}};
    const WlcGlesShaderDesc desc{"solid", 1, vertex, fragment, nullptr, nullptr,
                                  attributes, 1, uniforms, 1};

    WlcGlesShaderHandle first = 0;
    assert(manager.resolve(desc, &first));
    assert(first != 0 && manager.size() == 1);
    const unsigned int built = createCalls;
    WlcGlesShaderHandle cached = 0;
    assert(manager.resolve(desc, &cached));
    assert(cached == first && createCalls == built);
    assert(manager.bind(first));
    GLuint resolvedProgram = 0;
    GLint resolvedAttribute = -1;
    GLint resolvedUniform = -1;
    assert(manager.getProgramObject(first, &resolvedProgram) && resolvedProgram != 0);
    assert(manager.getAttributeLocation(first, "aPosition", &resolvedAttribute));
    assert(resolvedAttribute == 0);
    assert(manager.getUniformLocation(first, "uAmount", &resolvedUniform));
    assert(resolvedUniform == 7);
    assert(manager.setFloat(first, "uAmount", 0.5f));
    assert(uniformCalls == 1);
    assert(!manager.setInt(first, "uAmount", 1));
    manager.unbind();
    assert(currentProgram == 0);
    assert(!manager.setFloat(first, "uAmount", 0.25f));
    assert(manager.bind(first));

    WlcGlesShaderDesc secondDesc = desc;
    secondDesc.id = "second";
    WlcGlesShaderHandle second = 0;
    assert(manager.resolve(secondDesc, &second));
    assert(manager.size() == 2);
    WlcGlesShaderDesc thirdDesc = desc;
    thirdDesc.id = "third";
    WlcGlesShaderHandle third = 0;
    assert(manager.resolve(thirdDesc, &third));
    assert(manager.size() == 2);
    assert(!manager.bind(first)); // The least-recently-used entry was evicted.

    assert(manager.release(third));
    assert(manager.size() == 1);

    missingUniform = true;
    WlcGlesShaderDesc badDesc = desc;
    badDesc.id = "missing";
    WlcGlesShaderHandle bad = 0;
    const unsigned int deletedBefore = deleteProgramCalls;
    assert(!manager.resolve(badDesc, &bad));
    assert(bad == 0 && deleteProgramCalls == deletedBefore + 1);
    missingUniform = false;

    const unsigned int deletesBeforeLoss = deleteProgramCalls;
    manager.invalidateContext(2);
    assert(manager.size() == 0);
    assert(deleteProgramCalls == deletesBeforeLoss);
    assert(!manager.bind(second));
    assert(manager.initialize(WlcGlesShaderProfile::GLES2, 2));
    contextLost = true;
    assert(manager.contextIsLost());
    WlcGlesShaderDesc lostDesc = desc;
    lostDesc.id = "loss-during-resolution";
    WlcGlesShaderHandle lostHandle = 0;
    const unsigned int deletesBeforeDetectedLoss = deleteProgramCalls;
    assert(!manager.resolve(lostDesc, &lostHandle));
    assert(lostHandle == 0 && deleteProgramCalls == deletesBeforeDetectedLoss);
    contextLost = false;

    WlcGlesShaderHandle rebuilt = 0;
    assert(manager.resolve(desc, &rebuilt));
    assert(rebuilt != first);

    manager.shutdown(false);
    assert(manager.size() == 0);

    assert(manager.initialize(WlcGlesShaderProfile::GLES3, 3));
    WlcGlesShaderDesc es3Desc = desc;
    es3Desc.id = "es3-only";
    es3Desc.gles2VertexSource = nullptr;
    es3Desc.gles2FragmentSource = nullptr;
    es3Desc.gles3VertexSource = "in vec2 aPosition; void main(){gl_Position=vec4(aPosition,0.0,1.0);}";
    es3Desc.gles3FragmentSource = "precision mediump float; uniform float uAmount; out vec4 color; void main(){color=vec4(uAmount);}";
    WlcGlesShaderHandle es3Handle = 0;
    assert(manager.resolve(es3Desc, &es3Handle));
    assert(es3Handle != 0);
    manager.shutdown(true);

    // The production texture pipeline resolves and releases its program through
    // the same per-session Shader Manager used by the renderer.
    WlcGlesShaderManager pipelineManager(context, 4);
    assert(pipelineManager.initialize(WlcGlesShaderProfile::GLES2, 4));
    const WlcGlesTexturePipelineContext pipelineContext{
        nullptr, setError, logMessage, checkError, &pipelineManager
    };
    WlcGlesTexturePipeline pipeline{};
    const unsigned int programsBeforePipeline = createCalls;
    assert(wlc_gles_texture_pipeline_ensure(pipelineContext, &pipeline));
    assert(pipeline.shaderManager == &pipelineManager && pipeline.shaderHandle != 0);
    assert(pipeline.shaderProgram != 0 && pipelineManager.size() == 1);
    assert(pipeline.positionAttribute == 0 && pipeline.texCoordAttribute == 1);
    assert(pipeline.samplerUniform >= 0 && pipeline.blendModeUniform >= 0);
    assert(createCalls > programsBeforePipeline);
    const unsigned int programsAfterResolve = createCalls;
    assert(wlc_gles_texture_pipeline_ensure(pipelineContext, &pipeline));
    assert(createCalls == programsAfterResolve);
    assert(bufferCreateCalls == 1 && textureCreateCalls == 1);
    const unsigned int programsDeletedBeforePipeline = deleteProgramCalls;
    wlc_gles_texture_pipeline_destroy(&pipeline);
    assert(pipeline.shaderHandle == 0 && pipeline.shaderManager == nullptr);
    assert(pipelineManager.size() == 0);
    assert(deleteProgramCalls == programsDeletedBeforePipeline + 1);
    assert(bufferDeleteCalls == 1 && textureDeleteCalls == 1);
    pipelineManager.shutdown(true);

    // The same descriptor must select its explicit GLES 3.0 source profile.
    assert(pipelineManager.initialize(WlcGlesShaderProfile::GLES3, 5));
    WlcGlesTexturePipeline es3Pipeline{};
    assert(wlc_gles_texture_pipeline_ensure(pipelineContext, &es3Pipeline));
    assert(es3Pipeline.shaderHandle != 0 && pipelineManager.size() == 1);
    assert(pipelineManager.bind(es3Pipeline.shaderHandle));
    assert(currentProgram == es3Pipeline.shaderProgram);
    pipelineManager.unbind();
    assert(currentProgram == 0);
    wlc_gles_texture_pipeline_destroy(&es3Pipeline);
    assert(pipelineManager.size() == 0);
    pipelineManager.shutdown(true);
    return 0;
}
