#pragma once

// Concrete GLES error-queue access is isolated here. The core supplies
// application-owned error and logging callbacks without exposing GL state.
struct WlcGlesErrorContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    void (*logError)(void* userData, const char* message) = nullptr;
};

bool wlc_gles_error_check(
        const WlcGlesErrorContext& context,
        const char* operation);

// Drains stale GLES errors before a separately checked command sequence.
void wlc_gles_error_clear();
