#include "wlc_effects_executor.h"

#include <cmath>

namespace {

bool validTarget(const WlcEffectsTarget& target, uint32_t width, uint32_t height) {
    return target.texture != 0 && target.framebuffer != 0
            && target.width == width && target.height == height;
}

void releaseTargets(const WlcEffectsExecutorContext& context,
                    const WlcEffectsTarget* targets, uint32_t count) noexcept {
    if (context.releaseTarget == nullptr) return;
    for (uint32_t i = count; i > 0; --i) {
        const WlcEffectsTarget& target = targets[i - 1];
        bool duplicate = false;
        for (uint32_t j = i; j < count; ++j) {
            if (targets[j].texture == target.texture
                    || targets[j].framebuffer == target.framebuffer) {
                duplicate = true;
                break;
            }
        }
        if (!duplicate && target.texture != 0 && target.framebuffer != 0) {
            context.releaseTarget(context.userData, target);
        }
    }
}

bool validPass(const WlcEffectsPass& pass) {
    if (pass.id == nullptr || pass.id[0] == '\0' || pass.revision == 0
            || pass.parameterCount > WLC_EFFECTS_MAX_PARAMETERS
            || (pass.parameterCount != 0 && pass.parameters == nullptr)
            || pass.auxiliaryTargetCount > WLC_EFFECTS_MAX_AUXILIARY_TARGETS
            || pass.customParameterCount > WLC_EFFECTS_MAX_PARAMETERS
            || (pass.customParameterCount != 0 && pass.customParameterValues == nullptr)
            || (pass.customShaderId == 0
                && (pass.customParameterCount != 0 || pass.customParameterValues != nullptr))) {
        return false;
    }
    for (uint32_t i = 0; i < pass.parameterCount; ++i) {
        if (!std::isfinite(pass.parameters[i])) return false;
    }
    return true;
}

}  // namespace

WlcEffectsExecutionResult wlc_effects_execute(
        const WlcEffectsExecutorContext& context,
        const WlcEffectsExecution& execution) noexcept {
    WlcEffectsExecutionResult result{};
    result.status = WlcEffectsResult::InvalidArguments;

    if (context.acquireTarget == nullptr || context.releaseTarget == nullptr
            || context.executePass == nullptr || context.restoreParentTarget == nullptr
            || execution.sourceTexture == 0 || execution.width == 0
            || execution.height == 0 || execution.passes == nullptr
            || execution.passCount == 0 || execution.passCount > WLC_EFFECTS_MAX_PASSES
            || !validTarget(execution.output, execution.width, execution.height)
            || execution.output.texture == execution.sourceTexture
            || execution.parentViewportWidth <= 0 || execution.parentViewportHeight <= 0) {
        return result;
    }

    for (uint32_t i = 0; i < execution.passCount; ++i) {
        if (!validPass(execution.passes[i])) {
            result.status = WlcEffectsResult::InvalidPass;
            return result;
        }
    }

    const uint32_t chainScratchCount = execution.passCount > 1
            ? (execution.passCount - 1 < 2 ? execution.passCount - 1 : 2) : 0;
    uint32_t auxiliaryScratchCount = 0;
    for (uint32_t i = 0; i < execution.passCount; ++i) {
        if (execution.passes[i].auxiliaryTargetCount > auxiliaryScratchCount) {
            auxiliaryScratchCount = execution.passes[i].auxiliaryTargetCount;
        }
    }
    const uint32_t scratchCount = chainScratchCount + auxiliaryScratchCount;
    WlcEffectsTarget scratch[3]{};
    uint32_t acquired = 0;
    for (; acquired < scratchCount; ++acquired) {
        if (!context.acquireTarget(context.userData, execution.width,
                                  execution.height, &scratch[acquired])) {
            result.status = WlcEffectsResult::TargetAcquisitionFailed;
            releaseTargets(context, scratch, acquired);
            return result;
        }
        const WlcEffectsTarget& target = scratch[acquired];
        if (!validTarget(target, execution.width, execution.height)
                || target.texture == execution.sourceTexture
                || target.texture == execution.output.texture
                || target.framebuffer == execution.output.framebuffer
                || (acquired > 0 && [&]() {
                for (uint32_t j = 0; j < acquired; ++j) {
                    if (target.texture == scratch[j].texture
                            || target.framebuffer == scratch[j].framebuffer) return true;
                }
                return false;
            }())) {
            // A successful acquire transfers ownership even if its dimensions
            // are malformed. Release it when its handles do not alias caller-
            // owned resources or an already acquired intermediate.
            if (target.texture != 0 && target.framebuffer != 0
                    && target.texture != execution.sourceTexture
                    && target.texture != execution.output.texture
                    && target.framebuffer != execution.output.framebuffer
                    && (acquired == 0 || [&]() {
                        for (uint32_t j = 0; j < acquired; ++j) {
                            if (target.texture == scratch[j].texture
                                    || target.framebuffer == scratch[j].framebuffer) return false;
                        }
                        return true;
                    }())) {
                ++acquired;
            }
            releaseTargets(context, scratch, acquired);
            result.status = WlcEffectsResult::InvalidAcquiredTarget;
            return result;
        }
    }

    bool executionStarted = false;
    uint64_t inputTexture = execution.sourceTexture;
    bool inputIsRenderTarget = execution.sourceIsRenderTarget;
    bool passesSucceeded = true;
    for (uint32_t i = 0; i < execution.passCount; ++i) {
        const WlcEffectsTarget& output = i + 1 == execution.passCount
                ? execution.output : scratch[i % 2];
        const WlcEffectsPass& pass = execution.passes[i];
        const WlcEffectsTarget* auxiliary = scratch + chainScratchCount;
        executionStarted = true;
        if (!context.executePass(context.userData, pass, inputTexture,
                                 inputIsRenderTarget, output, auxiliary,
                                 pass.auxiliaryTargetCount)) {
            result.status = WlcEffectsResult::PassExecutionFailed;
            passesSucceeded = false;
            break;
        }
        inputTexture = output.texture;
        inputIsRenderTarget = true;
        ++result.completedPasses;
    }

    bool restored = true;
    if (executionStarted) {
        restored = context.restoreParentTarget(context.userData,
                execution.parentFramebuffer, execution.parentViewportWidth,
                execution.parentViewportHeight);
    }
    releaseTargets(context, scratch, acquired);

    if (!restored) {
        result.status = WlcEffectsResult::ParentRestoreFailed;
        return result;
    }
    if (!passesSucceeded) return result;

    result.status = WlcEffectsResult::Success;
    result.outputTexture = execution.output.texture;
    return result;
}
