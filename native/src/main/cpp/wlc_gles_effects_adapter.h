#pragma once

#include "wlc_effects_executor.h"
#include "wlc_gles_render_target_adapter.h"
#include "wlc_gles_texture_pipeline_adapter.h"

#include <cstdint>

struct WlcGlesEffectsContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    bool (*checkError)(void* userData, const char* operation) = nullptr;
    WlcGlesShaderManager* shaderManager = nullptr;
    WlcGlesTexturePipeline* texturePipeline = nullptr;
};

// Executes the bounded linear Effects chain using the session's standard
// manager-backed textured-quad pipeline and the existing render-target adapter.
// Initial built-ins: "normal" and "tint". Gaussian Blur is added only after its
// destination-preserving pass contract is available.
WlcEffectsExecutionResult wlc_gles_effects_execute(
        const WlcGlesEffectsContext& context,
        const WlcEffectsExecution& execution) noexcept;
