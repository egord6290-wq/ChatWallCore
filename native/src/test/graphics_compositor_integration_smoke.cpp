#include "wlc_graphics.h"
#include "wlc_graphics_internal.h"
#include "wlc_renderer_backend.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <new>
#include <vector>

#define WLC_CHECK(condition) do { if (!(condition)) return __LINE__; } while (0)

namespace {

struct Trace {
    bool failBeginFrame = false;
    bool failBeginTarget = false;
    bool failRestoreTarget = false;
    bool failDraw = false;
    bool failSwap = false;
    bool loseContextOnBeginFrame = false;
    void (*markContextLost)(void*) = nullptr;
    void* backendContextUserData = nullptr;
    uint64_t nextHandle = 1;
    uint32_t beginFrameCalls = 0;
    uint32_t preparePresentCalls = 0;
    uint32_t finishPresentCalls = 0;
    uint32_t beginTargetCalls = 0;
    uint32_t restoreTargetCalls = 0;
    uint32_t drawCalls = 0;
    uint32_t shutdownCalls = 0;
    uint32_t platformDestroyCalls = 0;
    WlcBackendFramebufferHandle lastBeginFramebuffer = 0;
    WlcBackendFramebufferHandle lastRestoreFramebuffer = 0;
    std::vector<WlcCompositorDrawPacket> packets;
    std::vector<WlcCompositorDrawResources> drawResources;
    std::vector<WlcBackendFramebufferHandle> targetFramebuffers;
    std::vector<WlcBackendFramebufferHandle> restoreHistory;
};

Trace* gTrace = nullptr;

bool platformMakeCurrent(void*) { return true; }
bool platformSwapBuffers(void* context) {
    return context != nullptr && !static_cast<Trace*>(context)->failSwap;
}
int32_t platformWidth(void*) { return 640; }
int32_t platformHeight(void*) { return 480; }
uint32_t platformTakeError(void*, uint32_t* failureKind) {
    if (failureKind != nullptr) *failureKind = WLC_GRAPHICS_PLATFORM_FAILURE_NONE;
    return 0;
}
void platformDestroy(void* context) {
    if (context != nullptr) ++static_cast<Trace*>(context)->platformDestroyCalls;
}
void ignoreLog(const char*) {}

class FakeRendererBackend final : public WlcRendererBackend {
public:
    explicit FakeRendererBackend(Trace* trace) : trace_(trace) {}

    bool initialize(const WlcRendererBackendContext& context) override {
        if (trace_) {
            trace_->markContextLost = context.markContextLost;
            trace_->backendContextUserData = context.userData;
        }
        return true;
    }
    void shutdown() noexcept override { if (trace_) ++trace_->shutdownCalls; }
    bool supportsPixelFormat(WlcPixelFormat) const noexcept override { return true; }

    bool createTextures(uint32_t count, WlcBackendTextureHandle* output,
                        const WlcTextureSampling&) override {
        if (!trace_ || !output) return false;
        for (uint32_t i = 0; i < count; ++i) output[i] = trace_->nextHandle++;
        return true;
    }
    bool destroyTextures(const WlcBackendTextureHandle*, uint32_t count) override {
        return trace_ != nullptr && count != 0;
    }
    bool uploadTexture(WlcBackendTextureHandle, const uint8_t* pixels,
                       uint32_t, uint32_t, WlcPixelFormat, bool, double* ms) override {
        if (!trace_ || !pixels) return false;
        if (ms) *ms = 0.0;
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
        output->texture = trace_->nextHandle++;
        output->framebuffer = trace_->nextHandle++;
        trace_->targetFramebuffers.push_back(output->framebuffer);
        return true;
    }
    bool destroyRenderTarget(const WlcRendererTarget&) override { return trace_ != nullptr; }
    bool beginRenderTarget(WlcBackendFramebufferHandle framebuffer, uint32_t,
                           uint32_t, float, float, float, float) override {
        if (!trace_) return false;
        ++trace_->beginTargetCalls;
        trace_->lastBeginFramebuffer = framebuffer;
        return !trace_->failBeginTarget;
    }
    bool restoreRenderTarget(WlcBackendFramebufferHandle framebuffer,
                             int32_t, int32_t) override {
        if (!trace_) return false;
        ++trace_->restoreTargetCalls;
        trace_->lastRestoreFramebuffer = framebuffer;
        trace_->restoreHistory.push_back(framebuffer);
        return !trace_->failRestoreTarget;
    }

    bool clearSurface(int32_t, int32_t, float, float, float, float) override { return true; }
    bool beginFrame(int32_t, int32_t, float, float, float, float) override {
        if (!trace_) return false;
        ++trace_->beginFrameCalls;
        if (trace_->loseContextOnBeginFrame) {
            trace_->loseContextOnBeginFrame = false;
            if (trace_->markContextLost != nullptr) {
                trace_->markContextLost(trace_->backendContextUserData);
            }
            return false;
        }
        return !trace_->failBeginFrame;
    }
    void preparePresent() noexcept override { if (trace_) ++trace_->preparePresentCalls; }
    void finishPresent() noexcept override { if (trace_) ++trace_->finishPresentCalls; }
    bool prepareBlur() override { return true; }
    void releaseBlurResources() noexcept override {}
    bool prepareBlurScratch(uint32_t, uint32_t) override { return true; }
    bool blurTexture(WlcBackendTextureHandle, uint32_t, uint32_t, int32_t,
                     int32_t, int32_t, WlcRendererBlurTimings*) override { return true; }
    bool drawCompositorPacket(const WlcCompositorDrawPacket& packet,
                              const WlcCompositorDrawResources& resources) override {
        if (!trace_) return false;
        ++trace_->drawCalls;
        trace_->packets.push_back(packet);
        trace_->drawResources.push_back(resources);
        return !trace_->failDraw;
    }

private:
    Trace* trace_;
};

WlcRendererBackend* rendererFactory() noexcept {
    return gTrace == nullptr ? nullptr : new (std::nothrow) FakeRendererBackend(gTrace);
}

WlcSessionId attach(Trace* trace) {
    gTrace = trace;
    WlcGraphicsPlatform platform{trace, platformMakeCurrent, platformSwapBuffers,
            platformWidth, platformHeight, platformTakeError, platformDestroy, nullptr};
    return wlc_graphics_internal_attach_platform(&platform, rendererFactory);
}

bool upload(WlcSessionId session, WlcTextureId texture) {
    static const uint8_t pixels[4 * 4 * 4] = {};
    return wlc_graphics_texture_upload(session, texture, pixels, 4, 4);
}

bool finitePacket(const WlcCompositorDrawPacket& packet) {
    for (float value : packet.vertices) if (!std::isfinite(value)) return false;
    return std::isfinite(packet.opacity) && std::isfinite(packet.tintRed)
            && std::isfinite(packet.tintGreen) && std::isfinite(packet.tintBlue)
            && std::isfinite(packet.tintAlpha);
}

}  // namespace

int main() {
    wlc_graphics_internal_set_logger(ignoreLog);
    Trace trace;
    const WlcSessionId session = attach(&trace);
    WLC_CHECK(session != 0);

    WlcTextureId textures[3] = {};
    WLC_CHECK(wlc_graphics_texture_create_batch(session, 3, textures));
    for (WlcTextureId texture : textures) WLC_CHECK(upload(session, texture));

    WlcTextureId targets[5] = {};
    for (WlcTextureId& target : targets) {
        target = wlc_graphics_render_target_create(session, 64, 64);
        WLC_CHECK(target != 0);
    }

    // The immediate-mode compositor rejects draws outside a frame and invalid inputs.
    WLC_CHECK(!wlc_graphics_texture_draw_region(session, textures[0],
            0.0f, 0.0f, 0.5f, 0.5f, 0.0f, 1.0f));
    WLC_CHECK(!wlc_graphics_frame_begin(session, NAN, 0.0f, 0.0f, 1.0f));
    trace.failBeginFrame = true;
    WLC_CHECK(!wlc_graphics_frame_begin(session, 0.0f, 0.0f, 0.0f, 1.0f));
    trace.failBeginFrame = false;
    WLC_CHECK(wlc_graphics_frame_begin(session, 0.1f, 0.2f, 0.3f, 1.0f));
    WLC_CHECK(!wlc_graphics_frame_begin(session, 0.0f, 0.0f, 0.0f, 1.0f));
    WLC_CHECK(!wlc_graphics_texture_create(session));
    WLC_CHECK(wlc_graphics_render_target_create(session, 32, 32) == 0);
    WLC_CHECK(!wlc_graphics_texture_upload(session, textures[0],
            nullptr, 4, 4));
    WLC_CHECK(!wlc_graphics_texture_delete(session, textures[0]));
    WLC_CHECK(!wlc_graphics_texture_set_sampling(session, textures[0], 1, 1, 0, 0));

    // Layer packets preserve source/mask handles, geometry, tint, opacity and blend policy.
    WLC_CHECK(wlc_graphics_texture_draw_region_tint(session, textures[0],
            0.1f, 0.2f, 0.3f, 0.4f, 0.25f, 0.75f,
            0.8f, 0.7f, 0.6f, 0.5f));
    WLC_CHECK(trace.drawCalls == 1 && trace.packets.size() == 1);
    WLC_CHECK(finitePacket(trace.packets.back()));
    WLC_CHECK(trace.packets.back().opacity == 0.75f);
    WLC_CHECK(trace.packets.back().tintRed == 0.8f);
    WLC_CHECK(trace.drawResources.back().source.object != 0);
    WLC_CHECK(trace.drawResources.back().firstMask.object == 0);

    WLC_CHECK(wlc_graphics_texture_draw_region_multi_mask(session,
            textures[0], textures[1], textures[2], 1, 2, 3, 3,
            0.0f, 0.0f, 1.0f, 1.0f, 0.0f, 0.9f, 0.0f, 0.0f, 1.0f, 1.0f));
    WLC_CHECK(trace.drawCalls == 2);
    WLC_CHECK(trace.packets.back().mask.firstEnabled);
    WLC_CHECK(trace.packets.back().mask.secondEnabled);
    WLC_CHECK(trace.packets.back().mask.firstMode == 1);
    WLC_CHECK(trace.packets.back().mask.secondMode == 2);
    WLC_CHECK(trace.packets.back().mask.combineMode == 3);
    WLC_CHECK(trace.drawResources.back().firstMask.object != 0);
    WLC_CHECK(trace.drawResources.back().secondMask.object != 0);

    for (int32_t blend = 0; blend <= 3; ++blend) {
        WLC_CHECK(wlc_graphics_texture_draw_region_blend(session, textures[0], blend,
                0.0f, 0.0f, 1.0f, 1.0f, 0.0f, 1.0f));
        WLC_CHECK(trace.packets.back().blend.shaderMode == blend);
    }
    WLC_CHECK(!wlc_graphics_texture_draw_region_blend(session, textures[0], 4,
            0.0f, 0.0f, 1.0f, 1.0f, 0.0f, 1.0f));
    WLC_CHECK(!wlc_graphics_texture_draw_region_multi_mask(session,
            textures[0], textures[1], textures[1], 0, 0, 0, 0,
            0.0f, 0.0f, 1.0f, 1.0f, 0.0f, 1.0f, 0.0f, 0.0f, 1.0f, 1.0f));
    const uint32_t drawsBeforeInvalidGeometry = trace.drawCalls;
    WLC_CHECK(!wlc_graphics_texture_draw_region(session, textures[0],
            0.9f, 0.9f, 0.2f, 0.2f, 0.0f, 1.0f));
    WLC_CHECK(!wlc_graphics_texture_draw_region(session, 0xFFFFFFFFULL,
            0.0f, 0.0f, 1.0f, 1.0f, 0.0f, 1.0f));
    WLC_CHECK(trace.drawCalls == drawsBeforeInvalidGeometry);

    // Render-target nesting is bounded, cycle-safe, and restores each parent FBO.
    trace.failBeginTarget = true;
    const uint32_t restoresBeforeFailedBegin = trace.restoreTargetCalls;
    WLC_CHECK(!wlc_graphics_render_target_begin(session, targets[0], 0, 0, 0, 0));
    WLC_CHECK(trace.restoreTargetCalls == restoresBeforeFailedBegin + 1);
    WLC_CHECK(trace.lastRestoreFramebuffer == 0);
    trace.failBeginTarget = false;

    WLC_CHECK(wlc_graphics_render_target_begin(session, targets[0], 0, 0, 0, 0));
    WLC_CHECK(trace.lastBeginFramebuffer != 0);
    WLC_CHECK(!wlc_graphics_render_target_begin(session, targets[0], 0, 0, 0, 0));
    WLC_CHECK(wlc_graphics_texture_draw_region(session, targets[1],
            0.0f, 0.0f, 1.0f, 1.0f, 0.0f, 1.0f));
    WLC_CHECK(trace.packets.back().opacity == 1.0f);
    WLC_CHECK(trace.packets.back().blend.shaderMode == 4);
    WLC_CHECK(trace.packets.back().vertices[3] < trace.packets.back().vertices[11]);

    for (int i = 1; i < 4; ++i) {
        WLC_CHECK(wlc_graphics_render_target_begin(session, targets[i], 0, 0, 0, 0));
    }
    WLC_CHECK(!wlc_graphics_render_target_begin(session, targets[4], 0, 0, 0, 0));
    WLC_CHECK(!wlc_graphics_frame_end(session));

    trace.failRestoreTarget = true;
    const size_t restoreHistoryBeforeFailure = trace.restoreHistory.size();
    WLC_CHECK(!wlc_graphics_render_target_end(session));
    WLC_CHECK(trace.restoreHistory.back() == trace.targetFramebuffers[2]);
    trace.failRestoreTarget = false;
    for (int i = 3; i >= 0; --i) WLC_CHECK(wlc_graphics_render_target_end(session));
    WLC_CHECK(trace.restoreHistory[restoreHistoryBeforeFailure + 1]
            == trace.targetFramebuffers[2]);
    WLC_CHECK(trace.restoreHistory[restoreHistoryBeforeFailure + 2]
            == trace.targetFramebuffers[1]);
    WLC_CHECK(trace.restoreHistory[restoreHistoryBeforeFailure + 3]
            == trace.targetFramebuffers[0]);
    WLC_CHECK(trace.restoreHistory[restoreHistoryBeforeFailure + 4] == 0);
    WLC_CHECK(trace.lastRestoreFramebuffer == 0);
    WLC_CHECK(!wlc_graphics_render_target_end(session));
    WLC_CHECK(wlc_graphics_frame_end(session));
    WLC_CHECK(trace.preparePresentCalls == 1 && trace.finishPresentCalls == 1);

    // Backend draw failure is propagated, but the frame remains closable.
    WLC_CHECK(wlc_graphics_frame_begin(session, 0, 0, 0, 1));
    trace.failDraw = true;
    WLC_CHECK(!wlc_graphics_texture_draw_region(session, textures[0],
            0, 0, 1, 1, 0, 1));
    trace.failDraw = false;
    WLC_CHECK(wlc_graphics_frame_end(session));

    // Swap failure ends the logical frame but skips backend finish-present cleanup.
    WLC_CHECK(wlc_graphics_frame_begin(session, 0, 0, 0, 1));
    trace.failSwap = true;
    const uint32_t finishesBeforeSwapFailure = trace.finishPresentCalls;
    WLC_CHECK(!wlc_graphics_frame_end(session));
    trace.failSwap = false;
    WLC_CHECK(trace.finishPresentCalls == finishesBeforeSwapFailure);
    WLC_CHECK(wlc_graphics_frame_begin(session, 0, 0, 0, 1));
    WLC_CHECK(wlc_graphics_frame_end(session));

    for (WlcTextureId target : targets) WLC_CHECK(wlc_graphics_texture_delete(session, target));
    for (WlcTextureId texture : textures) WLC_CHECK(wlc_graphics_texture_delete(session, texture));
    WLC_CHECK(wlc_graphics_texture_count(session) == 0);
    WLC_CHECK(wlc_graphics_internal_detach_platform(session));
    WLC_CHECK(trace.shutdownCalls == 1);
    WLC_CHECK(trace.platformDestroyCalls == 1);
    WLC_CHECK(wlc_graphics_active_session_count() == 0);

    // A renderer-reported GL_CONTEXT_LOST terminalizes the neutral Core session.
    Trace lostTrace;
    const WlcSessionId lostSession = attach(&lostTrace);
    WLC_CHECK(lostSession != 0);
    lostTrace.loseContextOnBeginFrame = true;
    WLC_CHECK(!wlc_graphics_frame_begin(lostSession, 0, 0, 0, 1));
    WLC_CHECK(wlc_graphics_internal_session_state(lostSession)
            == WLC_GRAPHICS_SESSION_CONTEXT_LOST);
    WLC_CHECK(!wlc_graphics_frame_begin(lostSession, 0, 0, 0, 1));
    WLC_CHECK(wlc_graphics_internal_detach_platform(lostSession));
    WLC_CHECK(lostTrace.shutdownCalls == 0);
    WLC_CHECK(lostTrace.platformDestroyCalls == 1);
    WLC_CHECK(wlc_graphics_active_session_count() == 0);
    gTrace = nullptr;
    return 0;
}
