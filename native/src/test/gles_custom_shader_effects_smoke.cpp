#include "wlc_gles_effects_adapter.h"
#include "wlc_gles_program.h"
#include "wlc_gles_shader_manager.h"
#include "wlc_gles_buffer.h"
#include "wlc_gles_texture.h"
#include "wlc_gles_state.h"
#include "wlc_gles_render_target_adapter.h"

#include <cstring>
#include <string>
#include <utility>
#include <vector>

#define CHECK(condition) do { if (!(condition)) return __LINE__; } while (0)

namespace {
struct ActiveUniform {
    std::string name;
    GLenum type = 0;
};
struct Trace {
    GLuint nextShader = 1;
    GLuint nextProgram = 20;
    GLuint currentProgram = 0;
    GLuint boundTexture = 0;
    GLuint boundBuffer = 0;
    GLuint boundFramebuffer = 0;
    int32_t programCreates = 0;
    int32_t draws = 0;
    int32_t renderTargetBegins = 0;
    int32_t parentRestores = 0;
    int32_t acquired = 0;
    int32_t released = 0;
    int32_t samplerCalls = 0;
    int32_t floatCalls = 0;
    int32_t intCalls = 0;
    int32_t vec2Calls = 0;
    int32_t vec4Calls = 0;
    std::string shaderSources;
    std::string error;
    std::vector<ActiveUniform> uniforms;
} *g = nullptr;

void setError(void* data, const char* message) {
    static_cast<Trace*>(data)->error = message == nullptr ? "" : message;
}
bool checkError(void*, const char*) { return true; }
bool contextLost(void*) { return false; }
bool acquireTarget(void* data, uint32_t width, uint32_t height,
                   WlcEffectsTarget* output) {
    auto* trace = static_cast<Trace*>(data);
    ++trace->acquired;
    *output = {701, 801, width, height};
    return true;
}
void releaseTarget(void* data, const WlcEffectsTarget&) {
    ++static_cast<Trace*>(data)->released;
}
}

GLuint glCreateShader(GLenum) { return g->nextShader++; }
void glShaderSource(GLuint, GLsizei count, const GLchar* const* sources, const GLint*) {
    for (GLsizei i = 0; i < count; ++i) if (sources[i]) g->shaderSources += sources[i];
}
void glCompileShader(GLuint) {}
void glGetShaderiv(GLuint, GLenum pname, GLint* value) {
    if (value) *value = pname == GL_COMPILE_STATUS ? GL_TRUE : GL_FALSE;
}
void glGetShaderInfoLog(GLuint, GLsizei, GLsizei* length, GLchar* output) {
    if (length) *length = 0;
    if (output) output[0] = '\0';
}
void glDeleteShader(GLuint) {}
GLuint glCreateProgram() { ++g->programCreates; return g->nextProgram++; }
void glAttachShader(GLuint, GLuint) {}
void glBindAttribLocation(GLuint, GLuint, const GLchar*) {}
void glLinkProgram(GLuint) {}
void glGetProgramiv(GLuint, GLenum pname, GLint* value) {
    if (!value) return;
    if (pname == GL_LINK_STATUS) *value = GL_TRUE;
    else if (pname == GL_ACTIVE_UNIFORMS) *value = static_cast<GLint>(g->uniforms.size());
    else if (pname == GL_ACTIVE_UNIFORM_MAX_LENGTH) *value = 64;
    else *value = 0;
}
void glGetActiveUniform(GLuint, GLuint index, GLsizei capacity, GLsizei* length,
                        GLint* size, GLenum* type, GLchar* name) {
    if (index >= g->uniforms.size() || capacity <= 0 || !name) return;
    const ActiveUniform& uniform = g->uniforms[index];
    const GLsizei count = static_cast<GLsizei>(uniform.name.size());
    const GLsizei copied = count < capacity - 1 ? count : capacity - 1;
    std::memcpy(name, uniform.name.data(), static_cast<size_t>(copied));
    name[copied] = '\0';
    if (length) *length = copied;
    if (size) *size = 1;
    if (type) *type = uniform.type;
}
void glGetProgramInfoLog(GLuint, GLsizei, GLsizei* length, GLchar* output) {
    if (length) *length = 0;
    if (output) output[0] = '\0';
}
void glDeleteProgram(GLuint) {}
GLint glGetAttribLocation(GLuint, const GLchar* name) {
    return std::strcmp(name, "aPosition") == 0 ? 0 : 1;
}
GLint glGetUniformLocation(GLuint, const GLchar* name) {
    for (size_t i = 0; i < g->uniforms.size(); ++i) {
        if (g->uniforms[i].name == name) return static_cast<GLint>(i + 1);
    }
    return -1;
}
void glUseProgram(GLuint program) { g->currentProgram = program; }
void glUniform1i(GLint location, GLint) {
    if (location == 1) ++g->samplerCalls;
    else ++g->intCalls;
}
void glUniform1f(GLint, GLfloat) { ++g->floatCalls; }
void glUniform2f(GLint, GLfloat, GLfloat) { ++g->vec2Calls; }
void glUniform4f(GLint, GLfloat, GLfloat, GLfloat, GLfloat) { ++g->vec4Calls; }
void glUniform1fv(GLint, GLsizei, const GLfloat*) {}
void glEnableVertexAttribArray(GLuint) {}
void glDisableVertexAttribArray(GLuint) {}
void glVertexAttribPointer(GLuint, GLint, GLenum, GLboolean, GLsizei, const void*) {}
void glDrawArrays(GLenum, GLint, GLsizei) { ++g->draws; }

extern "C" void wlc_gles_buffer_bind(GLenum, GLuint buffer) { g->boundBuffer = buffer; }
extern "C" void wlc_gles_texture_bind(GLenum, GLuint texture) { g->boundTexture = texture; }
void wlc_gles_viewport(GLint, GLint, GLsizei, GLsizei) {}
void wlc_gles_active_texture(GLenum) {}
void wlc_gles_disable(GLenum) {}
bool wlc_gles_render_target_begin(const WlcGlesRenderTargetContext&,
        GLuint framebuffer, uint32_t, uint32_t, float, float, float, float) {
    ++g->renderTargetBegins;
    g->boundFramebuffer = framebuffer;
    return true;
}
bool wlc_gles_render_target_restore(const WlcGlesRenderTargetContext&,
        GLuint framebuffer, int32_t, int32_t) {
    ++g->parentRestores;
    g->boundFramebuffer = framebuffer;
    return true;
}
bool wlc_gles_blur_execute_to_target(const WlcGlesBlurContext&,
        WlcGlesBlurState*, GLuint, GLuint, uint32_t, uint32_t, int32_t,
        GLuint, GLuint, GLuint, GLuint) { return false; }

int main() {
    Trace trace;
    g = &trace;
    trace.uniforms = {
        {"uTexture", GL_SAMPLER_2D},
        {"uParam_brightness", GL_FLOAT},
        {"uParam_mode", GL_INT},
        {"uParam_offset", GL_FLOAT_VEC2},
        {"uParam_tint", GL_FLOAT_VEC4}
    };

    WlcCustomShaderDescriptor descriptor;
    descriptor.id = "custom.smoke.typed";
    descriptor.revision = 3;
    descriptor.gles2FragmentSource =
        "precision mediump float; varying vec2 vTexCoord; uniform sampler2D uTexture;"
        "uniform float uParam_brightness; uniform int uParam_mode;"
        "uniform vec2 uParam_offset; uniform vec4 uParam_tint;"
        "void main(){vec4 c=texture2D(uTexture,vTexCoord);"
        "if(uParam_mode==1)c.rgb=c.bgr;"
        "gl_FragColor=vec4(c.rgb*uParam_tint.rgb+vec3(uParam_brightness+"
        "uParam_offset.x),c.a);}";
    descriptor.gles3FragmentSource =
        "#version 300 es\nprecision mediump float; in vec2 vTexCoord;"
        "uniform sampler2D uTexture; uniform float uParam_brightness;"
        "uniform int uParam_mode; uniform vec2 uParam_offset; uniform vec4 uParam_tint;"
        "out vec4 color; void main(){vec4 c=texture(uTexture,vTexCoord);"
        "if(uParam_mode==1)c.rgb=c.bgr;"
        "color=vec4(c.rgb*uParam_tint.rgb+vec3(uParam_brightness+"
        "uParam_offset.x),c.a);}";
    WlcCustomShaderParameter brightness;
    brightness.name = "brightness";
    brightness.type = WlcCustomShaderParameterType::Float;
    brightness.defaultValues[0] = 0.0f;
    brightness.hasMinimum = true;
    brightness.hasMaximum = true;
    brightness.minimumValues[0] = -1.0f;
    brightness.maximumValues[0] = 1.0f;
    WlcCustomShaderParameter mode;
    mode.name = "mode";
    mode.type = WlcCustomShaderParameterType::Int;
    mode.intDefault = 0;
    mode.hasIntMinimum = true;
    mode.hasIntMaximum = true;
    mode.intMinimum = 0;
    mode.intMaximum = 3;
    WlcCustomShaderParameter offset;
    offset.name = "offset";
    offset.type = WlcCustomShaderParameterType::Vec2;
    WlcCustomShaderParameter tint;
    tint.name = "tint";
    tint.type = WlcCustomShaderParameterType::Vec4;
    tint.defaultValues[0] = tint.defaultValues[1] =
            tint.defaultValues[2] = tint.defaultValues[3] = 1.0f;
    descriptor.parameters = {brightness, mode, offset, tint};

    WlcCustomShaderRegistry registry;
    WlcCustomShaderId shaderId = 0;
    CHECK(registry.registerDescriptor(descriptor, &shaderId) && shaderId != 0);

    WlcCustomShaderParameterValue firstValues[4]{};
    firstValues[0].type = WlcCustomShaderParameterType::Float;
    firstValues[0].values[0] = 0.25f;
    firstValues[1].type = WlcCustomShaderParameterType::Int;
    firstValues[1].intValue = 2;
    firstValues[2].type = WlcCustomShaderParameterType::Vec2;
    firstValues[2].values[0] = 0.1f;
    firstValues[2].values[1] = 0.2f;
    firstValues[3].type = WlcCustomShaderParameterType::Vec4;
    firstValues[3].values[0] = firstValues[3].values[1] =
            firstValues[3].values[2] = firstValues[3].values[3] = 1.0f;
    WlcCustomShaderParameterValue secondValues[4];
    std::memcpy(secondValues, firstValues, sizeof(firstValues));
    secondValues[0].values[0] = -0.5f;
    secondValues[1].intValue = 1;

    WlcGlesShaderManager manager({&trace, setError, checkError, contextLost});
    CHECK(manager.initialize(WlcGlesShaderProfile::GLES3, 1));
    WlcGlesTexturePipeline pipeline{};
    pipeline.shaderManager = &manager;
    pipeline.shaderHandle = 99;
    pipeline.vertexBuffer = 201;
    pipeline.renderTargetVertexBuffer = 202;
    pipeline.positionAttribute = 0;
    pipeline.texCoordAttribute = 1;
    WlcGlesBlurState blur{};

    WlcGlesEffectsContext context{};
    context.userData = &trace;
    context.setError = setError;
    context.checkError = checkError;
    context.shaderManager = &manager;
    context.texturePipeline = &pipeline;
    context.blurState = &blur;
    context.targetUserData = &trace;
    context.acquireTarget = acquireTarget;
    context.releaseTarget = releaseTarget;
    context.customShaderRegistry = &registry;

    WlcEffectsPass passes[2]{};
    for (int i = 0; i < 2; ++i) {
        passes[i].id = descriptor.id.c_str();
        passes[i].revision = descriptor.revision;
        passes[i].customShaderId = shaderId;
        passes[i].customParameterValues = i == 0 ? firstValues : secondValues;
        passes[i].customParameterCount = 4;
    }
    WlcEffectsExecution execution{};
    execution.sourceTexture = 700;
    execution.width = 64;
    execution.height = 32;
    execution.passes = passes;
    execution.passCount = 2;
    execution.output = {702, 802, 64, 32};
    execution.parentViewportWidth = 800;
    execution.parentViewportHeight = 600;

    const WlcEffectsExecutionResult result = wlc_gles_effects_execute(context, execution);
    CHECK(result.status == WlcEffectsResult::Success);
    CHECK(result.outputTexture == 702 && result.completedPasses == 2);
    CHECK(trace.programCreates == 1 && manager.size() == 1);
    CHECK(trace.draws == 2 && trace.renderTargetBegins == 2);
    CHECK(trace.acquired == 1 && trace.released == 1 && trace.parentRestores == 1);
    CHECK(trace.samplerCalls == 2 && trace.floatCalls == 2 && trace.intCalls == 2);
    CHECK(trace.vec2Calls == 2 && trace.vec4Calls == 2);
    CHECK(trace.currentProgram == 0 && trace.boundBuffer == 0 && trace.boundTexture == 0);
    CHECK(trace.shaderSources.find("#version 300 es") != std::string::npos);
    CHECK(trace.shaderSources.find("#version 300 es\nin vec2 aPosition") != std::string::npos);
    CHECK(trace.shaderSources.find("#version 300 es\\nin vec2 aPosition") == std::string::npos);

    // An omitted snapshot resolves to the descriptor's immutable defaults.
    WlcEffectsPass defaultsPass = passes[0];
    defaultsPass.customParameterValues = nullptr;
    defaultsPass.customParameterCount = 0;
    WlcEffectsExecution defaultsExecution = execution;
    defaultsExecution.passes = &defaultsPass;
    defaultsExecution.passCount = 1;
    const WlcEffectsExecutionResult defaultsResult =
            wlc_gles_effects_execute(context, defaultsExecution);
    CHECK(defaultsResult.status == WlcEffectsResult::Success);
    CHECK(trace.draws == 3 && trace.floatCalls == 3 && trace.intCalls == 3
            && trace.vec2Calls == 3 && trace.vec4Calls == 3);

    // Typed range validation happens before target acquisition, compilation or drawing.
    WlcCustomShaderParameterValue invalidValues[4];
    std::memcpy(invalidValues, firstValues, sizeof(firstValues));
    invalidValues[0].values[0] = 2.0f;
    WlcEffectsPass invalidPass = passes[0];
    invalidPass.customParameterValues = invalidValues;
    WlcEffectsExecution invalidExecution = execution;
    invalidExecution.passes = &invalidPass;
    invalidExecution.passCount = 1;
    const int32_t createsBeforeInvalid = trace.programCreates;
    const int32_t drawsBeforeInvalid = trace.draws;
    const int32_t acquisitionsBeforeInvalid = trace.acquired;
    const WlcEffectsExecutionResult rejected =
            wlc_gles_effects_execute(context, invalidExecution);
    CHECK(rejected.status == WlcEffectsResult::InvalidPass);
    CHECK(trace.programCreates == createsBeforeInvalid
            && trace.draws == drawsBeforeInvalid
            && trace.acquired == acquisitionsBeforeInvalid);

    // The same descriptor selects the explicit GLES2/GLSL ES 1.00 variant.
    manager.shutdown(true);
    CHECK(manager.initialize(WlcGlesShaderProfile::GLES2, 2));
    trace.shaderSources.clear();
    WlcEffectsExecution es2Execution = defaultsExecution;
    const WlcEffectsExecutionResult es2Result =
            wlc_gles_effects_execute(context, es2Execution);
    CHECK(es2Result.status == WlcEffectsResult::Success);
    CHECK(trace.shaderSources.find("texture2D(") != std::string::npos);
    CHECK(trace.shaderSources.find("#version 300 es") == std::string::npos);

    // Unregistering a descriptor releases all cached programs for its revision.
    CHECK(manager.releaseDescriptor("custom.smoke.typed", 3));
    CHECK(manager.size() == 0);

    manager.shutdown(true);
    g = nullptr;
    return 0;
}
