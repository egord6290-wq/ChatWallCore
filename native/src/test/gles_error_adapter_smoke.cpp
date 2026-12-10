#include "wlc_gles_error_adapter.h"

#include <GLES2/gl2.h>

#ifdef NDEBUG
#undef NDEBUG
#endif
#include <cassert>
#include <cstring>

namespace {
GLenum errors[8] = {};
unsigned int errorCount = 0;
unsigned int errorIndex = 0;
char lastError[192] = {};
char lastLog[192] = {};
unsigned int contextLostCalls = 0;

void setError(void*, const char* message) {
    std::strncpy(lastError, message == nullptr ? "" : message, sizeof(lastError) - 1);
}
void logError(void*, const char* message) {
    std::strncpy(lastLog, message == nullptr ? "" : message, sizeof(lastLog) - 1);
}
void markContextLost(void*) { ++contextLostCalls; }
void reset() {
    errorCount = 0;
    errorIndex = 0;
    std::memset(errors, 0, sizeof(errors));
    std::memset(lastError, 0, sizeof(lastError));
    std::memset(lastLog, 0, sizeof(lastLog));
    contextLostCalls = 0;
}
void push(GLenum error) { errors[errorCount++] = error; }
}

extern "C" GLenum glGetError(void) {
    return errorIndex < errorCount ? errors[errorIndex++] : GL_NO_ERROR;
}

int main() {
    const WlcGlesErrorContext context{nullptr, setError, logError, markContextLost};

    reset();
    assert(wlc_gles_error_check(context, "clean check"));
    assert(errorIndex == 0);
    assert(lastError[0] == '\0');

    reset();
    push(0x0502);
    push(0x0505);
    assert(!wlc_gles_error_check(context, "texture upload failed"));
    assert(std::strstr(lastError, "texture upload failed") != nullptr);
    assert(std::strstr(lastError, "0x0502") != nullptr);
    assert(std::strcmp(lastError, lastLog) == 0);
    assert(errorIndex == errorCount);

    reset();
    push(0x0500);
    push(0x0501);
    assert(wlc_gles_error_clear(context));
    assert(errorIndex == errorCount);

    reset();
    push(0x0507); // GL_CONTEXT_LOST: stop querying the invalid context immediately.
    push(0x0507);
    assert(!wlc_gles_error_check(context, "context lost check"));
    assert(contextLostCalls == 1);
    assert(errorIndex == 1);
    assert(std::strstr(lastError, "GL_CONTEXT_LOST") != nullptr);

    reset();
    push(0x0507);
    assert(!wlc_gles_error_clear(context));
    assert(contextLostCalls == 1);
    assert(errorIndex == 1);

    reset();
    push(0x0502);
    push(0x0507); // Context loss while draining secondary errors must also be terminal.
    assert(!wlc_gles_error_check(context, "secondary error check"));
    assert(contextLostCalls == 1);
    assert(errorIndex == 2);
    assert(std::strstr(lastError, "GL_CONTEXT_LOST") != nullptr);

    reset();
    push(0x0502);
    const WlcGlesErrorContext incomplete{nullptr, setError, nullptr};
    assert(!wlc_gles_error_check(incomplete, "must reject"));
    assert(std::strstr(lastError, "incomplete reporting contract") != nullptr);
    assert(errorIndex == 0);
    return 0;
}
