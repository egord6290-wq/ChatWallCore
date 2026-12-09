#include "wlc_gles_texture_object_adapter.h"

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
};

struct TestContext {
    std::vector<std::string> checks;
    std::string error;
    bool checkResult = true;
};

FakeGl* gFakeGl = nullptr;

void setError(void* userData, const char* message) {
    static_cast<TestContext*>(userData)->error = message == nullptr ? "" : message;
}

bool checkError(void* userData, const char* operation) {
    auto* context = static_cast<TestContext*>(userData);
    context->checks.emplace_back(operation == nullptr ? "" : operation);
    if (!context->checkResult) {
        context->error = "simulated GL error";
    }
    return context->checkResult;
}

}  // namespace

GLuint wlc_gles_texture_create(GLint minFilter, GLint magFilter, GLint wrapS, GLint wrapT) {
    assert(gFakeGl != nullptr);
    gFakeGl->calls.emplace_back("create:" + std::to_string(minFilter) + ":"
            + std::to_string(magFilter) + ":" + std::to_string(wrapS) + ":"
            + std::to_string(wrapT));
    ++gFakeGl->createCount;
    if (gFakeGl->failAt != 0 && gFakeGl->createCount == gFakeGl->failAt) {
        return 0;
    }
    return gFakeGl->nextId++;
}

void wlc_gles_texture_delete(GLuint texture) {
    assert(gFakeGl != nullptr);
    gFakeGl->calls.emplace_back("delete:" + std::to_string(texture));
}

int main() {
    FakeGl fake;
    TestContext state;
    gFakeGl = &fake;
    const WlcGlesTextureObjectContext context{&state, setError, checkError};

    GLuint textures[3] = {99, 99, 99};
    const bool created = wlc_gles_texture_object_create_batch(
            context, 3, textures, 1, 2, 3, 4, "batch init failed");
    assert(created);
    assert(textures[0] == 1 && textures[1] == 2 && textures[2] == 3);
    assert(fake.createCount == 3);
    assert((state.checks == std::vector<std::string>{"batch init failed"}));

    wlc_gles_texture_object_delete_batch(textures, 3);
    assert(textures[0] == 0 && textures[1] == 0 && textures[2] == 0);
    assert(fake.calls[fake.calls.size() - 3] == "delete:1");
    assert(fake.calls[fake.calls.size() - 2] == "delete:2");
    assert(fake.calls[fake.calls.size() - 1] == "delete:3");

    fake.calls.clear();
    fake.createCount = 0;
    fake.nextId = 10;
    fake.failAt = 2;
    state.checks.clear();
    state.error.clear();
    textures[0] = textures[1] = textures[2] = 77;
    const bool partialFailure = wlc_gles_texture_object_create_batch(
            context, 3, textures, 1, 2, 3, 4, "must not run");
    assert(!partialFailure);
    assert(textures[0] == 0 && textures[1] == 0 && textures[2] == 0);
    assert(state.error == "glGenTextures failed during independent texture batch create");
    assert(state.checks.empty());
    assert(fake.calls.back() == "delete:10");

    fake.calls.clear();
    fake.createCount = 0;
    fake.nextId = 20;
    fake.failAt = 0;
    state.checks.clear();
    state.error.clear();
    state.checkResult = false;
    const bool glFailure = wlc_gles_texture_object_create_batch(
            context, 2, textures, 1, 2, 3, 4, nullptr);
    assert(!glFailure);
    assert(textures[0] == 0 && textures[1] == 0);
    assert(state.checks.size() == 1);
    assert(state.checks[0] == "Independent texture batch initialization failed");
    assert(state.error == "simulated GL error");
    assert(fake.calls[fake.calls.size() - 2] == "delete:20");
    assert(fake.calls[fake.calls.size() - 1] == "delete:21");

    state.checkResult = true;
    state.error.clear();
    fake.calls.clear();
    const bool invalidBatch = wlc_gles_texture_object_create_batch(
            context, 0, textures, 1, 2, 3, 4, "unused");
    assert(!invalidBatch);
    assert(state.error == "GLES texture-object adapter received an invalid batch");
    assert(fake.calls.empty());

    state.error.clear();
    const WlcGlesTextureObjectContext incomplete{&state, setError, nullptr};
    const bool missingContract = wlc_gles_texture_object_create_batch(
            incomplete, 1, textures, 1, 2, 3, 4, "unused");
    assert(!missingContract);
    assert(state.error == "GLES texture-object adapter has no GL error callback");
    assert(fake.calls.empty());

    wlc_gles_texture_object_delete(42);
    assert(fake.calls.back() == "delete:42");
    return 0;
}
