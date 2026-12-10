#include "wlc_effects_executor.h"

#include <cstdint>
#include <cstdio>

#define CHECK(condition) do { if (!(condition)) { std::fprintf(stderr, "stress smoke failure at line %d, iteration %u\\n", __LINE__, iteration); return __LINE__; } } while (0)

namespace {

struct Trace {
    uint32_t acquireCalls = 0;
    uint32_t releaseCalls = 0;
    uint32_t passCalls = 0;
    uint32_t restoreCalls = 0;
    uint32_t failAcquireAt = 0;
    uint32_t failPassAt = 0;
    uint64_t nextHandle = 100;
    bool sourceIsRenderTarget = false;
    bool originMismatch = false;
};

bool acquire(void* data, uint32_t width, uint32_t height, WlcEffectsTarget* out) {
    auto& t = *static_cast<Trace*>(data);
    ++t.acquireCalls;
    if (t.failAcquireAt == t.acquireCalls) return false;
    out->texture = t.nextHandle++;
    out->framebuffer = t.nextHandle++;
    out->width = width;
    out->height = height;
    return true;
}

void release(void* data, const WlcEffectsTarget&) {
    ++static_cast<Trace*>(data)->releaseCalls;
}

bool execute(void* data, const WlcEffectsPass&, uint64_t input,
             bool inputIsRenderTarget, const WlcEffectsTarget& output,
             const WlcEffectsTarget*, uint32_t auxiliaryCount) {
    auto& t = *static_cast<Trace*>(data);
    ++t.passCalls;
    const bool expectedOrigin = t.passCalls == 1
            ? t.sourceIsRenderTarget : true;
    if (input == 0 || output.texture == 0 || auxiliaryCount != 0
            || inputIsRenderTarget != expectedOrigin) {
        t.originMismatch = true;
        return false;
    }
    return t.failPassAt != t.passCalls;
}

bool restore(void* data, uint64_t framebuffer, int32_t width, int32_t height) {
    auto& t = *static_cast<Trace*>(data);
    ++t.restoreCalls;
    return framebuffer == 77 && width == 640 && height == 480;
}

}  // namespace

int main() {
    float parameters[WLC_EFFECTS_MAX_PASSES]{};
    WlcEffectsPass passes[WLC_EFFECTS_MAX_PASSES]{};
    for (uint32_t i = 0; i < WLC_EFFECTS_MAX_PASSES; ++i) {
        parameters[i] = static_cast<float>(i) * 0.125f;
        passes[i] = {"normal", 1, &parameters[i], 1, 0};
    }

    constexpr uint32_t kIterations = 10000;
    for (uint32_t iteration = 0; iteration < kIterations; ++iteration) {
        const uint32_t passCount = 1 + (iteration % WLC_EFFECTS_MAX_PASSES);
        Trace trace{};
        trace.sourceIsRenderTarget = (iteration % 2) != 0;

        // Periodically fail acquisition before drawing, and periodically fail
        // a pass after a varying amount of work has completed.
        if (iteration % 23 == 0 && passCount > 1) {
            const uint32_t availableScratch = passCount > 2 ? 2 : 1;
            trace.failAcquireAt = 1 + (iteration % availableScratch);
        }
        if (iteration % 17 == 0) trace.failPassAt = 1 + (iteration % passCount);

        WlcEffectsExecution execution{};
        execution.sourceTexture = 1;
        execution.sourceIsRenderTarget = trace.sourceIsRenderTarget;
        execution.width = 256;
        execution.height = 256;
        execution.passes = passes;
        execution.passCount = passCount;
        execution.output = {2, 3, 256, 256};
        execution.parentFramebuffer = 77;
        execution.parentViewportWidth = 640;
        execution.parentViewportHeight = 480;

        const WlcEffectsExecutorContext context{
            &trace, acquire, release, execute, restore
        };
        const WlcEffectsExecutionResult result = wlc_effects_execute(context, execution);

        CHECK(!trace.originMismatch);
        CHECK(trace.passCalls <= passCount);
        if (trace.failAcquireAt != 0) {
            CHECK(trace.releaseCalls + 1 == trace.acquireCalls);
            CHECK(result.status == WlcEffectsResult::TargetAcquisitionFailed);
            CHECK(result.outputTexture == 0 && result.completedPasses == 0);
            CHECK(trace.passCalls == 0 && trace.restoreCalls == 0);
        } else if (trace.failPassAt != 0) {
            CHECK(trace.acquireCalls == trace.releaseCalls);
            CHECK(result.status == WlcEffectsResult::PassExecutionFailed);
            CHECK(result.outputTexture == 0);
            CHECK(result.completedPasses + 1 == trace.failPassAt);
            CHECK(trace.restoreCalls == 1);
        } else {
            CHECK(trace.acquireCalls == trace.releaseCalls);
            CHECK(result.status == WlcEffectsResult::Success);
            CHECK(result.outputTexture == execution.output.texture);
            CHECK(result.completedPasses == passCount);
            CHECK(trace.restoreCalls == 1);
        }
    }

    return 0;
}
