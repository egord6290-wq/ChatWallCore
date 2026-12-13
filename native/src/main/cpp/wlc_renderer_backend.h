#pragma once

#include "wlc_compositor_command_executor.h"
#include "wlc_effects_executor.h"
#include "wlc_graphics.h"
#include "wlc_graphics_resource_types.h"

#include <cstdint>

// Renderer-neutral error and diagnostic callbacks. The platform context must
// already be current whenever a backend operation is invoked.
struct WlcRendererBackendContext {
    void* userData = nullptr;
    void (*setError)(void* userData, const char* message) = nullptr;
    void (*logMessage)(void* userData, const char* message) = nullptr;
    // Renderer-specific terminal failure signal; no graphics API constants cross this boundary.
    void (*markContextLost)(void* userData) = nullptr;
};

struct WlcRendererTarget {
    WlcBackendTextureHandle texture = 0;
    WlcBackendFramebufferHandle framebuffer = 0;
};

struct WlcRendererBlurTimings {
    double programMs = 0.0;
    double passesMs = 0.0;
    int32_t iterations = 0;
};

// One session-owned renderer. All methods run on the owning render thread;
// the platform layer is responsible for making its execution context current.
// Handles are opaque and must never be interpreted by Graphics Core.
class WlcRendererBackend {
public:
    // The destructor must be context-independent and must not issue graphics
    // API commands. GPU resources belong in shutdown(), which the core invokes
    // while the platform context is current whenever context activation succeeds.
    virtual ~WlcRendererBackend() = default;

    // Called with the platform execution context current. The backend detects
    // its own API capabilities; platform code does not pass renderer-specific flags.
    virtual bool initialize(const WlcRendererBackendContext& context) = 0;
    virtual void shutdown() noexcept = 0;
    virtual bool supportsPixelFormat(WlcPixelFormat format) const noexcept = 0;

    // Optional renderer diagnostics are copied into a caller-owned buffer.
    // Backends that do not expose graphics-context details may keep the default.
    virtual bool getContextDiagnostics(char* output, uint32_t capacity) const noexcept {
        if (output != nullptr && capacity > 0) output[0] = '\0';
        return false;
    }

    // Optional backend capabilities are queried by stable numeric IDs. The
    // renderer-neutral core does not depend on any extension's concrete type.
    virtual void* queryCapability(uint32_t capability) noexcept {
        (void)capability; return nullptr;
    }

    // Batch creation is transactional: on failure every output handle is zero.
    virtual bool createTextures(uint32_t count, WlcBackendTextureHandle* output,
                                const WlcTextureSampling& sampling) = 0;
    virtual bool destroyTextures(const WlcBackendTextureHandle* handles,
                                 uint32_t count) = 0;
    virtual bool uploadTexture(WlcBackendTextureHandle texture,
                               const uint8_t* pixels, uint32_t width,
                               uint32_t height, WlcPixelFormat format,
                               bool reuseStorage, double* uploadMs) = 0;
    virtual bool setTextureSampling(WlcBackendTextureHandle texture,
                                    const WlcTextureSampling& sampling) = 0;
    virtual bool drawTexture(WlcBackendTextureHandle texture,
                             const WlcTextureSampling& sampling,
                             int32_t viewportWidth, int32_t viewportHeight) = 0;
    // Optional video-source hooks. The external image is private to the backend;
    // only its copied RGBA render-target texture enters the ordinary compositor.
    virtual bool createExternalTexture(WlcBackendTextureHandle* output) {
        if (output != nullptr) *output = 0;
        return false;
    }
    virtual bool destroyExternalTexture(WlcBackendTextureHandle texture) {
        (void)texture; return false;
    }
    virtual bool copyExternalTextureToRenderTarget(
            WlcBackendTextureHandle externalTexture,
            WlcBackendFramebufferHandle framebuffer,
            uint32_t width, uint32_t height,
            int32_t parentWidth, int32_t parentHeight,
            const float transform[16]) {
        (void)externalTexture; (void)framebuffer; (void)width; (void)height;
        (void)parentWidth; (void)parentHeight; (void)transform; return false;
    }

    // Render-target textures use GL-native vertical origin. Backends that do
    // not distinguish origins retain the legacy draw behavior by default.
    virtual bool drawRenderTargetTexture(WlcBackendTextureHandle texture,
                                         const WlcTextureSampling& sampling,
                                         int32_t viewportWidth, int32_t viewportHeight) {
        return drawTexture(texture, sampling, viewportWidth, viewportHeight);
    }

    // Compatibility preview texture is backend-owned and intentionally not
    // registered in ResourceManager. Core retains dimensions and statistics.
    virtual bool uploadPreviewRgba(const uint8_t* pixels, uint32_t width,
                                   uint32_t height, bool reuseStorage) = 0;
    virtual bool drawPreview(int32_t viewportWidth, int32_t viewportHeight) = 0;

    virtual bool createRenderTarget(uint32_t width, uint32_t height,
                                    WlcRendererTarget* output) = 0;
    virtual bool destroyRenderTarget(const WlcRendererTarget& target) = 0;
    virtual bool beginRenderTarget(WlcBackendFramebufferHandle framebuffer,
                                   uint32_t width, uint32_t height,
                                   float red, float green, float blue, float alpha) = 0;
    virtual bool restoreRenderTarget(WlcBackendFramebufferHandle framebuffer,
                                     int32_t width, int32_t height) = 0;

    virtual bool clearSurface(int32_t width, int32_t height,
                              float red, float green, float blue, float alpha) = 0;
    virtual bool beginFrame(int32_t width, int32_t height,
                            float red, float green, float blue, float alpha) = 0;
    virtual void preparePresent() noexcept = 0;
    virtual void finishPresent() noexcept = 0;

    virtual bool prepareBlur() = 0;
    virtual void releaseBlurResources() noexcept = 0;
    virtual bool prepareBlurScratch(uint32_t width, uint32_t height) = 0;
    virtual bool blurTexture(WlcBackendTextureHandle source,
                             uint32_t width, uint32_t height, int32_t radius,
                             int32_t viewportWidth, int32_t viewportHeight,
                             WlcRendererBlurTimings* timings) = 0;

    // Renderer-specific execution of a bounded Effects chain. Intermediate
    // targets remain caller-owned through ResourceManager callbacks.
    virtual WlcEffectsExecutionResult executeEffects(
            WlcBackendTextureHandle sourceTexture, uint32_t width, uint32_t height,
            bool sourceIsRenderTarget, const WlcEffectsPass* passes, uint32_t passCount,
            void* targetUserData,
            bool (*acquireTarget)(void*, uint32_t, uint32_t, WlcEffectsTarget*),
            void (*releaseTarget)(void*, const WlcEffectsTarget&),
            const WlcRendererTarget& output,
            WlcBackendFramebufferHandle parentFramebuffer,
            int32_t parentViewportWidth, int32_t parentViewportHeight) {
        (void)sourceTexture; (void)width; (void)height; (void)sourceIsRenderTarget;
        (void)passes; (void)passCount;
        (void)targetUserData; (void)acquireTarget; (void)releaseTarget; (void)output;
        (void)parentFramebuffer; (void)parentViewportWidth; (void)parentViewportHeight;
        WlcEffectsExecutionResult result{};
        result.status = WlcEffectsResult::InvalidArguments;
        return result;
    }
    virtual bool drawCompositorPacket(const WlcCompositorDrawPacket& packet,
                                      const WlcCompositorDrawResources& resources) = 0;
};
