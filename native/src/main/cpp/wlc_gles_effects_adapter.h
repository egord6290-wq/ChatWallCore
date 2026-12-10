#pragma once

#include "wlc_effects_executor.h"
#include "wlc_gles_texture_pipeline_adapter.h"
#include "wlc_gles_blur_adapter.h"

#include <cstdint>

struct WlcGlesEffectsContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    bool (*checkError)(void* userData, const char* operation) = nullptr;
    WlcGlesShaderManager* shaderManager = nullptr;
    WlcGlesTexturePipeline* texturePipeline = nullptr;
    WlcGlesBlurState* blurState = nullptr;
    void* targetUserData = nullptr;
    bool (*acquireTarget)(void* userData, uint32_t width, uint32_t height,
                          WlcEffectsTarget* output) = nullptr;
    void (*releaseTarget)(void* userData, const WlcEffectsTarget& target) = nullptr;
    WlcCustomShaderRegistry* customShaderRegistry = nullptr;
};

// Executes the bounded linear Effects chain using the session's standard
// manager-backed textured-quad pipeline, Shader Manager blur program, and the
// existing render-target adapter. Built-ins: "normal", "tint", "gaussian_blur";
// registered custom fragment shaders use the session registry and strict reflection.
WlcEffectsExecutionResult wlc_gles_effects_execute(
        const WlcGlesEffectsContext& context,
        const WlcEffectsExecution& execution) noexcept;
