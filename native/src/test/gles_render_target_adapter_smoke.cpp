#include "wlc_gles_render_target_adapter.h"

#include "wlc_gles_framebuffer.h"
#include "wlc_gles_state.h"
#include "wlc_gles_texture.h"

#include <cstdint>
#include <limits>
#include <string>
#include <vector>

#define CHECK(condition) do { if (!(condition)) return __LINE__; } while (0)

namespace {

struct Trace {
    GLuint nextTexture = 10;
    GLuint nextFramebuffer = 20;
    bool textureCreateFails = false;
    bool textureAllocationCheckFails = false;
    bool framebufferCreateFails = false;
    bool framebufferComplete = true;
    bool setupCheckFails = false;
    bool beginCheckFails = false;
    bool restoreCheckFails = false;
    int32_t checkCalls = 0;
    int32_t textureCreates = 0;
    int32_t textureAllocations = 0;
    int32_t textureDeletes = 0;
    int32_t textureBinds = 0;
    int32_t framebufferCreates = 0;
    int32_t framebufferDeletes = 0;
    int32_t framebufferBinds = 0;
    int32_t framebufferAttachments = 0;
    int32_t framebufferStatusChecks = 0;
    int32_t viewportCalls = 0;
    int32_t disableCalls = 0;
    int32_t clearColorCalls = 0;
    int32_t clearCalls = 0;
    GLuint boundTexture = 0;
    GLuint boundFramebuffer = 0;
    GLuint attachedTexture = 0;
    GLenum lastTextureTarget = 0;
    GLint lastInternalFormat = 0;
    GLsizei lastTextureWidth = 0;
    GLsizei lastTextureHeight = 0;
    GLenum lastExternalFormat = 0;
    GLenum lastType = 0;
    GLint viewportWidth = 0;
    GLint viewportHeight = 0;
    GLfloat clearRed = 0;
    GLfloat clearGreen = 0;
    GLfloat clearBlue = 0;
    GLfloat clearAlpha = 0;
    GLbitfield clearMask = 0;
    GLenum disabledCapability = 0;
    std::string lastError;
    std::vector<GLuint> framebufferBindHistory;
};

Trace* gTrace = nullptr;

void setError(void* userData, const char* message) {
    auto* trace = static_cast<Trace*>(userData);
    if (trace) trace->lastError = message ? message : "";
}

bool checkError(void* userData, const char* operation) {
    auto* trace = static_cast<Trace*>(userData);
    if (!trace) return false;
    ++trace->checkCalls;
    if (trace->textureAllocationCheckFails
            && std::string(operation) == "Render-target texture allocation failed") return false;
    if (trace->setupCheckFails
            && std::string(operation) == "Render-target framebuffer setup failed") return false;
    if (trace->beginCheckFails
            && std::string(operation) == "Render-target begin/clear failed") return false;
    if (trace->restoreCheckFails
            && std::string(operation) == "Render-target restore failed") return false;
    return true;
}

}  // namespace

GLuint wlc_gles_texture_create(const WlcTextureSampling&) {
    if (!gTrace) return 0;
    ++gTrace->textureCreates;
    return gTrace->textureCreateFails ? 0 : gTrace->nextTexture++;
}
void wlc_gles_texture_delete(GLuint texture) {
    if (gTrace && texture) ++gTrace->textureDeletes;
}
void wlc_gles_texture_bind(GLenum target, GLuint texture) {
    if (!gTrace) return;
    ++gTrace->textureBinds;
    gTrace->lastTextureTarget = target;
    gTrace->boundTexture = texture;
}
void wlc_gles_texture_allocate(GLint internalFormat, GLsizei width, GLsizei height,
                               GLenum externalFormat, GLenum type, const void*) {
    if (!gTrace) return;
    ++gTrace->textureAllocations;
    gTrace->lastInternalFormat = internalFormat;
    gTrace->lastTextureWidth = width;
    gTrace->lastTextureHeight = height;
    gTrace->lastExternalFormat = externalFormat;
    gTrace->lastType = type;
}

GLuint wlc_gles_framebuffer_create(void) {
    if (!gTrace) return 0;
    ++gTrace->framebufferCreates;
    return gTrace->framebufferCreateFails ? 0 : gTrace->nextFramebuffer++;
}
void wlc_gles_framebuffer_delete(GLuint framebuffer) {
    if (gTrace && framebuffer) ++gTrace->framebufferDeletes;
}
void wlc_gles_framebuffer_bind(GLuint framebuffer) {
    if (!gTrace) return;
    ++gTrace->framebufferBinds;
    gTrace->boundFramebuffer = framebuffer;
    gTrace->framebufferBindHistory.push_back(framebuffer);
}
void wlc_gles_framebuffer_attach_texture(GLuint texture) {
    if (!gTrace) return;
    ++gTrace->framebufferAttachments;
    gTrace->attachedTexture = texture;
}
GLenum wlc_gles_framebuffer_status(void) {
    if (!gTrace) return 0;
    ++gTrace->framebufferStatusChecks;
    return gTrace->framebufferComplete ? GL_FRAMEBUFFER_COMPLETE : 0;
}

void wlc_gles_viewport(GLint, GLint, GLsizei width, GLsizei height) {
    if (!gTrace) return;
    ++gTrace->viewportCalls;
    gTrace->viewportWidth = width;
    gTrace->viewportHeight = height;
}
void wlc_gles_disable(GLenum capability) {
    if (!gTrace) return;
    ++gTrace->disableCalls;
    gTrace->disabledCapability = capability;
}
void wlc_gles_clear_color(GLfloat red, GLfloat green, GLfloat blue, GLfloat alpha) {
    if (!gTrace) return;
    ++gTrace->clearColorCalls;
    gTrace->clearRed = red;
    gTrace->clearGreen = green;
    gTrace->clearBlue = blue;
    gTrace->clearAlpha = alpha;
}
void wlc_gles_clear(GLbitfield mask) {
    if (!gTrace) return;
    ++gTrace->clearCalls;
    gTrace->clearMask = mask;
}

int main() {
    Trace trace;
    gTrace = &trace;
    const WlcGlesRenderTargetContext context{&trace, setError, checkError};

    // Context and output validation must not allocate or mutate the caller's output.
    WlcGlesRenderTargetObjects output{777, 888};
    CHECK(!wlc_gles_render_target_create({&trace, nullptr, checkError}, 64, 32, &output));
    CHECK(!wlc_gles_render_target_create({&trace, setError, nullptr}, 64, 32, &output));
    CHECK(!wlc_gles_render_target_create(context, 0, 32, &output));
    CHECK(!wlc_gles_render_target_create(context, 64, 0, &output));
    CHECK(!wlc_gles_render_target_create(context,
            std::numeric_limits<uint32_t>::max(), 32, &output));
    CHECK(!wlc_gles_render_target_create(context, 64, 32, nullptr));
    CHECK(output.textureId == 777 && output.framebufferId == 888);
    CHECK(trace.textureCreates == 0 && trace.framebufferCreates == 0);

    // Texture object creation failure stops before storage/FBO work.
    trace.textureCreateFails = true;
    CHECK(!wlc_gles_render_target_create(context, 64, 32, &output));
    CHECK(trace.lastError == "glGenTextures failed for render target");
    CHECK(trace.textureAllocations == 0 && trace.framebufferCreates == 0);
    trace.textureCreateFails = false;

    // Storage failure releases the texture and never creates an FBO.
    trace.textureAllocationCheckFails = true;
    CHECK(!wlc_gles_render_target_create(context, 64, 32, &output));
    CHECK(trace.textureDeletes == 1 && trace.framebufferCreates == 0);
    trace.textureAllocationCheckFails = false;

    // FBO object creation failure releases the already allocated texture.
    trace.framebufferCreateFails = true;
    CHECK(!wlc_gles_render_target_create(context, 64, 32, &output));
    CHECK(trace.textureDeletes == 2);
    trace.framebufferCreateFails = false;

    // Incomplete attachment rolls back both objects and unbinds transient state.
    trace.framebufferComplete = false;
    CHECK(!wlc_gles_render_target_create(context, 64, 32, &output));
    CHECK(trace.lastError == "Render-target framebuffer is incomplete");
    CHECK(trace.framebufferDeletes == 1 && trace.textureDeletes == 3);
    CHECK(trace.boundFramebuffer == 0 && trace.boundTexture == 0);
    CHECK(output.textureId == 777 && output.framebufferId == 888);
    trace.framebufferComplete = true;

    // A GL error after attachment also rolls back the pair.
    trace.setupCheckFails = true;
    CHECK(!wlc_gles_render_target_create(context, 64, 32, &output));
    CHECK(trace.framebufferDeletes == 2 && trace.textureDeletes == 4);
    CHECK(trace.boundFramebuffer == 0 && trace.boundTexture == 0);
    trace.setupCheckFails = false;

    // Successful allocation publishes both handles only after completeness checks.
    CHECK(wlc_gles_render_target_create(context, 96, 48, &output));
    CHECK(output.textureId == 14 && output.framebufferId == 22);
    CHECK(trace.lastInternalFormat == GL_RGBA && trace.lastExternalFormat == GL_RGBA);
    CHECK(trace.lastTextureWidth == 96 && trace.lastTextureHeight == 48);
    CHECK(trace.lastType == GL_UNSIGNED_BYTE);
    CHECK(trace.attachedTexture == output.textureId);
    CHECK(trace.boundFramebuffer == 0 && trace.boundTexture == 0);

    // Begin validates the target, binds it, applies dimensions, disables blend and clears.
    const int32_t bindsBeforeBegin = trace.framebufferBinds;
    CHECK(!wlc_gles_render_target_begin(context, 0, 96, 48, 0, 0, 0, 1));
    CHECK(!wlc_gles_render_target_begin(context, output.framebufferId, 0, 48, 0, 0, 0, 1));
    CHECK(!wlc_gles_render_target_begin(context, output.framebufferId,
            std::numeric_limits<uint32_t>::max(), 48, 0, 0, 0, 1));
    CHECK(wlc_gles_render_target_begin(context, output.framebufferId,
            96, 48, 0.1f, 0.2f, 0.3f, 0.4f));
    CHECK(trace.framebufferBinds == bindsBeforeBegin + 1);
    CHECK(trace.boundFramebuffer == output.framebufferId);
    CHECK(trace.viewportWidth == 96 && trace.viewportHeight == 48);
    CHECK(trace.disabledCapability == GL_BLEND);
    CHECK(trace.clearRed == 0.1f && trace.clearGreen == 0.2f
            && trace.clearBlue == 0.3f && trace.clearAlpha == 0.4f);
    CHECK(trace.clearMask == GL_COLOR_BUFFER_BIT);

    // A failed begin check propagates; the caller explicitly restores its parent.
    trace.beginCheckFails = true;
    CHECK(!wlc_gles_render_target_begin(context, output.framebufferId,
            96, 48, 0, 0, 0, 1));
    CHECK(trace.boundFramebuffer == output.framebufferId);
    trace.beginCheckFails = false;

    // Restore supports both a parent FBO and the default surface (framebuffer zero).
    CHECK(wlc_gles_render_target_restore(context, 31, 320, 240));
    CHECK(trace.boundFramebuffer == 31);
    CHECK(trace.viewportWidth == 320 && trace.viewportHeight == 240);
    CHECK(trace.disabledCapability == GL_BLEND);
    CHECK(wlc_gles_render_target_restore(context, 0, 800, 600));
    CHECK(trace.boundFramebuffer == 0);
    CHECK(trace.viewportWidth == 800 && trace.viewportHeight == 600);

    trace.restoreCheckFails = true;
    CHECK(!wlc_gles_render_target_restore(context, 31, 320, 240));
    trace.restoreCheckFails = false;
    CHECK(!wlc_gles_render_target_restore(context, 31, 0, 240));

    // Explicit destruction is safe for zero handles and deletes a pair exactly once per call.
    const int32_t framebufferDeletesBefore = trace.framebufferDeletes;
    const int32_t textureDeletesBefore = trace.textureDeletes;
    wlc_gles_render_target_destroy({});
    CHECK(trace.framebufferDeletes == framebufferDeletesBefore);
    CHECK(trace.textureDeletes == textureDeletesBefore);
    wlc_gles_render_target_destroy(output);
    CHECK(trace.framebufferDeletes == framebufferDeletesBefore + 1);
    CHECK(trace.textureDeletes == textureDeletesBefore + 1);

    gTrace = nullptr;
    return 0;
}
