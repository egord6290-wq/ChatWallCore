#include "wlc_gles_texture_resource_adapter.h"

#include "wlc_gles_state.h"
#include "wlc_gles_texture.h"
#include "wlc_graphics_resource_types.h"

#ifdef NDEBUG
#undef NDEBUG
#endif
#include <cassert>
#include <string>
#include <vector>

namespace {

struct FakeGl {
    std::vector<std::string> calls;
    GLuint nextId = 1;
    uint32_t createCount = 0;
    uint32_t failAt = 0;
    bool samplingValid = true;
};

struct TestState {
    std::vector<std::string> checks;
    std::string error;
    bool checkResult = true;
};

FakeGl* gFakeGl = nullptr;

void setError(void* userData, const char* message) {
    static_cast<TestState*>(userData)->error = message == nullptr ? "" : message;
}

bool checkError(void* userData, const char* operation) {
    auto* state = static_cast<TestState*>(userData);
    state->checks.emplace_back(operation == nullptr ? "" : operation);
    if (!state->checkResult) {
        state->error = "simulated GL error";
    }
    return state->checkResult;
}

}  // namespace

GLuint wlc_gles_texture_create(const WlcTextureSampling& sampling) {
    gFakeGl->calls.emplace_back("create:" + std::to_string(static_cast<int>(sampling.minFilter)) + ":"
            + std::to_string(static_cast<int>(sampling.magFilter)) + ":"
            + std::to_string(static_cast<int>(sampling.wrapS)) + ":"
            + std::to_string(static_cast<int>(sampling.wrapT)));
    ++gFakeGl->createCount;
    if (gFakeGl->failAt != 0 && gFakeGl->createCount == gFakeGl->failAt) {
        return 0;
    }
    return gFakeGl->nextId++;
}

void wlc_gles_texture_delete(GLuint texture) {
    gFakeGl->calls.emplace_back("delete:" + std::to_string(texture));
}

void wlc_gles_texture_bind(GLenum, GLuint texture) {
    gFakeGl->calls.emplace_back("bind:" + std::to_string(texture));
}

void wlc_gles_pixel_store(GLenum, GLint value) {
    gFakeGl->calls.emplace_back("pixel-store:" + std::to_string(value));
}

void wlc_gles_texture_update(GLint, GLint, GLsizei width, GLsizei height,
                             GLenum, GLenum, const void*) {
    gFakeGl->calls.emplace_back("update:" + std::to_string(width) + "x"
            + std::to_string(height));
}

void wlc_gles_texture_allocate(GLint, GLsizei width, GLsizei height,
                               GLenum, GLenum, const void*) {
    gFakeGl->calls.emplace_back("allocate:" + std::to_string(width) + "x"
            + std::to_string(height));
}

bool wlc_gles_texture_apply_sampling(GLenum, const WlcTextureSampling&) {
    gFakeGl->calls.emplace_back("sampling");
    return gFakeGl->samplingValid;
}

int main() {
    FakeGl gl;
    TestState state;
    gFakeGl = &gl;
    const WlcGlesTextureResourceContext context{&state, setError, checkError};

    GLuint textures[3] = {99, 99, 99};
    assert(wlc_gles_texture_resource_create_batch(
            context, 3, textures, WlcTextureSampling{}, "batch init"));
    assert(textures[0] == 1 && textures[1] == 2 && textures[2] == 3);
    assert(gl.createCount == 3);
    assert(state.checks.size() == 1 && state.checks[0] == "batch init");

    wlc_gles_texture_resource_delete_batch(textures, 3);
    assert(textures[0] == 0 && textures[1] == 0 && textures[2] == 0);
    assert(gl.calls[gl.calls.size() - 3] == "delete:1");
    assert(gl.calls[gl.calls.size() - 2] == "delete:2");
    assert(gl.calls[gl.calls.size() - 1] == "delete:3");

    gl.calls.clear();
    wlc_gles_texture_resource_delete(42);
    assert(gl.calls.back() == "delete:42");

    gl.calls.clear();
    gl.createCount = 0;
    gl.nextId = 10;
    gl.failAt = 2;
    state.checks.clear();
    state.error.clear();
    const bool partialFailure = wlc_gles_texture_resource_create_batch(
            context, 3, textures, WlcTextureSampling{}, "must not run");
    assert(!partialFailure);
    assert(textures[0] == 0 && textures[1] == 0 && textures[2] == 0);
    assert(state.error == "glGenTextures failed during independent texture batch create");
    assert(state.checks.empty());
    assert(gl.calls.back() == "delete:10");

    gl.calls.clear();
    gl.createCount = 0;
    gl.nextId = 20;
    gl.failAt = 0;
    state.checks.clear();
    state.error.clear();
    state.checkResult = false;
    const bool glFailure = wlc_gles_texture_resource_create_batch(
            context, 2, textures, WlcTextureSampling{}, nullptr);
    assert(!glFailure);
    assert(textures[0] == 0 && textures[1] == 0);
    assert(state.checks.size() == 1);
    assert(state.checks[0] == "Independent texture batch initialization failed");
    assert(state.error == "simulated GL error");
    assert(gl.calls[gl.calls.size() - 2] == "delete:20");
    assert(gl.calls[gl.calls.size() - 1] == "delete:21");

    state.checkResult = true;
    state.error.clear();
    gl.calls.clear();
    const unsigned char pixels[4] = {1, 2, 3, 4};
    double uploadMs = -1.0;
    assert(wlc_gles_texture_resource_upload(context, 7, 2, 2, 4, 5, 6,
            pixels, false, "update failed", "allocation failed", &uploadMs));
    assert(uploadMs >= 0.0);
    assert(gl.calls[0] == "bind:7");
    assert(gl.calls[1] == "pixel-store:1");
    assert(gl.calls[2] == "allocate:2x2");
    assert(state.checks.back() == "allocation failed");

    gl.calls.clear();
    assert(wlc_gles_texture_resource_upload(context, 7, 2, 2, 4, 5, 6,
            pixels, true, "update failed", "allocation failed", nullptr));
    assert(gl.calls[2] == "update:2x2");
    assert(state.checks.back() == "update failed");

    gl.calls.clear();
    assert(wlc_gles_texture_resource_apply_sampling(
            context, 7, WlcTextureSampling{}, "invalid sampling", "sampling failed"));
    assert(gl.calls[0] == "bind:7" && gl.calls[1] == "sampling");

    gl.samplingValid = false;
    state.error.clear();
    assert(!wlc_gles_texture_resource_apply_sampling(
            context, 7, WlcTextureSampling{}, "invalid sampling", "sampling failed"));
    assert(state.error == "invalid sampling");

    gl.calls.clear();
    state.error.clear();
    assert(!wlc_gles_texture_resource_upload(context, 0, 2, 2, 4, 5, 6,
            pixels, false, "update failed", "allocation failed", nullptr));
    assert(state.error == "Invalid GLES texture-resource upload arguments");
    assert(gl.calls.empty());

    const WlcGlesTextureResourceContext incomplete{&state, setError, nullptr};
    state.error.clear();
    assert(!wlc_gles_texture_resource_apply_sampling(
            incomplete, 7, WlcTextureSampling{}, "invalid sampling", "sampling failed"));
    assert(state.error == "GLES texture-resource adapter has no GL error callback");
    return 0;
}
