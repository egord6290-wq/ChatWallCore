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
    const bool contextLost = error == static_cast<GLenum>(0x0507);
    std::snprintf(message, sizeof(message),
                  contextLost ? "%s (GL_CONTEXT_LOST, OpenGL ES error 0x%04x)"
                              : "%s (OpenGL ES error 0x%04x)",
                  operation == nullptr ? "OpenGL ES operation failed" : operation,
                  static_cast<unsigned int>(error));
    context.setError(context.userData, message);
    context.logError(context.userData, message);
    if (contextLost) {
        if (context.markContextLost != nullptr) context.markContextLost(context.userData);
        return false;
    }

    for (;;) {
        const GLenum queuedError = glGetError();
        if (queuedError == GL_NO_ERROR) break;
        if (queuedError == static_cast<GLenum>(0x0507)) {
            const char* lostMessage = "OpenGL ES error queue reported GL_CONTEXT_LOST";
            context.setError(context.userData, lostMessage);
            context.logError(context.userData, lostMessage);
            if (context.markContextLost != nullptr) context.markContextLost(context.userData);
            break;
        }
    }
    return false;
}

bool wlc_gles_error_clear(const WlcGlesErrorContext& context) {
    for (;;) {
        const GLenum error = glGetError();
        if (error == GL_NO_ERROR) return true;
        if (error == static_cast<GLenum>(0x0507)) {
            const char* message = "OpenGL ES error queue reported GL_CONTEXT_LOST";
            if (context.setError != nullptr) context.setError(context.userData, message);
            if (context.logError != nullptr) context.logError(context.userData, message);
            if (context.markContextLost != nullptr) context.markContextLost(context.userData);
            return false;
        }
    }
}
