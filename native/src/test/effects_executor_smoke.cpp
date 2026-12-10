#include "wlc_effects_executor.h"

#include <cmath>
#include <cstdint>
#include <limits>
#include <vector>

#define CHECK(condition) do { if (!(condition)) return __LINE__; } while (0)

namespace {

struct Trace {
    uint32_t acquireCalls = 0;
    uint32_t releaseCalls = 0;
    uint32_t passCalls = 0;
    uint32_t restoreCalls = 0;
    uint32_t failAcquireAt = 0;
    uint32_t wrongTargetDimensionsAt = 0;
    uint32_t failPassAt = 0;
    bool failRestore = false;
    uint64_t nextHandle = 10;
    std::vector<uint64_t> inputs;
    std::vector<bool> inputOrigins;
    std::vector<uint64_t> outputs;
    std::vector<uint64_t> framebuffers;
    std::vector<const char*> passIds;
    std::vector<uint64_t> auxiliaryTextures;
};

bool acquire(void* data, uint32_t width, uint32_t height, WlcEffectsTarget* out) {
    auto& t = *static_cast<Trace*>(data);
    ++t.acquireCalls;
    if (t.failAcquireAt == t.acquireCalls) return false;
    out->texture = t.nextHandle++;
    out->framebuffer = t.nextHandle++;
    out->width = width;
    out->height = t.wrongTargetDimensionsAt == t.acquireCalls ? height - 1 : height;
    return true;
}
void release(void* data, const WlcEffectsTarget&) {
    ++static_cast<Trace*>(data)->releaseCalls;
}
bool execute(void* data, const WlcEffectsPass& pass, uint64_t input,
             bool inputIsRenderTarget, const WlcEffectsTarget& output,
             const WlcEffectsTarget* auxiliaryTargets, uint32_t auxiliaryTargetCount) {
    auto& t = *static_cast<Trace*>(data);
    ++t.passCalls;
    t.inputs.push_back(input);
    t.inputOrigins.push_back(inputIsRenderTarget);
    t.outputs.push_back(output.texture);
    t.framebuffers.push_back(output.framebuffer);
    t.passIds.push_back(pass.id);
    if (pass.auxiliaryTargetCount > auxiliaryTargetCount
            || (pass.auxiliaryTargetCount != 0 && auxiliaryTargets == nullptr)) return false;
    if (pass.auxiliaryTargetCount != 0) {
        t.auxiliaryTextures.push_back(auxiliaryTargets[0].texture);
    }
    return t.failPassAt != t.passCalls;
}
bool restore(void* data, uint64_t framebuffer, int32_t width, int32_t height) {
    auto& t = *static_cast<Trace*>(data);
    ++t.restoreCalls;
    return framebuffer == 77 && width == 640 && height == 480 && !t.failRestore;
}

WlcEffectsExecution makeExecution(const WlcEffectsPass* passes, uint32_t count) {
    WlcEffectsExecution e{};
    e.sourceTexture = 1;
    e.width = 256;
    e.height = 256;
    e.passes = passes;
    e.passCount = count;
    e.output = {2, 3, 256, 256};
    e.parentFramebuffer = 77;
    e.parentViewportWidth = 640;
    e.parentViewportHeight = 480;
    return e;
}

WlcEffectsExecutorContext makeContext(Trace* t) {
    return {t, acquire, release, execute, restore};
}

}  // namespace

int main() {
    const WlcEffectsPass passes[] = {
        {"normal", 1, nullptr, 0},
        {"tint", 1, nullptr, 0},
        {"gaussian_blur", 1, nullptr, 0, 1}
    };

    // Three passes reserve two chain targets plus one auxiliary target for Blur.
    Trace success{};
    auto result = wlc_effects_execute(makeContext(&success), makeExecution(passes, 3));
    CHECK(result.status == WlcEffectsResult::Success);
    CHECK(result.outputTexture == 2 && result.completedPasses == 3);
    CHECK(success.acquireCalls == 3 && success.releaseCalls == 3);
    CHECK(success.passCalls == 3 && success.restoreCalls == 1);
    CHECK(success.inputs[0] == 1);
    CHECK(!success.inputOrigins[0] && success.inputOrigins[1]
            && success.inputOrigins[2]);
    CHECK(success.inputs[1] == success.outputs[0]);
    CHECK(success.inputs[2] == success.outputs[1]);
    CHECK(success.outputs[0] != success.outputs[1]);
    CHECK(success.outputs[2] == 2);
    CHECK(success.auxiliaryTextures.size() == 1);
    CHECK(success.auxiliaryTextures[0] != success.outputs[0]
            && success.auxiliaryTextures[0] != success.outputs[1]
            && success.auxiliaryTextures[0] != success.outputs[2]);

    // One pass needs no scratch allocation.
    Trace one{};
    result = wlc_effects_execute(makeContext(&one), makeExecution(passes, 1));
    CHECK(result.status == WlcEffectsResult::Success);
    CHECK(one.acquireCalls == 0 && one.releaseCalls == 0);
    CHECK(one.passCalls == 1 && one.restoreCalls == 1);
    CHECK(!one.inputOrigins[0]);

    Trace renderTargetSource{};
    auto renderTargetExecution = makeExecution(passes, 2);
    renderTargetExecution.sourceIsRenderTarget = true;
    result = wlc_effects_execute(makeContext(&renderTargetSource), renderTargetExecution);
    CHECK(result.status == WlcEffectsResult::Success);
    CHECK(renderTargetSource.inputOrigins.size() == 2
            && renderTargetSource.inputOrigins[0]
            && renderTargetSource.inputOrigins[1]);

    // Resource admission is transactional: no pass begins if the auxiliary
    // blur target cannot be acquired; both chain intermediates are released.
    Trace admission{};
    admission.failAcquireAt = 3;
    result = wlc_effects_execute(makeContext(&admission), makeExecution(passes, 3));
    CHECK(result.status == WlcEffectsResult::TargetAcquisitionFailed);
    CHECK(result.outputTexture == 0 && result.completedPasses == 0);
    CHECK(admission.passCalls == 0 && admission.restoreCalls == 0);
    CHECK(admission.releaseCalls == 2);

    // A malformed but successfully acquired target is rejected and released
    // before any draw begins.
    Trace malformedTarget{};
    malformedTarget.wrongTargetDimensionsAt = 1;
    result = wlc_effects_execute(makeContext(&malformedTarget),
                                 makeExecution(passes, 2));
    CHECK(result.status == WlcEffectsResult::InvalidAcquiredTarget);
    CHECK(result.outputTexture == 0 && malformedTarget.passCalls == 0);
    CHECK(malformedTarget.releaseCalls == 1 && malformedTarget.restoreCalls == 0);

    // A pass failure restores the parent and releases every intermediate.
    Trace passFailure{};
    passFailure.failPassAt = 2;
    result = wlc_effects_execute(makeContext(&passFailure), makeExecution(passes, 3));
    CHECK(result.status == WlcEffectsResult::PassExecutionFailed);
    CHECK(result.outputTexture == 0 && result.completedPasses == 1);
    CHECK(passFailure.restoreCalls == 1 && passFailure.releaseCalls == 3);

    // Restoration failure prevents publishing the output.
    Trace restoreFailure{};
    restoreFailure.failRestore = true;
    result = wlc_effects_execute(makeContext(&restoreFailure), makeExecution(passes, 3));
    CHECK(result.status == WlcEffectsResult::ParentRestoreFailed);
    CHECK(result.outputTexture == 0 && restoreFailure.releaseCalls == 3);

    // Invalid pass metadata and non-finite parameters are rejected before
    // acquiring resources or issuing a draw.
    const float badParameter[] = {std::numeric_limits<float>::infinity()};
    const WlcEffectsPass invalid[] = {{"bad", 1, badParameter, 1}};
    Trace invalidTrace{};
    result = wlc_effects_execute(makeContext(&invalidTrace),
                                 makeExecution(invalid, 1));
    CHECK(result.status == WlcEffectsResult::InvalidPass);
    CHECK(invalidTrace.acquireCalls == 0 && invalidTrace.passCalls == 0);

    const WlcEffectsPass tooManyAuxiliary[] = {{"bad_aux", 1, nullptr, 0, 2}};
    Trace auxiliaryInvalid{};
    result = wlc_effects_execute(makeContext(&auxiliaryInvalid),
                                 makeExecution(tooManyAuxiliary, 1));
    CHECK(result.status == WlcEffectsResult::InvalidPass);
    CHECK(auxiliaryInvalid.acquireCalls == 0 && auxiliaryInvalid.passCalls == 0);

    WlcEffectsExecution invalidExecution = makeExecution(passes, 0);
    result = wlc_effects_execute(makeContext(&invalidTrace), invalidExecution);
    CHECK(result.status == WlcEffectsResult::InvalidArguments);
    return 0;
}
