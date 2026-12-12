#include "wlc_gles_renderer_session.h"
#include "wlc_gles_external_texture_adapter.h"

#include "wlc_gles_buffer.h"
#include "wlc_gles_draw.h"
#include "wlc_gles_error_adapter.h"
#include "wlc_gles_texture_format_adapter.h"
#include "wlc_gles_program.h"
#include "wlc_gles_state.h"
#include "wlc_gles_texture.h"

#include <cstring>

#define CHECK(condition) do { if (!(condition)) return __LINE__; } while (0)

namespace {
struct Trace {
    const char* glVersion = "OpenGL ES 3.2 host-stub";
    int32_t glGetStringCalls = 0;
    int32_t programsCreated = 0, programsDeleted = 0;
    int32_t buffersCreated = 0, buffersDeleted = 0;
    int32_t texturesCreated = 0, texturesDeleted = 0;
    int32_t drawCalls = 0, samplingCalls = 0, uploadCalls = 0;
    int32_t blurDestroyCalls = 0;
    GLuint currentProgram = 0, currentBuffer = 0, currentTexture = 0;
    GLuint previewTexture = 0;
    uint32_t uploadWidth = 0, uploadHeight = 0;
    int32_t errors = 0;
    bool forceContextLost = false;
} *g = nullptr;

void setError(void* data, const char*) {
    ++static_cast<Trace*>(data)->errors;
}
void logMessage(void*, const char*) {}
void markContextLost(void* data) { static_cast<Trace*>(data)->forceContextLost = true; }
}

const GLubyte* glGetString(GLenum name) {
    if (!g || name != GL_VERSION) return nullptr;
    ++g->glGetStringCalls;
    return reinterpret_cast<const GLubyte*>(g->glVersion);
}
GLuint glCreateShader(GLenum) { return 1; }
void glShaderSource(GLuint, GLsizei, const GLchar* const*, const GLint*) {}
void glCompileShader(GLuint) {}
void glGetShaderiv(GLuint, GLenum pname, GLint* value) {
    if (value) *value = pname == GL_COMPILE_STATUS ? GL_TRUE : GL_FALSE;
}
void glGetShaderInfoLog(GLuint, GLsizei, GLsizei*, GLchar* output) {
    if (output) output[0] = '\0';
}
void glDeleteShader(GLuint) {}
GLuint glCreateProgram() { ++g->programsCreated; return 100 + g->programsCreated; }
void glAttachShader(GLuint, GLuint) {}
void glBindAttribLocation(GLuint, GLuint, const GLchar*) {}
void glLinkProgram(GLuint) {}
void glGetProgramiv(GLuint, GLenum pname, GLint* value) {
    if (value == nullptr) return;
    if (pname == GL_LINK_STATUS) {
        *value = GL_TRUE;
    } else if (pname == GL_ACTIVE_UNIFORMS) {
        *value = 17;
    } else if (pname == GL_ACTIVE_UNIFORM_MAX_LENGTH) {
        *value = 32;
    } else {
        *value = 0;
    }
}
void glGetProgramInfoLog(GLuint, GLsizei, GLsizei*, GLchar* output) {
    if (output) output[0] = '\0';
}
void glDeleteProgram(GLuint) {}
void glEnableVertexAttribArray(GLuint) {}
void glDisableVertexAttribArray(GLuint) {}
void glVertexAttribPointer(GLuint, GLint, GLenum, GLboolean, GLsizei, const void*) {}
void glDrawArrays(GLenum, GLint, GLsizei) { ++g->drawCalls; }

GLuint wlc_gles_buffer_create(GLenum, GLsizeiptr, const void*, GLenum) {
    ++g->buffersCreated; return 200 + g->buffersCreated;
}
void wlc_gles_buffer_delete(GLuint buffer) { if (buffer) ++g->buffersDeleted; }
void wlc_gles_buffer_bind(GLenum, GLuint buffer) { g->currentBuffer = buffer; }
GLuint wlc_gles_texture_create(const WlcTextureSampling&) {
    ++g->texturesCreated; return 300 + g->texturesCreated;
}
void wlc_gles_texture_delete(GLuint texture) { if (texture) ++g->texturesDeleted; }
void wlc_gles_texture_bind(GLenum, GLuint texture) { g->currentTexture = texture; }
GLint wlc_gles_program_attribute_location(GLuint, const char* name) {
    return std::strcmp(name, "aPosition") == 0 ? 0 : 1;
}
GLint wlc_gles_program_uniform_location(GLuint, const char*) { return 3; }
void wlc_gles_program_use(GLuint program) { g->currentProgram = program; }
void wlc_gles_program_delete(GLuint program) { if (program) ++g->programsDeleted; }
void wlc_gles_uniform_1i(GLint, GLint) {}
void wlc_gles_uniform_1f(GLint, GLfloat) {}
void wlc_gles_uniform_2f(GLint, GLfloat, GLfloat) {}
void wlc_gles_uniform_1fv(GLint, GLsizei, const GLfloat*) {}
void wlc_gles_uniform_4f(GLint, GLfloat, GLfloat, GLfloat, GLfloat) {}
void wlc_gles_viewport(GLint, GLint, GLsizei, GLsizei) {}
void wlc_gles_active_texture(GLenum) {}
void wlc_gles_disable(GLenum) {}

bool wlc_gles_error_check(const WlcGlesErrorContext& context, const char*) {
    if (g->forceContextLost) {
        if (context.markContextLost) context.markContextLost(context.userData);
        return false;
    }
    return true;
}
bool wlc_gles_error_clear(const WlcGlesErrorContext&) { return true; }
bool wlc_gles_texture_format_resolve(int32_t format, WlcGlesTextureFormat* output) {
    if (!output || format < WLC_PIXEL_FORMAT_RGBA8 || format > WLC_PIXEL_FORMAT_RG8) return false;
    output->internalFormat = GL_RGBA; output->externalFormat = GL_RGBA;
    output->type = GL_UNSIGNED_BYTE; output->bytesPerPixel = 4;
    return true;
}
bool wlc_gles_texture_resource_create_batch(const WlcGlesTextureResourceContext&,
        uint32_t count, GLuint* output, const WlcTextureSampling&, const char*) {
    if (!output || count == 0) return false;
    for (uint32_t i = 0; i < count; ++i) output[i] = 500 + i;
    return true;
}
void wlc_gles_texture_resource_delete(GLuint) {}
void wlc_gles_texture_resource_delete_batch(GLuint*, uint32_t) {}
bool wlc_gles_texture_resource_upload(const WlcGlesTextureResourceContext&,
        GLuint texture, GLsizei width, GLsizei height, GLint, GLenum, GLenum,
        const void*, bool, const char*, const char*, double*) {
    ++g->uploadCalls; g->previewTexture = texture;
    g->uploadWidth = static_cast<uint32_t>(width);
    g->uploadHeight = static_cast<uint32_t>(height);
    return true;
}
bool wlc_gles_texture_resource_apply_sampling(const WlcGlesTextureResourceContext&,
        GLuint, const WlcTextureSampling&, const char*, const char*) {
    ++g->samplingCalls; return true;
}
void wlc_gles_blur_scratch_destroy(WlcGlesBlurState* state) {
    if (state) *state = {};
}
bool wlc_gles_blur_scratch_create(const WlcGlesBlurContext&, WlcGlesBlurState*,
        uint32_t, uint32_t) { return false; }
void wlc_gles_blur_destroy(const WlcGlesBlurContext&, WlcGlesBlurState* state) {
    ++g->blurDestroyCalls;
    if (state) *state = {};
}
bool wlc_gles_blur_execute(const WlcGlesBlurContext&, WlcGlesBlurState*,
        GLuint, GLuint, uint32_t, uint32_t, int32_t, int32_t, int32_t,
        WlcGlesBlurTimings*) { return false; }
bool wlc_gles_blur_execute_to_target(const WlcGlesBlurContext&,
        WlcGlesBlurState*, GLuint, GLuint, uint32_t, uint32_t, int32_t,
        GLuint, GLuint, GLuint, GLuint) { return false; }
bool wlc_gles_render_target_create(const WlcGlesRenderTargetContext&,
        uint32_t, uint32_t, WlcGlesRenderTargetObjects*) { return false; }
void wlc_gles_render_target_destroy(const WlcGlesRenderTargetObjects&) {}
bool wlc_gles_render_target_begin(const WlcGlesRenderTargetContext&,
        GLuint, uint32_t, uint32_t, float, float, float, float) { return false; }
bool wlc_gles_render_target_restore(const WlcGlesRenderTargetContext&,
        GLuint, int32_t, int32_t) { return false; }
bool wlc_gles_frame_clear_surface(const WlcGlesFrameContext&,
        int32_t, int32_t, float, float, float, float) { return false; }
bool wlc_gles_frame_begin(const WlcGlesFrameContext&,
        int32_t, int32_t, float, float, float, float) { return false; }
void wlc_gles_frame_prepare_present() {}
void wlc_gles_frame_finish_present() {}

WlcGlesCompositorAdapter::WlcGlesCompositorAdapter(const WlcGlesCompositorContext&) {}
bool WlcGlesCompositorAdapter::begin() { return false; }
bool WlcGlesCompositorAdapter::bindTexture(uint32_t, const WlcCompositorTextureBinding&) { return false; }
bool WlcGlesCompositorAdapter::applyUniforms(const WlcCompositorDrawPacket&) { return false; }
bool WlcGlesCompositorAdapter::applyBlend(const WlcCompositorBlendPolicy&) { return false; }
bool WlcGlesCompositorAdapter::uploadGeometry(const float[16]) { return false; }
bool WlcGlesCompositorAdapter::drawTriangleStrip() { return false; }
bool WlcGlesCompositorAdapter::finish() { return false; }
void WlcGlesCompositorAdapter::abort() noexcept {}
bool wlc_compositor_execute_draw_packet(const WlcCompositorDrawPacket&,
        const WlcCompositorDrawResources&, WlcCompositorCommandSink&) noexcept { return false; }

int main() {
    Trace trace;
    g = &trace;
    WlcGlesRendererSession renderer;
    CHECK(renderer.queryCapability(WLC_RENDERER_CAPABILITY_CUSTOM_SHADER)
            == static_cast<WlcCustomShaderBackend*>(&renderer));
    CHECK(renderer.queryCapability(0) == nullptr);
    const WlcRendererBackendContext context{&trace, setError, logMessage, markContextLost};

    // The renderer detects its own GLES capability only after a valid context is supplied.
    CHECK(!renderer.initialize({&trace, nullptr, logMessage}));
    CHECK(trace.glGetStringCalls == 0);
    CHECK(renderer.initialize(context));
    CHECK(!renderer.initialize(context));
    CHECK(trace.glGetStringCalls == 1);
    CHECK(renderer.shaderManager().contextGeneration() != 0);
    const uint64_t firstShaderGeneration = renderer.shaderManager().contextGeneration();
    CHECK(renderer.shaderManager().capacity() == WlcGlesShaderManager::kDefaultCapacity);

    const WlcGlesShaderAttributeDesc shaderAttributes[] = {{"aPosition", 0, true}};
    const WlcGlesShaderUniformDesc shaderUniforms[] = {{"uAmount", WlcGlesUniformType::Float, true}};
    const WlcGlesShaderDesc shaderDesc{
        "session-smoke", 1, nullptr, nullptr,
        "#version 300 es\nin vec2 aPosition; void main(){gl_Position=vec4(aPosition,0.0,1.0);}",
        "#version 300 es\nprecision mediump float; uniform float uAmount; out vec4 color; void main(){color=vec4(uAmount);}",
        shaderAttributes, 1, shaderUniforms, 1
    };
    WlcGlesShaderHandle shaderHandle = 0;
    CHECK(renderer.shaderManager().resolve(shaderDesc, &shaderHandle));
    CHECK(shaderHandle != 0 && renderer.shaderManager().size() == 1);
    const int32_t shaderProgramsCreated = trace.programsCreated;
    WlcGlesShaderHandle cachedShaderHandle = 0;
    CHECK(renderer.shaderManager().resolve(shaderDesc, &cachedShaderHandle));
    CHECK(cachedShaderHandle == shaderHandle && trace.programsCreated == shaderProgramsCreated);
    CHECK(renderer.shaderManager().bind(shaderHandle));
    CHECK(renderer.shaderManager().setFloat(shaderHandle, "uAmount", 0.25f));

    CHECK(renderer.supportsPixelFormat(WLC_PIXEL_FORMAT_RGBA8));
    CHECK(renderer.supportsPixelFormat(WLC_PIXEL_FORMAT_RGB8));
    CHECK(renderer.supportsPixelFormat(WLC_PIXEL_FORMAT_R8));
    CHECK(renderer.supportsPixelFormat(WLC_PIXEL_FORMAT_RG8));

    // The first backend draw lazily creates the session-owned production pipeline.
    const WlcTextureSampling sampling{};
    CHECK(renderer.drawTexture(77, sampling, 640, 480));
    CHECK(trace.programsCreated == 2 && trace.buffersCreated == 2
            && trace.texturesCreated == 1 && trace.drawCalls == 1);
    CHECK(trace.currentProgram == 0 && trace.currentBuffer == 0);
    CHECK(trace.currentTexture == 77 && trace.samplingCalls == 1);

    // Repeated draws reuse the same session pipeline; they do not recreate GL objects.
    CHECK(renderer.drawTexture(77, sampling, 640, 480));
    CHECK(trace.programsCreated == 2 && trace.buffersCreated == 2
            && trace.texturesCreated == 1 && trace.drawCalls == 2);

    // The compatibility preview uses the same owned default texture and draw pipeline.
    const uint8_t pixels[4] = {1, 2, 3, 4};
    CHECK(renderer.uploadPreviewRgba(pixels, 1, 1, false));
    CHECK(trace.uploadCalls == 1 && trace.previewTexture != 0
            && trace.uploadWidth == 1 && trace.uploadHeight == 1);
    CHECK(renderer.drawPreview(320, 240));
    CHECK(trace.drawCalls == 3);
    const int32_t programsBeforeShutdown = trace.programsDeleted;
    const int32_t buffersBeforeShutdown = trace.buffersDeleted;
    const int32_t texturesBeforeShutdown = trace.texturesDeleted;

    // Shutdown releases all pipeline GL objects while the owning session is alive.
    renderer.shutdown();
    CHECK(trace.programsDeleted == programsBeforeShutdown + 2);
    CHECK(trace.buffersDeleted == buffersBeforeShutdown + 2);
    CHECK(trace.texturesDeleted == texturesBeforeShutdown + 1);
    CHECK(!renderer.supportsPixelFormat(WLC_PIXEL_FORMAT_RGBA8));
    CHECK(!renderer.drawPreview(320, 240));
    CHECK(!renderer.drawTexture(77, sampling, 640, 480));

    // Shutdown is safe to repeat and must not double-delete the pipeline objects.
    renderer.shutdown();
    CHECK(trace.programsDeleted == programsBeforeShutdown + 2);
    CHECK(trace.buffersDeleted == buffersBeforeShutdown + 2);
    CHECK(trace.texturesDeleted == texturesBeforeShutdown + 1);

    // Reinitialization after shutdown creates a fresh session; ES2 keeps R8/RG8 unavailable.
    trace.glVersion = "OpenGL ES 2.0 host-stub";
    CHECK(renderer.initialize(context));
    CHECK(renderer.shaderManager().contextGeneration() != firstShaderGeneration);
    CHECK(renderer.supportsPixelFormat(WLC_PIXEL_FORMAT_RGBA8));
    CHECK(!renderer.supportsPixelFormat(WLC_PIXEL_FORMAT_R8));
    CHECK(!renderer.supportsPixelFormat(WLC_PIXEL_FORMAT_RG8));
    CHECK(renderer.drawPreview(100, 100));
    CHECK(trace.programsCreated == 3 && trace.buffersCreated == 4
            && trace.texturesCreated == 2);
    renderer.shutdown();
    CHECK(trace.programsDeleted == programsBeforeShutdown + 3);
    CHECK(trace.buffersDeleted == buffersBeforeShutdown + 4);
    CHECK(trace.texturesDeleted == texturesBeforeShutdown + 2);

    // Context loss invalidates the manager without deleting GL programs.
    trace.glVersion = "OpenGL ES 3.2 host-stub";
    CHECK(renderer.initialize(context));
    WlcGlesShaderHandle cachedBeforeLoss = 0;
    CHECK(renderer.shaderManager().resolve(shaderDesc, &cachedBeforeLoss));
    CHECK(cachedBeforeLoss != 0 && renderer.shaderManager().size() == 1);
    WlcCustomShaderDescriptor retainedDescriptor;
    retainedDescriptor.id = "custom.session.retained";
    retainedDescriptor.revision = 1;
    retainedDescriptor.gles2FragmentSource =
            "precision mediump float; varying vec2 vTexCoord; uniform sampler2D uTexture;"
            "void main(){gl_FragColor=texture2D(uTexture,vTexCoord);}";
    retainedDescriptor.gles3FragmentSource =
            "#version 300 es\nprecision mediump float; in vec2 vTexCoord;"
            "uniform sampler2D uTexture; out vec4 color;"
            "void main(){color=texture(uTexture,vTexCoord);}";
    WlcCustomShaderBackend* customBackend = static_cast<WlcCustomShaderBackend*>(
            renderer.queryCapability(WLC_RENDERER_CAPABILITY_CUSTOM_SHADER));
    CHECK(customBackend != nullptr);
    WlcCustomShaderId retainedId = 0;
    CHECK(customBackend->registerCustomShader(retainedDescriptor, &retainedId));
    CHECK(retainedId != 0 && customBackend->findCustomShader(retainedId) != nullptr
            && renderer.customShaderRegistry().size() == 1);

    const int32_t deletesBeforeLoss = trace.programsDeleted;
    trace.forceContextLost = true;
    WlcGlesShaderDesc secondShaderDesc = shaderDesc;
    secondShaderDesc.id = "session-smoke-loss-trigger";
    WlcGlesShaderHandle lostHandle = 0;
    CHECK(!renderer.shaderManager().resolve(secondShaderDesc, &lostHandle));
    CHECK(lostHandle == 0 && renderer.shaderManager().size() == 0);
    CHECK(!renderer.shaderManager().bind(cachedBeforeLoss));
    CHECK(trace.programsDeleted == deletesBeforeLoss);
    // The CPU descriptor survives EGL loss and is released only with the session.
    CHECK(renderer.customShaderRegistry().find(retainedId) != nullptr);
    renderer.shutdown();
    CHECK(renderer.customShaderRegistry().size() == 0);
    CHECK(trace.programsDeleted == deletesBeforeLoss);
    trace.forceContextLost = false;

    g = nullptr;
    return 0;
}

/* Host lifecycle smoke supplies inert external-image hooks. The Android-only
 * implementation is compiled and linked by the native ABI workflows. */
bool wlc_gles_external_texture_ensure(
        const WlcGlesExternalTextureContext&,
        WlcGlesExternalTexturePipeline*) {
    return false;
}
GLuint wlc_gles_external_texture_create(const WlcGlesExternalTextureContext&) {
    return 0;
}
bool wlc_gles_external_texture_copy(
        const WlcGlesExternalTextureContext&,
        const WlcGlesExternalTexturePipeline&,
        GLuint, GLuint, uint32_t, uint32_t, int32_t, int32_t, const float*) {
    return false;
}
void wlc_gles_external_texture_delete(GLuint) {}
void wlc_gles_external_texture_pipeline_destroy(
        WlcGlesExternalTexturePipeline* pipeline) {
    if (pipeline != nullptr) *pipeline = {};
}
