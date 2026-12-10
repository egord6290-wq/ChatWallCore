#pragma once

#include "wlc_custom_shader_registry.h"

#include <cstdint>

constexpr uint32_t WLC_EFFECTS_MAX_PASSES = 8;
constexpr uint32_t WLC_EFFECTS_MAX_PARAMETERS = 16;
constexpr uint32_t WLC_EFFECTS_MAX_AUXILIARY_TARGETS = 1;

struct WlcEffectsTarget {
    uint64_t texture = 0;
    uint64_t framebuffer = 0;
    uint32_t width = 0;
    uint32_t height = 0;
};

struct WlcEffectsPass {
    const char* id = nullptr;
    uint32_t revision = 0;
    const float* parameters = nullptr;
    uint32_t parameterCount = 0;
    uint32_t auxiliaryTargetCount = 0;

    // Internal GLES custom-shader execution payload. Zero ID preserves built-ins.
    WlcCustomShaderId customShaderId = 0;
    const WlcCustomShaderParameterValue* customParameterValues = nullptr;
    uint32_t customParameterCount = 0;
};

struct WlcEffectsExecutorContext {
    void* userData = nullptr;
    bool (*acquireTarget)(void* userData, uint32_t width, uint32_t height,
                          WlcEffectsTarget* output) = nullptr;
    void (*releaseTarget)(void* userData, const WlcEffectsTarget& target) = nullptr;
    bool (*executePass)(void* userData, const WlcEffectsPass& pass,
                        uint64_t inputTexture, bool inputIsRenderTarget,
                        const WlcEffectsTarget& output,
                        const WlcEffectsTarget* auxiliaryTargets,
                        uint32_t auxiliaryTargetCount) = nullptr;
    bool (*restoreParentTarget)(void* userData, uint64_t framebuffer,
                                int32_t viewportWidth, int32_t viewportHeight) = nullptr;
};

enum class WlcEffectsResult : uint8_t {
    Success = 0,
    InvalidArguments,
    InvalidPass,
    TargetAcquisitionFailed,
    InvalidAcquiredTarget,
    PassExecutionFailed,
    ParentRestoreFailed
};

struct WlcEffectsExecution {
    uint64_t sourceTexture = 0;
    // Texture origin is neutral resource metadata, not a GLES handle detail.
    bool sourceIsRenderTarget = false;
    uint32_t width = 0;
    uint32_t height = 0;
    const WlcEffectsPass* passes = nullptr;
    uint32_t passCount = 0;
    WlcEffectsTarget output{};
    uint64_t parentFramebuffer = 0;
    int32_t parentViewportWidth = 0;
    int32_t parentViewportHeight = 0;
};

struct WlcEffectsExecutionResult {
    WlcEffectsResult status = WlcEffectsResult::InvalidArguments;
    uint64_t outputTexture = 0;
    uint32_t completedPasses = 0;
};

// Executes a bounded linear chain. Intermediate targets are acquired before
// the first draw, alternated in ping-pong order, and released on every exit.
// The caller owns source/output targets and the parent framebuffer.
WlcEffectsExecutionResult wlc_effects_execute(
        const WlcEffectsExecutorContext& context,
        const WlcEffectsExecution& execution) noexcept;
