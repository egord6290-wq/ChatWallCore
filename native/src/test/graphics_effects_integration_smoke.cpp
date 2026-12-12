#include "wlc_graphics.h"
#include "wlc_graphics_internal.h"
#include "wlc_renderer_backend.h"
#include "wlc_effects_executor.h"

#include <cstdint>
#include <cstdio>
#include <new>
#include <string>
#include <vector>

#define CHECK(condition) do { if (!(condition)) { std::fprintf(stderr, "CHECK failed at %d: %s\n", __LINE__, #condition); return __LINE__; } } while (0)

namespace {

struct Trace {
    bool failMakeCurrent = false;
    uint32_t renderTargetCreates = 0;
    uint32_t renderTargetDestroys = 0;
    uint32_t effectsCalls = 0;
    uint32_t passCalls = 0;
    uint32_t restoreCalls = 0;
    uint32_t failPassAt = 0;
    uint64_t nextHandle = 1;
    std::vector<std::string> passIds;
    std::vector<uint64_t> inputs;
    std::vector<bool> inputOrigins;
    std::vector<uint64_t> outputs;
    std::vector<uint64_t> auxiliary;
};

bool platformMakeCurrent(void* context) {
    return context != nullptr && !static_cast<Trace*>(context)->failMakeCurrent;
}
bool platformSwapBuffers(void*) { return true; }
int32_t platformWidth(void*) { return 800; }
int32_t platformHeight(void*) { return 600; }
uint32_t platformTakeError(void*, uint32_t* failureKind) {
    if (failureKind) *failureKind = WLC_GRAPHICS_PLATFORM_FAILURE_NONE;
    return 0;
}
void platformDestroy(void*) {}
void ignoreLog(const char*) {}

class FakeRendererBackend final : public WlcRendererBackend {
public:
    explicit FakeRendererBackend(Trace* trace) : trace_(trace) {}
    bool initialize(const WlcRendererBackendContext&) override { return trace_ != nullptr; }
    void shutdown() noexcept override {}
    bool supportsPixelFormat(WlcPixelFormat) const noexcept override { return true; }

    bool createTextures(uint32_t count, WlcBackendTextureHandle* output,
                        const WlcTextureSampling&) override {
        if (!trace_ || !output || count == 0) return false;
        for (uint32_t i = 0; i < count; ++i) output[i] = trace_->nextHandle++;
        return true;
    }
    bool destroyTextures(const WlcBackendTextureHandle*, uint32_t count) override {
        return trace_ != nullptr && count != 0;
    }
    bool uploadTexture(WlcBackendTextureHandle, const uint8_t* pixels,
                       uint32_t, uint32_t, WlcPixelFormat, bool, double* uploadMs) override {
        if (!trace_ || !pixels) return false;
        if (uploadMs) *uploadMs = 0.0;
        return true;
    }
    bool setTextureSampling(WlcBackendTextureHandle,
                            const WlcTextureSampling&) override { return true; }
    bool drawTexture(WlcBackendTextureHandle, const WlcTextureSampling&,
                     int32_t, int32_t) override { return true; }
    bool uploadPreviewRgba(const uint8_t*, uint32_t, uint32_t, bool) override { return true; }
    bool drawPreview(int32_t, int32_t) override { return true; }

    bool createRenderTarget(uint32_t, uint32_t, WlcRendererTarget* output) override {
        if (!trace_ || !output) return false;
        ++trace_->renderTargetCreates;
        output->texture = trace_->nextHandle++;
        output->framebuffer = trace_->nextHandle++;
        return true;
    }
    bool destroyRenderTarget(const WlcRendererTarget&) override {
        if (!trace_) return false;
        ++trace_->renderTargetDestroys;
        return true;
    }
    bool beginRenderTarget(WlcBackendFramebufferHandle, uint32_t, uint32_t,
                           float, float, float, float) override { return true; }
    bool restoreRenderTarget(WlcBackendFramebufferHandle, int32_t, int32_t) override { return true; }
    bool clearSurface(int32_t, int32_t, float, float, float, float) override { return true; }
    bool beginFrame(int32_t, int32_t, float, float, float, float) override { return true; }
    void preparePresent() noexcept override {}
    void finishPresent() noexcept override {}
    bool prepareBlur() override { return true; }
    void releaseBlurResources() noexcept override {}
    bool prepareBlurScratch(uint32_t, uint32_t) override { return true; }
    bool blurTexture(WlcBackendTextureHandle, uint32_t, uint32_t, int32_t,
                     int32_t, int32_t, WlcRendererBlurTimings*) override { return true; }
    bool drawCompositorPacket(const WlcCompositorDrawPacket&,
                              const WlcCompositorDrawResources&) override { return true; }

    WlcEffectsExecutionResult executeEffects(
            WlcBackendTextureHandle sourceTexture, uint32_t width, uint32_t height,
            bool sourceIsRenderTarget, const WlcEffectsPass* passes, uint32_t passCount,
            void* targetUserData,
            bool (*acquireTarget)(void*, uint32_t, uint32_t, WlcEffectsTarget*),
            void (*releaseTarget)(void*, const WlcEffectsTarget&),
            const WlcRendererTarget& output,
            WlcBackendFramebufferHandle parentFramebuffer,
            int32_t parentViewportWidth, int32_t parentViewportHeight) override {
        ++trace_->effectsCalls;
        Invocation invocation{this, targetUserData, acquireTarget, releaseTarget};
        WlcEffectsExecutorContext context{
            &invocation, acquire, release, execute, restore
        };
        WlcEffectsExecution execution{};
        execution.sourceTexture = sourceTexture;
        execution.sourceIsRenderTarget = sourceIsRenderTarget;
        execution.width = width;
        execution.height = height;
        execution.passes = passes;
        execution.passCount = passCount;
        execution.output = {output.texture, output.framebuffer, width, height};
        execution.parentFramebuffer = parentFramebuffer;
        execution.parentViewportWidth = parentViewportWidth;
        execution.parentViewportHeight = parentViewportHeight;
        return wlc_effects_execute(context, execution);
    }

private:
    struct Invocation {
        FakeRendererBackend* renderer;
        void* targetUserData;
        bool (*acquireTarget)(void*, uint32_t, uint32_t, WlcEffectsTarget*);
        void (*releaseTarget)(void*, const WlcEffectsTarget&);
    };
    static bool acquire(void* data, uint32_t width, uint32_t height,
                        WlcEffectsTarget* output) {
        auto* call = static_cast<Invocation*>(data);
        return call->acquireTarget(call->targetUserData, width, height, output);
    }
    static void release(void* data, const WlcEffectsTarget& target) {
        auto* call = static_cast<Invocation*>(data);
        call->releaseTarget(call->targetUserData, target);
    }
    static bool execute(void* data, const WlcEffectsPass& pass, uint64_t input,
                        bool inputIsRenderTarget, const WlcEffectsTarget& output,
                        const WlcEffectsTarget* auxiliary, uint32_t auxiliaryCount) {
        auto* call = static_cast<Invocation*>(data);
        Trace& trace = *call->renderer->trace_;
        ++trace.passCalls;
        trace.passIds.emplace_back(pass.id);
        trace.inputs.push_back(input);
        trace.inputOrigins.push_back(inputIsRenderTarget);
        trace.outputs.push_back(output.texture);
        if (pass.auxiliaryTargetCount > auxiliaryCount
                || (pass.auxiliaryTargetCount != 0 && auxiliary == nullptr)) return false;
        if (pass.auxiliaryTargetCount != 0) {
            trace.auxiliary.push_back(auxiliary[0].texture);
        }
        return trace.failPassAt != trace.passCalls;
    }
    static bool restore(void* data, uint64_t framebuffer, int32_t width, int32_t height) {
        auto* call = static_cast<Invocation*>(data);
        ++call->renderer->trace_->restoreCalls;
        return framebuffer == 0 && width == 800 && height == 600;
    }

    Trace* trace_;
};

Trace* gTrace = nullptr;
WlcRendererBackend* rendererFactory() noexcept {
    return gTrace == nullptr ? nullptr : new (std::nothrow) FakeRendererBackend(gTrace);
}
WlcSessionId attach(Trace* trace) {
    gTrace = trace;
    WlcGraphicsPlatform platform{trace, platformMakeCurrent, platformSwapBuffers,
            platformWidth, platformHeight, platformTakeError, platformDestroy, nullptr};
    return wlc_graphics_internal_attach_platform(&platform, rendererFactory);
}
bool upload(WlcSessionId session, WlcTextureId texture, uint32_t width, uint32_t height) {
    static const uint8_t pixel[4] = {20, 90, 180, 255};
    return wlc_graphics_texture_upload(session, texture, pixel, width, height);
}
std::string textureStats(WlcSessionId session, WlcTextureId texture) {
    char output[512] = {};
    if (!wlc_graphics_internal_texture_stats(session, texture, output, sizeof(output))) return {};
    return output;
}

}  // namespace

int main() {
    wlc_graphics_internal_set_logger(ignoreLog);
    Trace trace;
    const WlcSessionId session = attach(&trace);
    CHECK(session != 0);
    const WlcTextureId source = wlc_graphics_texture_create(session);
    const WlcTextureId output = wlc_graphics_render_target_create(session, 16, 16);
    CHECK(source != 0 && output != 0 && upload(session, source, 16, 16));

    const int32_t types[] = {0, 1, 2};
    const float parameters[] = {
        0, 0, 0, 0,
        0.5f, 0.75f, 1.0f, 1.0f,
        16.0f, 0, 0, 0
    };
    CHECK(wlc_graphics_internal_execute_effects(session, source, output,
            types, parameters, 3));
    CHECK(trace.effectsCalls == 1 && trace.passCalls == 3 && trace.restoreCalls == 1);
    CHECK(trace.passIds[0] == "normal" && trace.passIds[1] == "tint"
            && trace.passIds[2] == "gaussian_blur");
    CHECK(trace.inputs[0] != 0 && trace.inputs[1] == trace.outputs[0]
            && trace.inputs[2] == trace.outputs[1]);
    CHECK(trace.inputOrigins.size() == 3 && !trace.inputOrigins[0]
            && trace.inputOrigins[1] && trace.inputOrigins[2]);
    CHECK(trace.auxiliary.size() == 1);
    CHECK(trace.auxiliary[0] != trace.outputs[0]
            && trace.auxiliary[0] != trace.outputs[1]
            && trace.auxiliary[0] != trace.outputs[2]);
    CHECK(textureStats(session, output).find("updates=1") != std::string::npos);
    CHECK(textureStats(session, output).find("rt_pool_count=3") != std::string::npos);

    // Exact-size intermediates are reused from ResourceManager's pool.
    const uint32_t createsBeforeReuse = trace.renderTargetCreates;
    CHECK(wlc_graphics_internal_execute_effects(session, source, output,
            types, parameters, 3));
    CHECK(trace.renderTargetCreates == createsBeforeReuse);
    CHECK(textureStats(session, output).find("rt_reuses=3") != std::string::npos);
    CHECK(textureStats(session, output).find("updates=2") != std::string::npos);

    // Invalid built-ins, mismatched dimensions, and active frames are rejected before renderer execution.
    const int32_t invalidType[] = {9};
    CHECK(!wlc_graphics_internal_execute_effects(session, source, output,
            invalidType, parameters, 1));
    const WlcTextureId wrongSize = wlc_graphics_render_target_create(session, 8, 8);
    CHECK(wrongSize != 0);
    const int32_t normalType[] = {0};
    const float normalParams[] = {0, 0, 0, 0};
    CHECK(!wlc_graphics_internal_execute_effects(session, source, wrongSize,
            normalType, normalParams, 1));
    CHECK(wlc_graphics_frame_begin(session, 0, 0, 0, 1));
    CHECK(!wlc_graphics_internal_execute_effects(session, source, output,
            normalType, normalParams, 1));
    CHECK(wlc_graphics_frame_end(session));
    CHECK(trace.effectsCalls == 2);

    // A pass failure restores the parent and returns all scratch targets to the pool.
    trace.failPassAt = trace.passCalls + 2;
    CHECK(!wlc_graphics_internal_execute_effects(session, source, output,
            types, parameters, 3));
    CHECK(trace.restoreCalls == 3);
    CHECK(textureStats(session, output).find("updates=2") != std::string::npos);
    trace.failPassAt = 0;

    CHECK(wlc_graphics_texture_delete(session, wrongSize));
    CHECK(wlc_graphics_texture_delete(session, output));
    CHECK(wlc_graphics_texture_delete(session, source));
    CHECK(wlc_graphics_internal_detach_platform(session));
    CHECK(wlc_graphics_active_session_count() == 0);

    // Auxiliary target admission is transactional and remains inside the 128 MiB budget.
    Trace budgetTrace;
    const WlcSessionId budgetSession = attach(&budgetTrace);
    CHECK(budgetSession != 0);
    const WlcTextureId largeSource = wlc_graphics_render_target_create(
            budgetSession, 2048, 4096);
    const WlcTextureId largeOutput = wlc_graphics_render_target_create(
            budgetSession, 2048, 4096);
    CHECK(largeSource != 0 && largeOutput != 0);
    CHECK(!wlc_graphics_internal_execute_effects(budgetSession, largeSource,
            largeOutput, types, parameters, 3));
    CHECK(budgetTrace.passCalls == 0 && budgetTrace.restoreCalls == 0);
    CHECK(budgetTrace.renderTargetCreates == 4);
    CHECK(budgetTrace.renderTargetDestroys == 1);
    CHECK(textureStats(budgetSession, largeOutput).find("rt_pool_count=1") != std::string::npos);
    CHECK(wlc_graphics_texture_delete(budgetSession, largeOutput));
    CHECK(wlc_graphics_texture_delete(budgetSession, largeSource));
    CHECK(wlc_graphics_internal_detach_platform(budgetSession));
    CHECK(wlc_graphics_active_session_count() == 0);
    gTrace = nullptr;
    return 0;
}
