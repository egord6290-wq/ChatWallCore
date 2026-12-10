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
#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <string>
#include <unordered_map>
#include <vector>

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
std::string mismatchedUniform;
GLenum mismatchedType = 0;
GLint mismatchedArraySize = 0;
struct FakeUniform { std::string name; GLint size = 1; GLenum type = 0; };
std::unordered_map<GLuint, std::string> shaderSources;
std::unordered_map<GLuint, std::vector<GLuint>> attachedShaders;
std::unordered_map<GLuint, std::vector<FakeUniform>> programUniforms;
char lastError[256] = {};

void setError(void*, const char* message) {
    std::strncpy(lastError, message == nullptr ? "" : message, sizeof(lastError) - 1);
}
bool checkError(void*, const char*) { return !contextLost; }
bool isContextLost(void*) { return contextLost; }
void logMessage(void*, const char*) {}
}

extern "C" {
GLuint glCreateShader(GLenum) {
    ++createCalls;
    const GLuint shader = nextObject++;
    shaderSources[shader] = {};
    return shader;
}
void glShaderSource(GLuint shader, GLsizei count, const GLchar* const* sources,
                    const GLint* lengths) {
    if (sources == nullptr) return;
    for (GLsizei i = 0; i < count; ++i) {
        if (sources[i] == nullptr) continue;
        shaderSources[shader] += lengths != nullptr && lengths[i] >= 0
                ? std::string(sources[i], static_cast<size_t>(lengths[i]))
                : std::string(sources[i]);
    }
}
void glCompileShader(GLuint) {}
void glGetShaderiv(GLuint, GLenum pname, GLint* value) {
    *value = pname == GL_COMPILE_STATUS && !compileFails ? GL_TRUE : GL_FALSE;
}
void glGetShaderInfoLog(GLuint, GLsizei, GLsizei*, GLchar* log) {
    std::strcpy(log, "compile failed");
}
void glDeleteShader(GLuint) {}
GLuint glCreateProgram(void) {
    ++createCalls;
    const GLuint program = nextObject++;
    attachedShaders[program] = {};
    programUniforms[program] = {};
    return program;
}
void glAttachShader(GLuint program, GLuint shader) {
    attachedShaders[program].push_back(shader);
}
void glBindAttribLocation(GLuint, GLuint, const GLchar*) { ++bindAttributeCalls; }
void glLinkProgram(GLuint program) {
    std::vector<FakeUniform>& uniforms = programUniforms[program];
    uniforms.clear();
    for (GLuint shader : attachedShaders[program]) {
        const std::string& source = shaderSources[shader];
        size_t position = 0;
        while ((position = source.find("uniform", position)) != std::string::npos) {
            const size_t endWord = position + 7;
            if (endWord < source.size()
                    && (std::isalnum(static_cast<unsigned char>(source[endWord]))
                        || source[endWord] == '_')) {
                position = endWord;
                continue;
            }
            size_t typeStart = source.find_first_not_of(" \t\r\n", endWord);
            if (typeStart == std::string::npos) break;
            size_t typeEnd = source.find_first_of(" \t\r\n", typeStart);
            if (typeEnd == std::string::npos) break;
            const std::string typeName = source.substr(typeStart, typeEnd - typeStart);
            size_t nameStart = source.find_first_not_of(" \t\r\n", typeEnd);
            if (nameStart == std::string::npos) break;
            size_t nameEnd = source.find_first_of(";[ \t\r\n", nameStart);
            if (nameEnd == std::string::npos) break;
            FakeUniform uniform;
            uniform.name = source.substr(nameStart, nameEnd - nameStart);
            if (typeName == "float") uniform.type = GL_FLOAT;
            else if (typeName == "int") uniform.type = GL_INT;
            else if (typeName == "vec2") uniform.type = GL_FLOAT_VEC2;
            else if (typeName == "vec4") uniform.type = GL_FLOAT_VEC4;
            else if (typeName == "sampler2D") uniform.type = GL_SAMPLER_2D;
            else { position = nameEnd + 1; continue; }
            if (nameEnd < source.size() && source[nameEnd] == '[') {
                const size_t close = source.find(']', nameEnd + 1);
                if (close != std::string::npos) {
                    uniform.size = std::atoi(source.substr(nameEnd + 1,
                            close - nameEnd - 1).c_str());
                    uniform.name += "[0]";
                }
            }
            uniforms.push_back(uniform);
            position = nameEnd + 1;
        }
    }
}
void glGetProgramiv(GLuint program, GLenum pname, GLint* value) {
    if (pname == GL_LINK_STATUS) {
        *value = linkFails ? GL_FALSE : GL_TRUE;
    } else if (pname == GL_ACTIVE_UNIFORMS) {
        *value = static_cast<GLint>(programUniforms[program].size());
    } else if (pname == GL_ACTIVE_UNIFORM_MAX_LENGTH) {
        GLint maximum = 0;
        for (const FakeUniform& uniform : programUniforms[program]) {
            maximum = std::max(maximum, static_cast<GLint>(uniform.name.size() + 1));
        }
        *value = maximum;
    } else {
        *value = 0;
    }
}
void glGetActiveUniform(GLuint program, GLuint index, GLsizei bufferSize,
                        GLsizei* length, GLint* size, GLenum* type, GLchar* name) {
    const auto& uniforms = programUniforms[program];
    if (index >= uniforms.size() || bufferSize <= 0 || name == nullptr) return;
    const FakeUniform& uniform = uniforms[index];
    const size_t copied = std::min(static_cast<size_t>(bufferSize - 1), uniform.name.size());
    std::memcpy(name, uniform.name.data(), copied);
    name[copied] = '\0';
    if (length) *length = static_cast<GLsizei>(copied);
    if (size) *size = uniform.size;
    if (type) *type = uniform.type;
    if (uniform.name.compare(0, mismatchedUniform.size(), mismatchedUniform) == 0
            && !mismatchedUniform.empty()) {
        if (mismatchedType != 0 && type) *type = mismatchedType;
        if (mismatchedArraySize != 0 && size) *size = mismatchedArraySize;
    }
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

    // Linked reflection rejects a descriptor whose declared type is wrong.
    WlcGlesShaderDesc wrongTypeDesc = desc;
    wrongTypeDesc.id = "wrong-type";
    mismatchedUniform = "uAmount";
    mismatchedType = GL_FLOAT_VEC4;
    WlcGlesShaderHandle wrongType = 55;
    const unsigned int deletesBeforeTypeMismatch = deleteProgramCalls;
    const size_t cachedBeforeTypeMismatch = manager.size();
    assert(!manager.resolve(wrongTypeDesc, &wrongType));
    assert(wrongType == 0 && deleteProgramCalls == deletesBeforeTypeMismatch + 1);
    assert(manager.size() == cachedBeforeTypeMismatch);
    assert(std::strstr(lastError, "type or array size") != nullptr);
    mismatchedUniform.clear();
    mismatchedType = 0;

    // Strict custom interfaces reject any linked active uniform not declared by the descriptor.
    static const char* extraUniformFragment =
            "precision mediump float; uniform float uAmount; uniform sampler2D uExtra;"
            "void main(){gl_FragColor=vec4(uAmount)+texture2D(uExtra,vec2(0.0));}";
    const WlcGlesShaderUniformDesc strictDeclared[] = {
        {"uAmount", WlcGlesUniformType::Float, true}
    };
    const WlcGlesShaderDesc strictExtraDesc{
        "strict-extra-uniform", 1, vertex, extraUniformFragment, nullptr, nullptr,
        attributes, 1, strictDeclared, 1, true
    };
    WlcGlesShaderHandle strictExtra = 99;
    const size_t beforeStrictExtra = manager.size();
    const unsigned int deletesBeforeStrictExtra = deleteProgramCalls;
    assert(!manager.resolve(strictExtraDesc, &strictExtra));
    assert(strictExtra == 0 && manager.size() == beforeStrictExtra);
    assert(deleteProgramCalls == deletesBeforeStrictExtra + 1);
    assert(std::strstr(lastError, "undeclared active uniform") != nullptr);

    // Custom Engine texture binding is reflected as sampler2D, not generic int.
    static const char* customFragment =
            "precision mediump float; uniform sampler2D uTexture;"
            "uniform float uParam_brightness;"
            "void main(){gl_FragColor=texture2D(uTexture,vec2(uParam_brightness));}";
    const WlcGlesShaderUniformDesc customUniforms[] = {
        {"uTexture", WlcGlesUniformType::Sampler2D, true},
        {"uParam_brightness", WlcGlesUniformType::Float, true}
    };
    const WlcGlesShaderDesc customDesc{
        "strict-custom-valid", 1, vertex, customFragment, nullptr, nullptr,
        attributes, 1, customUniforms, 2, true
    };
    WlcGlesShaderHandle customHandle = 0;
    assert(manager.resolve(customDesc, &customHandle) && customHandle != 0);
    assert(manager.bind(customHandle));
    assert(manager.setInt(customHandle, "uTexture", 0));
    assert(manager.setFloat(customHandle, "uParam_brightness", 0.25f));
    manager.unbind();
    assert(manager.release(customHandle));
    uniformCalls = 0;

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
    const unsigned int createsBeforeDetectedLoss = createCalls;
    assert(!manager.resolve(lostDesc, &lostHandle));
    assert(lostHandle == 0 && deleteProgramCalls == deletesBeforeDetectedLoss);
    assert(createCalls == createsBeforeDetectedLoss);
    contextLost = false;

    WlcGlesShaderHandle rebuilt = 0;
    assert(manager.resolve(desc, &rebuilt));
    assert(rebuilt != first);

    manager.shutdown(false);
    assert(manager.size() == 0);

    // Float-array reflection validates the linked array length and bounds updates.
    WlcGlesShaderManager arrayManager(context, 1);
    assert(arrayManager.initialize(WlcGlesShaderProfile::GLES2, 22));
    static const char* arrayFragment =
            "precision mediump float; uniform float uWeights[7];"
            "void main(){ gl_FragColor=vec4(uWeights[0]); }";
    const WlcGlesShaderUniformDesc wrongArrayUniform[] = {
        {"uWeights", WlcGlesUniformType::FloatArray, true, 6}
    };
    const WlcGlesShaderDesc wrongArrayDesc{
        "array-wrong-size", 1, vertex, arrayFragment, nullptr, nullptr,
        attributes, 1, wrongArrayUniform, 1
    };
    WlcGlesShaderHandle wrongArray = 0;
    assert(!arrayManager.resolve(wrongArrayDesc, &wrongArray));
    assert(wrongArray == 0 && arrayManager.size() == 0);
    const WlcGlesShaderUniformDesc arrayUniform[] = {
        {"uWeights", WlcGlesUniformType::FloatArray, true, 7}
    };
    const WlcGlesShaderDesc arrayDesc{
        "array-valid", 1, vertex, arrayFragment, nullptr, nullptr,
        attributes, 1, arrayUniform, 1
    };
    WlcGlesShaderHandle arrayHandle = 0;
    assert(arrayManager.resolve(arrayDesc, &arrayHandle));
    assert(arrayManager.bind(arrayHandle));
    const GLfloat weights[7] = {0.1f, 0.1f, 0.1f, 0.1f, 0.1f, 0.1f, 0.4f};
    assert(arrayManager.setFloatArray(arrayHandle, "uWeights", 7, weights));
    assert(!arrayManager.setFloatArray(arrayHandle, "uWeights", 8, weights));
    arrayManager.unbind();
    arrayManager.shutdown(true);

    assert(manager.initialize(WlcGlesShaderProfile::GLES3, 3));
    WlcGlesShaderDesc es3Desc = desc;
    es3Desc.id = "es3-only";
    es3Desc.gles2VertexSource = nullptr;
    es3Desc.gles2FragmentSource = nullptr;
    es3Desc.gles3VertexSource = "in vec2 aPosition; void main(){gl_Position=vec4(aPosition,0.0,1.0);}";
    es3Desc.gles3FragmentSource = "precision mediump float; uniform float uAmount; out vec4 color; void main(){color=vec4(uAmount);}";
    mismatchedUniform = "uAmount";
    mismatchedType = GL_FLOAT_VEC2;
    WlcGlesShaderHandle es3Mismatch = 0;
    assert(!manager.resolve(es3Desc, &es3Mismatch));
    assert(es3Mismatch == 0);
    mismatchedUniform.clear();
    mismatchedType = 0;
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
    assert(bufferCreateCalls == 2 && textureCreateCalls == 1);
    const unsigned int programsDeletedBeforePipeline = deleteProgramCalls;
    wlc_gles_texture_pipeline_destroy(&pipeline);
    assert(pipeline.shaderHandle == 0 && pipeline.shaderManager == nullptr);
    assert(pipelineManager.size() == 0);
    assert(deleteProgramCalls == programsDeletedBeforePipeline + 1);
    assert(bufferDeleteCalls == 2 && textureDeleteCalls == 1);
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
