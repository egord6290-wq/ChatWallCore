#include "wlc_gles_framebuffer.h"
#include "wlc_gles_pass_state_adapter.h"
#include "wlc_gles_state.h"

#include <cassert>
#include <string>
#include <vector>

namespace {

std::vector<std::string> glCalls;

struct TestContext {
    std::vector<std::string> checks;
    std::string error;
    bool checkResult = true;
};

void setError(void* userData, const char* message) {
    static_cast<TestContext*>(userData)->error = message == nullptr ? "" : message;
}

bool checkError(void* userData, const char* operation) {
    auto* context = static_cast<TestContext*>(userData);
    context->checks.emplace_back(operation == nullptr ? "" : operation);
    return context->checkResult;
}

std::string viewportCall(GLint x, GLint y, GLsizei width, GLsizei height) {
    return "viewport:" + std::to_string(x) + "," + std::to_string(y) + ","
            + std::to_string(width) + "," + std::to_string(height);
}

}  // namespace

extern "C" void wlc_gles_framebuffer_bind(GLuint framebuffer) {
    glCalls.emplace_back("framebuffer:" + std::to_string(framebuffer));
}

void wlc_gles_viewport(GLint x, GLint y, GLsizei width, GLsizei height) {
    glCalls.push_back(viewportCall(x, y, width, height));
}

void wlc_gles_disable(GLenum capability) {
    glCalls.emplace_back("disable:" + std::to_string(capability));
}

void wlc_gles_clear_color(GLfloat, GLfloat, GLfloat, GLfloat) {
    glCalls.emplace_back("clear-color");
}

void wlc_gles_clear(GLbitfield mask) {
    glCalls.emplace_back("clear:" + std::to_string(mask));
}

int main() {
    TestContext state;
    const WlcGlesPassStateContext context{&state, setError, checkError};

    const bool began = wlc_gles_pass_state_begin_target(context, 0, 320, 640,
            0.1f, 0.2f, 0.3f, 1.0f, "frame begin failed");
    assert(began);
    assert((glCalls == std::vector<std::string>{
            "framebuffer:0", viewportCall(0, 0, 320, 640),
            "disable:" + std::to_string(GL_BLEND), "clear-color",
            "clear:" + std::to_string(GL_COLOR_BUFFER_BIT)}));
    assert((state.checks == std::vector<std::string>{"frame begin failed"}));

    glCalls.clear();
    state.checks.clear();
    const bool restored = wlc_gles_pass_state_restore_target(context, 17, 96, 64,
            true, "target restore failed");
    assert(restored);
    assert((glCalls == std::vector<std::string>{
            "framebuffer:17", viewportCall(0, 0, 96, 64),
            "disable:" + std::to_string(GL_BLEND)}));
    assert((state.checks == std::vector<std::string>{"target restore failed"}));

    glCalls.clear();
    state.checks.clear();
    const bool restoredWithoutBlendReset = wlc_gles_pass_state_restore_target(
            context, 0, 320, 640, false, "default restore failed");
    assert(restoredWithoutBlendReset);
    assert((glCalls == std::vector<std::string>{
            "framebuffer:0", viewportCall(0, 0, 320, 640)}));
    assert((state.checks == std::vector<std::string>{"default restore failed"}));

    glCalls.clear();
    state.checks.clear();
    state.error.clear();
    const bool invalidDimensions = wlc_gles_pass_state_begin_target(context, 0,
            0, 640, 0.0f, 0.0f, 0.0f, 1.0f, "must not run");
    assert(!invalidDimensions);
    assert(glCalls.empty());
    assert(state.checks.empty());
    assert(state.error == "GLES pass-state adapter received invalid target dimensions");

    glCalls.clear();
    state.checks.clear();
    state.checkResult = false;
    const bool rejectedGlState = wlc_gles_pass_state_restore_target(context, 0,
            320, 640, true, "injected GL failure");
    assert(!rejectedGlState);
    assert(state.checks.size() == 1 && state.checks[0] == "injected GL failure");
    return 0;
}
