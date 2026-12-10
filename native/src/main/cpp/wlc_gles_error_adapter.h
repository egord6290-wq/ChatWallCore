#pragma once

// Concrete GLES error-queue access is isolated here. The core supplies
// application-owned error and logging callbacks without exposing GL state.
struct WlcGlesErrorContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    void (*logError)(void* userData, const char* message) = nullptr;
    void (*markContextLost)(void* userData) = nullptr;
};

bool wlc_gles_error_check(
        const WlcGlesErrorContext& context,
        const char* operation);

// Drains stale GLES errors; returns false and marks the session on context loss.
bool wlc_gles_error_clear(const WlcGlesErrorContext& context);
