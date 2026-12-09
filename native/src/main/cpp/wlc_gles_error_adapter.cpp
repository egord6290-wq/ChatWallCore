#include "wlc_gles_error_adapter.h"

#include <GLES2/gl2.h>

#include <cstdio>

bool wlc_gles_error_check(
        const WlcGlesErrorContext& context,
        const char* operation) {
    if (context.setError == nullptr || context.logError == nullptr) {
        if (context.setError != nullptr) {
            context.setError(context.userData,
                    "GLES error adapter has an incomplete reporting contract");
        }
        return false;
    }

    const GLenum error = glGetError();
    if (error == GL_NO_ERROR) return true;

    char message[192];
    std::snprintf(message, sizeof(message), "%s (OpenGL ES error 0x%04x)",
                  operation == nullptr ? "OpenGL ES operation failed" : operation,
                  static_cast<unsigned int>(error));
    context.setError(context.userData, message);
    context.logError(context.userData, message);

    while (glGetError() != GL_NO_ERROR) {
        // Drain all remaining flags so they cannot contaminate the next check.
    }
    return false;
}

void wlc_gles_error_clear() {
    while (glGetError() != GL_NO_ERROR) {
    }
}
