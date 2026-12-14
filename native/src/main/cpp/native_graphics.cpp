#include "wlc_graphics_internal.h"
#include "wlc_video_frame_timestamp.h"
#include "wlc_renderer_backend.h"
#include "wlc_resource_manager.h"
#include "wlc_compositor_policy.h"
#include "wlc_compositor_geometry.h"
#include "wlc_compositor_draw_packet.h"
#include "wlc_compositor_command_executor.h"
#include "wlc_compositor_mask_policy.h"
#include "wlc_effects_executor.h"
#include "wlc_custom_shader_backend.h"


#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <cstdint>
#include <mutex>
#include <new>
#include <memory>
#include <thread>
#include <string>
#include <unordered_map>
#include <vector>
#include <algorithm>
#include <cstdarg>
#include <chrono>

namespace {

constexpr char kVersion[] = "0.37.1-video-frame-conversion-dedupe-build1";
constexpr size_t kMaxSessionTextures = 16;
constexpr uint64_t kMaxTextureBytes = 64ULL * 1024ULL * 1024ULL;
constexpr uint64_t kMaxSessionTextureBytes = 128ULL * 1024ULL * 1024ULL;
constexpr size_t kMaxSessionVideoSources = 2;

struct VideoSourceResource {
    WlcBackendTextureHandle externalTexture = 0;
    WlcTextureId outputTexture = 0;
    uint32_t width = 0;
    uint32_t height = 0;
    WlcVideoFrameTimestampState frame_timestamp;
};


struct RenderSession {
    WlcGraphicsPlatform platform{};
    std::thread::id ownerThread;
    uint32_t textureWidth = 0;
    uint32_t textureHeight = 0;
    uint64_t textureAllocations = 0;
    uint64_t textureUpdates = 0;
    std::unique_ptr<WlcRendererBackend> renderer;
    uint64_t blurScratchBytes = 0;
    uint32_t blurScratchWidth = 0;
    uint32_t blurScratchHeight = 0;
    bool frameActive = false;
    WlcGraphicsSessionState state = WLC_GRAPHICS_SESSION_READY;
    char contextDiagnostics[3072] = "renderer_context_info=unavailable";
    ResourceManager resources;
    std::vector<WlcTextureId> renderTargetStack;
    std::unordered_map<WlcVideoSourceId, VideoSourceResource> videoSources;
    WlcVideoSourceId nextVideoSourceId = 1;
};

std::mutex gSessionsMutex;
std::unordered_map<WlcSessionId, RenderSession*> gSessions;
std::atomic<WlcSessionId> gNextSessionId{1};
std::atomic<uint64_t> gLiveIndependentTextures{0};
std::mutex gErrorMutex;
std::string gLastError;
std::atomic<WlcGraphicsLogCallback> gLogCallback{nullptr};



void setLastError(const char* message) {
    std::lock_guard<std::mutex> lock(gErrorMutex);
    gLastError = message == nullptr ? "Unknown native error" : message;
}

void logError(const char* format, ...) {
    char message[512] = {};
    va_list args;
    va_start(args, format);
    if (format == nullptr) {
        message[0] = '\0';
    } else {
        std::vsnprintf(message, sizeof(message), format, args);
    }
    va_end(args);

    const WlcGraphicsLogCallback callback = gLogCallback.load();
    if (callback != nullptr) {
        callback(message);
    } else {
        std::fprintf(stderr, "%s\n", message);
    }
}

bool platformMakeCurrent(RenderSession* session) {
    return session != nullptr && session->platform.make_current != nullptr
            && session->platform.make_current(session->platform.context);
}

bool platformSwapBuffers(RenderSession* session) {
    return session != nullptr && session->platform.swap_buffers != nullptr
            && session->platform.swap_buffers(session->platform.context);
}

int32_t platformWidth(RenderSession* session) {
    return session == nullptr || session->platform.width == nullptr
            ? 0 : session->platform.width(session->platform.context);
}

int32_t platformHeight(RenderSession* session) {
    return session == nullptr || session->platform.height == nullptr
            ? 0 : session->platform.height(session->platform.context);
}

void setPlatformError(RenderSession* session, const char* operation) {
    uint32_t failureKind = WLC_GRAPHICS_PLATFORM_FAILURE_OTHER;
    const uint32_t error = session != nullptr && session->platform.take_error != nullptr
            ? session->platform.take_error(session->platform.context, &failureKind) : 0;
    if (session != nullptr) {
        if (failureKind == WLC_GRAPHICS_PLATFORM_FAILURE_SURFACE_LOST) {
            session->state = WLC_GRAPHICS_SESSION_SURFACE_LOST;
        } else if (failureKind == WLC_GRAPHICS_PLATFORM_FAILURE_CONTEXT_LOST) {
            session->state = WLC_GRAPHICS_SESSION_CONTEXT_LOST;
        }
    }
    char message[192];
    std::snprintf(message, sizeof(message), "%s (platform error 0x%04x; failure=%u)",
                  operation == nullptr ? "Platform operation failed" : operation,
                  static_cast<unsigned int>(error), static_cast<unsigned int>(failureKind));
    setLastError(message);
    logError("%s", message);
}

std::string getLastError() {
    std::lock_guard<std::mutex> lock(gErrorMutex);
    return gLastError;
}

void clearLastError() {
    std::lock_guard<std::mutex> lock(gErrorMutex);
    gLastError.clear();
}

void destroySession(RenderSession* session) {
    if (session == nullptr) return;
    const uint64_t remainingTextures = static_cast<uint64_t>(session->resources.textures.size());

    bool contextCurrent = false;
    if (session->state == WLC_GRAPHICS_SESSION_READY) {
        contextCurrent = platformMakeCurrent(session);
        if (!contextCurrent) {
            setPlatformError(session, "Platform make-current during session teardown failed");
        }
    }
    if (contextCurrent) {
        if (session->renderer) {
            for (auto& source : session->videoSources) {
                if (source.second.externalTexture != 0) {
                    session->renderer->destroyExternalTexture(source.second.externalTexture);
                }
            }
            session->videoSources.clear();
            for (auto& target : session->resources.renderTargets) {
                // Framebuffer objects are released here; their textures are released
                // by the following ResourceManager texture-registry loop.
                session->renderer->destroyRenderTarget({0, target.second});
            }
            session->resources.renderTargets.clear();
            session->renderTargetStack.clear();
            for (auto& pooled : session->resources.renderTargetPool) {
                session->renderer->destroyRenderTarget(
                        {pooled.textureHandle, pooled.framebufferHandle});
            }
            session->resources.renderTargetPool.clear();
            session->resources.renderTargetPoolBytes = 0;
            session->renderer->releaseBlurResources();
            session->blurScratchBytes = 0;
            session->blurScratchWidth = 0;
            session->blurScratchHeight = 0;
            for (auto& entry : session->resources.textures) {
                if (entry.second.backendTexture != 0) {
                    session->renderer->destroyTextures(&entry.second.backendTexture, 1);
                }
            }
            session->resources.textures.clear();
            session->resources.textureBytes = 0;
            session->renderer->shutdown();
        }
    }

    session->videoSources.clear();

    // Destroy the backend object before its platform context. shutdown() is
    // responsible for graphics-resource release when the context is current;
    // the backend destructor itself must remain context-independent.
    session->renderer.reset();

    if (session->platform.destroy != nullptr) {
        session->platform.destroy(session->platform.context);
        session->platform.context = nullptr;
    }
    if (remainingTextures != 0) gLiveIndependentTextures.fetch_sub(remainingTextures);
    delete session;
}

RenderSession* findSessionAnyLocked(WlcSessionId id) {
    const auto it = gSessions.find(id);
    return it == gSessions.end() ? nullptr : it->second;
}

RenderSession* findSessionLocked(WlcSessionId id) {
    RenderSession* session = findSessionAnyLocked(id);
    return session != nullptr && session->state == WLC_GRAPHICS_SESSION_READY
            ? session : nullptr;
}

WlcCustomShaderBackend* customShaderBackend(RenderSession* session) noexcept {
    if (session == nullptr || session->renderer == nullptr) return nullptr;
    return static_cast<WlcCustomShaderBackend*>(session->renderer->queryCapability(
            WLC_RENDERER_CAPABILITY_CUSTOM_SHADER));
}

void rendererBackendSetError(void*, const char* message) {
    setLastError(message);
}

void rendererBackendLogMessage(void*, const char* message) {
    logError("%s", message == nullptr ? "" : message);
}

void rendererBackendMarkContextLost(void* userData) {
    auto* session = static_cast<RenderSession*>(userData);
    if (session == nullptr || session->state != WLC_GRAPHICS_SESSION_READY) return;
    session->state = WLC_GRAPHICS_SESSION_CONTEXT_LOST;
}

WlcRendererBackendContext rendererBackendContext(RenderSession* session) {
    return {session, rendererBackendSetError, rendererBackendLogMessage,
            rendererBackendMarkContextLost};
}

bool renderRgbaOnSession(RenderSession* session, const uint8_t* pixels,
                         uint32_t width, uint32_t height) {
    if (pixels == nullptr || width == 0 || height == 0
            || width > 8192 || height > 8192
            || static_cast<uint64_t>(width) * height * 4U > 64U * 1024U * 1024U) {
        setLastError("Invalid RGBA texture buffer dimensions or size");
        return false;
    }

    const int32_t windowWidth = platformWidth(session);
    const int32_t windowHeight = platformHeight(session);
    if (windowWidth <= 0 || windowHeight <= 0) {
        setLastError("Render surface has invalid dimensions");
        return false;
    }
    const bool sameStorage = session->textureWidth == width
            && session->textureHeight == height;
    if (!session->renderer->uploadPreviewRgba(pixels, width, height, sameStorage)) {
        return false;
    }
    if (sameStorage) {
        ++session->textureUpdates;
    } else {
        session->textureWidth = width;
        session->textureHeight = height;
        ++session->textureAllocations;
    }

    if (!session->renderer->drawPreview(windowWidth, windowHeight)) return false;
    if (platformSwapBuffers(session) == false) {
        setPlatformError(session, "Platform swap after texture render failed");
        return false;
    }
    return true;
}

bool drawTextureOnSession(RenderSession* session, WlcBackendTextureHandle texture,
                          const WlcTextureSampling& sampling, bool isRenderTarget) {
    const int32_t width = platformWidth(session);
    const int32_t height = platformHeight(session);
    if (width <= 0 || height <= 0) { setLastError("Render surface has invalid dimensions"); return false; }
    const bool drawn = isRenderTarget
            ? session->renderer->drawRenderTargetTexture(texture, sampling, width, height)
            : session->renderer->drawTexture(texture, sampling, width, height);
    if (!drawn) {
        return false;
    }
    if (platformSwapBuffers(session) == false) {
        setPlatformError(session, "Platform swap after independent texture draw failed");
        return false;
    }
    return true;
}
uint32_t pixelFormatBytesPerPixel(WlcPixelFormat format) {
    switch (format) {
        case WLC_PIXEL_FORMAT_RGBA8: return 4;
        case WLC_PIXEL_FORMAT_RGB8: return 3;
        case WLC_PIXEL_FORMAT_R8: return 1;
        case WLC_PIXEL_FORMAT_RG8: return 2;
        default: return 0;
    }
}

bool validChannel(float value) {
    return std::isfinite(value) && value >= 0.0f && value <= 1.0f;
}

bool acquireEffectsTarget(void* userData, uint32_t width, uint32_t height,
                          WlcEffectsTarget* output) {
    auto* session = static_cast<RenderSession*>(userData);
    if (session == nullptr || session->renderer == nullptr || output == nullptr
            || width == 0 || height == 0 || width > 4096 || height > 4096) {
        return false;
    }
    *output = {};
    const uint64_t bytes = static_cast<uint64_t>(width) * height * 4ULL;
    if (bytes == 0 || bytes > kMaxTextureBytes) return false;

    WlcBackendTextureHandle texture = 0;
    WlcBackendFramebufferHandle framebuffer = 0;
    RenderTargetPoolEntry pooled{};
    if (session->resources.take_pooled_render_target(width, height, &pooled)) {
        texture = pooled.textureHandle;
        framebuffer = pooled.framebufferHandle;
        if (texture == 0 || framebuffer == 0) {
            if (texture != 0 || framebuffer != 0) {
                session->renderer->destroyRenderTarget({texture, framebuffer});
            }
            setLastError("Resource Manager returned an invalid pooled Effects target");
            return false;
        }
    } else {
        if (!session->resources.can_fit(bytes, kMaxSessionTextureBytes)) {
            setLastError("Effects chain exceeds the 128 MiB session GPU budget");
            return false;
        }
        WlcRendererTarget created{};
        if (!session->renderer->createRenderTarget(width, height, &created)) return false;
        if (created.texture == 0 || created.framebuffer == 0) {
            if (created.texture != 0 || created.framebuffer != 0) {
                session->renderer->destroyRenderTarget(created);
            }
            setLastError("Renderer returned an invalid Effects intermediate target");
            return false;
        }
        texture = created.texture;
        framebuffer = created.framebuffer;
        ++session->resources.renderTargetAllocations;
    }
    if (texture == 0 || framebuffer == 0) {
        setLastError("Resource Manager returned an invalid pooled Effects target");
        return false;
    }
    session->resources.add_active_bytes(bytes);
    *output = {texture, framebuffer, width, height};
    return true;
}

void releaseEffectsTarget(void* userData, const WlcEffectsTarget& target) {
    auto* session = static_cast<RenderSession*>(userData);
    if (session == nullptr || session->renderer == nullptr
            || target.texture == 0 || target.framebuffer == 0
            || target.width == 0 || target.height == 0) return;
    const uint64_t bytes = static_cast<uint64_t>(target.width)
            * target.height * 4ULL;
    RenderTargetPoolEntry pooled{};
    pooled.textureHandle = target.texture;
    pooled.framebufferHandle = target.framebuffer;
    pooled.width = target.width;
    pooled.height = target.height;
    pooled.bytes = bytes;
    if (session->resources.cache_render_target(
            pooled, 4, 32ULL * 1024ULL * 1024ULL)) {
        session->resources.release_active_bytes(bytes);
        return;
    }
    if (session->renderer->destroyRenderTarget(
            {target.texture, target.framebuffer})) {
        session->resources.release_active_bytes(bytes);
    } else {
        // Keep the bytes charged if deletion fails; under-counting would allow
        // subsequent allocations to exceed the session GPU budget.
        logError("Effects intermediate target release failed; %llu bytes remain charged",
                static_cast<unsigned long long>(bytes));
    }
}

}  // namespace

extern "C" WLC_GRAPHICS_API const char* wlc_graphics_version(void) {
    return kVersion;
}


extern "C" WlcSessionId wlc_graphics_internal_attach_platform(
        const WlcGraphicsPlatform* platform,
        WlcRendererBackendFactory rendererFactory) {
    clearLastError();
    if (platform == nullptr) {
        setLastError("Cannot attach a null graphics platform");
        logError("Cannot attach a null graphics platform");
        return 0;
    }

    RenderSession* session = new (std::nothrow) RenderSession();
    if (session == nullptr) {
        if (platform->destroy != nullptr) platform->destroy(platform->context);
        setLastError("Unable to allocate render session");
        logError("Unable to allocate render session");
        return 0;
    }
    session->platform = *platform;
    session->ownerThread = std::this_thread::get_id();

    if (session->platform.make_current == nullptr
            || session->platform.swap_buffers == nullptr
            || session->platform.width == nullptr
            || session->platform.height == nullptr
            || session->platform.destroy == nullptr) {
        setLastError("Graphics platform is incomplete");
        logError("Graphics platform is incomplete");
        destroySession(session);
        return 0;
    }

    if (!platformMakeCurrent(session)) {
        setLastError("Graphics platform could not make its context current");
        logError("Graphics platform could not make its context current");
        destroySession(session);
        return 0;
    }

    // Renderer creation and initialization happen only after the platform
    // contract is valid and its execution context is current.
    if (rendererFactory != nullptr) {
        session->renderer.reset(rendererFactory());
    }
    if (session->renderer == nullptr) {
        setLastError("Unable to create the selected renderer backend");
        destroySession(session);
        return 0;
    }

    if (!session->renderer->initialize(rendererBackendContext(session))) {
        setLastError("Unable to initialize the renderer backend");
        destroySession(session);
        return 0;
    }
    session->renderer->getContextDiagnostics(
            session->contextDiagnostics, sizeof(session->contextDiagnostics));
    if (session->platform.get_diagnostics != nullptr) {
        char platformDiagnostics[2048] = {};
        if (session->platform.get_diagnostics(session->platform.context,
                platformDiagnostics, sizeof(platformDiagnostics))) {
            const size_t diagnosticsLength = std::strlen(session->contextDiagnostics);
            if (diagnosticsLength < sizeof(session->contextDiagnostics) - 1) {
                std::snprintf(session->contextDiagnostics + diagnosticsLength,
                        sizeof(session->contextDiagnostics) - diagnosticsLength,
                        "; %s", platformDiagnostics);
            }
        }
    }

    const WlcSessionId id = gNextSessionId.fetch_add(1);
    if (id == 0) {
        setLastError("Render session ID space exhausted");
        logError("Render session ID space exhausted");
        destroySession(session);
        return 0;
    }

    bool inserted = false;
    try {
        std::lock_guard<std::mutex> lock(gSessionsMutex);
        inserted = gSessions.emplace(id, session).second;
    } catch (const std::bad_alloc&) {
        setLastError("Unable to register render session");
        logError("Unable to register render session");
        destroySession(session);
        return 0;
    }
    if (!inserted) {
        setLastError("Duplicate render session ID");
        logError("Duplicate render session ID");
        destroySession(session);
        return 0;
    }
    return id;
}

extern "C" bool wlc_graphics_internal_detach_platform(WlcSessionId id) {
    RenderSession* session = nullptr;
    {
        std::lock_guard<std::mutex> lock(gSessionsMutex);
        session = findSessionAnyLocked(id);
        if (session == nullptr) {
            setLastError("Detach called with unknown session ID");
            logError("Detach called with unknown session ID");
            return false;
        }
        if (session->ownerThread != std::this_thread::get_id()) {
            setLastError("Detach called from a different thread");
            logError("Detach called from a different thread");
            return false;
        }
        gSessions.erase(id);
    }
    destroySession(session);
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_render_clear(
        WlcSessionId id, float red, float green, float blue, float alpha) {
    clearLastError();
    if (!validChannel(red) || !validChannel(green)
            || !validChannel(blue) || !validChannel(alpha)) {
        setLastError("Render color channels must be finite values from 0.0 to 1.0");
        return false;
    }

    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (session == nullptr ||
        session->ownerThread != std::this_thread::get_id()) {
        logError("render called with invalid session or wrong thread");
        setLastError("Render called with invalid session or wrong thread");
        return false;
    }
    if (session->frameActive) {
        setLastError("Standalone clear is not allowed during an active compositor frame");
        return false;
    }

    if (platformMakeCurrent(session) == false) {
        setPlatformError(session, "Platform make-current during render failed");
        return false;
    }

    const int32_t width = platformWidth(session);
    const int32_t height = platformHeight(session);
    if (width <= 0 || height <= 0) {
        logError("Render surface has invalid dimensions: %d x %d", width, height);
        setLastError("Render surface has invalid dimensions");
        return false;
    }

    if (!session->renderer->clearSurface(width, height, red, green, blue, alpha)) {
        return false;
    }

    if (platformSwapBuffers(session) == false) {
        setPlatformError(session, "Platform swap failed");
        return false;
    }
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_render_rgba(
        WlcSessionId id, const uint8_t* pixels, uint32_t width, uint32_t height) {
    clearLastError();
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (session == nullptr || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Texture render called with invalid session or wrong thread");
        return false;
    }
    if (session->frameActive) {
        setLastError("Standalone texture render is not allowed during an active compositor frame");
        return false;
    }
    if (platformMakeCurrent(session) == false) {
        setPlatformError(session, "Platform make-current during texture render failed");
        return false;
    }
    return renderRgbaOnSession(session, pixels, width, height);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_render_test_texture(
        WlcSessionId id) {
    static const uint32_t kWidth = 128;
    static const uint32_t kHeight = 128;
    static uint8_t pixels[kWidth * kHeight * 4];
    static std::once_flag initialized;
    std::call_once(initialized, []() {
        for (uint32_t y = 0; y < kHeight; ++y) {
            for (uint32_t x = 0; x < kWidth; ++x) {
                const bool bright = ((x / 16) + (y / 16)) % 2 == 0;
                const size_t offset = (static_cast<size_t>(y) * kWidth + x) * 4;
                pixels[offset + 0] = bright ? 20 : 235;
                pixels[offset + 1] = bright ? 190 : 55;
                pixels[offset + 2] = bright ? 220 : 90;
                pixels[offset + 3] = 255;
            }
        }
    });
    return wlc_graphics_render_rgba(id, pixels, kWidth, kHeight);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_create_batch(
        WlcSessionId id, uint32_t count, WlcTextureId* textureIds) {
    clearLastError();
    if (textureIds == nullptr || count == 0 || count > kMaxSessionTextures) {
        setLastError("Invalid texture batch arguments; count must be 1..16");
        return false;
    }
    std::fill(textureIds, textureIds + count, 0);
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for texture batch create");
        return false;
    }
    if (session->frameActive) {
        setLastError("Texture creation is not allowed during an active compositor frame");
        return false;
    }
    if (!session->resources.can_register(count, kMaxSessionTextures)) {
        setLastError("Session texture limit reached (16)");
        return false;
    }
    const uint64_t maxHandle = static_cast<uint64_t>(-1);
    if (session->resources.nextTextureId == 0
            || static_cast<uint64_t>(count) > maxHandle - session->resources.nextTextureId) {
        setLastError("Texture handle space exhausted");
        return false;
    }
    if (!platformMakeCurrent(session)) {
        setPlatformError(session, "Platform make-current during texture batch create failed");
        return false;
    }
    try {
        session->resources.textures.reserve(session->resources.textures.size() + count);
    } catch (const std::bad_alloc&) {
        setLastError("Unable to reserve independent texture registry");
        return false;
    }

    const auto batchStart = std::chrono::steady_clock::now();
    WlcBackendTextureHandle backendHandles[kMaxSessionTextures] = {};
    if (!session->renderer->createTextures(count, backendHandles, WlcTextureSampling{})) {
        return false;
    }

    uint32_t inserted = 0;
    try {
        for (uint32_t i = 0; i < count; ++i) {
            const WlcTextureId handle = session->resources.nextTextureId + i;
            TextureResource resource;
            resource.backendTexture = backendHandles[i];
            const auto result = session->resources.textures.emplace(handle, resource);
            if (!result.second) {
                setLastError("Duplicate texture handle during batch registration");
                break;
            }
            textureIds[i] = handle;
            ++inserted;
        }
    } catch (const std::bad_alloc&) {
        setLastError("Unable to register independent texture batch");
    }
    if (inserted != count) {
        for (uint32_t i = 0; i < inserted; ++i) session->resources.textures.erase(textureIds[i]);
        session->renderer->destroyTextures(backendHandles, count);
        std::fill(textureIds, textureIds + count, 0);
        return false;
    }

    session->resources.nextTextureId += count;
    gLiveIndependentTextures.fetch_add(count);
    const double batchMs = std::chrono::duration<double, std::milli>(
            std::chrono::steady_clock::now() - batchStart).count();
    logError("PERF: native_texture_batch_create=%.3fms count=%u",
            batchMs, count);
    return true;
}

extern "C" WLC_GRAPHICS_API WlcTextureId wlc_graphics_texture_create(WlcSessionId id) {
    WlcTextureId handle = 0;
    return wlc_graphics_texture_create_batch(id, 1, &handle) ? handle : 0;
}

extern "C" WLC_GRAPHICS_API WlcTextureId wlc_graphics_render_target_create(
        WlcSessionId id, uint32_t width, uint32_t height) {
    clearLastError();
    const uint64_t bytes = static_cast<uint64_t>(width) * static_cast<uint64_t>(height) * 4ULL;
    if (width == 0 || height == 0 || width > 4096 || height > 4096 || bytes > kMaxTextureBytes) {
        setLastError("Invalid render-target dimensions; expected <=4096x4096 and <=64 MiB RGBA8");
        return 0;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for render-target create");
        return 0;
    }
    if (session->frameActive) {
        setLastError("Render-target creation is not allowed during an active compositor frame");
        return 0;
    }
    if (!session->resources.can_register(1, kMaxSessionTextures)) {
        setLastError("Session texture limit reached (16)");
        return 0;
    }
    if (platformMakeCurrent(session) == false) {
        setPlatformError(session, "Platform make-current during render-target create failed");
        return 0;
    }

    WlcBackendTextureHandle textureId = 0;
    WlcBackendFramebufferHandle framebufferId = 0;
    RenderTargetPoolEntry pooledEntry{};
    if (session->resources.take_pooled_render_target(width, height, &pooledEntry)) {
        textureId = pooledEntry.textureHandle;
        framebufferId = pooledEntry.framebufferHandle;
    } else {
        if (!session->resources.can_fit(bytes, kMaxSessionTextureBytes)) {
            setLastError("Session GPU texture budget exceeded (128 MiB including pooled render targets)");
            return 0;
        }
        WlcRendererTarget target{};
        if (!session->renderer->createRenderTarget(width, height, &target)) {
            return 0;
        }
        textureId = target.texture;
        framebufferId = target.framebuffer;
        ++session->resources.renderTargetAllocations;
    }

    const WlcTextureId handle = session->resources.nextTextureId++;
    if (!handle || !session->resources.nextTextureId) {
        session->renderer->destroyRenderTarget({textureId, framebufferId});
        setLastError("Texture handle space exhausted"); return 0;
    }
    TextureResource resource;
    resource.backendTexture = textureId; resource.width = width; resource.height = height;
    resource.allocations = 1; resource.bytes = bytes;
    resource.format = WLC_PIXEL_FORMAT_RGBA8; resource.isRenderTarget = true;
    try {
        session->resources.textures.emplace(handle, resource);
        session->resources.renderTargets.emplace(handle, framebufferId);
    } catch (const std::bad_alloc&) {
        session->resources.textures.erase(handle); session->resources.renderTargets.erase(handle);
        session->renderer->destroyRenderTarget({textureId, framebufferId});
        setLastError("Unable to register render target"); return 0;
    }
    session->resources.add_active_bytes(bytes);
    gLiveIndependentTextures.fetch_add(1);
    return handle;
}


extern "C" WLC_GRAPHICS_API WlcVideoSourceId wlc_graphics_video_source_create(
        WlcSessionId id, uint32_t width, uint32_t height,
        uint32_t* externalTextureName, WlcTextureId* outputTextureId) {
    clearLastError();
    if (externalTextureName == nullptr || outputTextureId == nullptr) {
        setLastError("Video source creation requires output handles");
        return 0;
    }
    *externalTextureName = 0;
    *outputTextureId = 0;

    // Reuse the normal ResourceManager path so the RGBA conversion target is
    // budgeted, pooled, and drawable by every existing compositor operation.
    const WlcTextureId output = wlc_graphics_render_target_create(id, width, height);
    if (output == 0) return 0;

    WlcVideoSourceId sourceId = 0;
    bool registered = false;
    {
        std::lock_guard<std::mutex> lock(gSessionsMutex);
        RenderSession* session = findSessionLocked(id);
        if (!session || session->ownerThread != std::this_thread::get_id()) {
            setLastError("Invalid session or thread for video source create");
        } else if (session->frameActive || !session->renderTargetStack.empty()) {
            setLastError("Video source creation is not allowed during an active render pass");
        } else if (session->videoSources.size() >= kMaxSessionVideoSources) {
            setLastError("Session video source limit reached (2)");
        } else if (!platformMakeCurrent(session)) {
            setPlatformError(session, "Platform make-current during video source create failed");
        } else if (session->nextVideoSourceId == 0
                || session->nextVideoSourceId == static_cast<WlcVideoSourceId>(-1)) {
            setLastError("Video source handle space exhausted");
        } else {
            WlcBackendTextureHandle external = 0;
            if (session->renderer->createExternalTexture(&external)
                    && external != 0 && external <= UINT32_MAX) {
                sourceId = session->nextVideoSourceId++;
                try {
                    const auto inserted = session->videoSources.emplace(
                            sourceId, VideoSourceResource{external, output, width, height, WlcVideoFrameTimestampState{}});
                    registered = inserted.second;
                } catch (const std::bad_alloc&) {
                    setLastError("Unable to register video source");
                }
                if (!registered) {
                    session->renderer->destroyExternalTexture(external);
                    sourceId = 0;
                } else {
                    *externalTextureName = static_cast<uint32_t>(external);
                    *outputTextureId = output;
                }
            } else if (external != 0) {
                session->renderer->destroyExternalTexture(external);
                setLastError("External OES texture name exceeds the Android SurfaceTexture ABI");
            }
        }
    }
    if (!registered) {
        wlc_graphics_texture_delete(id, output);
        return 0;
    }
    return sourceId;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_video_source_update(
        WlcSessionId id, WlcVideoSourceId sourceId,
        WlcVideoFrameUpdateCallback updateCallback, void* userData) {
    clearLastError();
    if (sourceId == 0 || updateCallback == nullptr) {
        setLastError("Invalid video source update callback or handle");
        return false;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for video source update");
        return false;
    }
    if (session->frameActive || !session->renderTargetStack.empty()) {
        setLastError("Video frame conversion cannot overlap an active compositor render pass");
        return false;
    }
    const auto source = session->videoSources.find(sourceId);
    if (source == session->videoSources.end() || source->second.externalTexture == 0) {
        setLastError("Unknown or stale video source handle");
        return false;
    }
    const auto texture = session->resources.textures.find(source->second.outputTexture);
    const auto framebuffer = session->resources.renderTargets.find(source->second.outputTexture);
    if (texture == session->resources.textures.end()
            || framebuffer == session->resources.renderTargets.end()) {
        setLastError("Video source output render target is no longer registered");
        return false;
    }
    if (!platformMakeCurrent(session)) {
        setPlatformError(session, "Platform make-current during video frame update failed");
        return false;
    }
    float transform[16] = {
        1.0f, 0.0f, 0.0f, 0.0f,
        0.0f, 1.0f, 0.0f, 0.0f,
        0.0f, 0.0f, 1.0f, 0.0f,
        0.0f, 0.0f, 0.0f, 1.0f
    };
    if (!updateCallback(userData, transform)) {
        setLastError("SurfaceTexture frame update callback failed");
        return false;
    }
    if (!session->renderer->copyExternalTextureToRenderTarget(
            source->second.externalTexture, framebuffer->second,
            source->second.width, source->second.height,
            platformWidth(session), platformHeight(session), transform)) {
        return false;
    }
    ++texture->second.updates;
    return true;
}

bool wlc_graphics_internal_video_source_update_if_changed(
        WlcSessionId id, WlcVideoSourceId sourceId,
        WlcVideoFrameUpdateTimestampCallback updateCallback,
        void* userData, bool* frameConverted) {
    clearLastError();
    if (frameConverted == nullptr || sourceId == 0 || updateCallback == nullptr) {
        setLastError("Invalid timestamp-aware video source update arguments");
        return false;
    }
    *frameConverted = false;
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for timestamp-aware video update");
        return false;
    }
    if (session->frameActive || !session->renderTargetStack.empty()) {
        setLastError("Video frame conversion cannot overlap an active compositor render pass");
        return false;
    }
    const auto source = session->videoSources.find(sourceId);
    if (source == session->videoSources.end() || source->second.externalTexture == 0) {
        setLastError("Unknown or stale video source handle");
        return false;
    }
    const auto texture = session->resources.textures.find(source->second.outputTexture);
    const auto framebuffer = session->resources.renderTargets.find(source->second.outputTexture);
    if (texture == session->resources.textures.end()
            || framebuffer == session->resources.renderTargets.end()) {
        setLastError("Video source output render target is no longer registered");
        return false;
    }
    if (!platformMakeCurrent(session)) {
        setPlatformError(session, "Platform make-current during video frame update failed");
        return false;
    }
    float transform[16] = {
        1.0f, 0.0f, 0.0f, 0.0f,
        0.0f, 1.0f, 0.0f, 0.0f,
        0.0f, 0.0f, 1.0f, 0.0f,
        0.0f, 0.0f, 0.0f, 1.0f
    };
    const int64_t previousTimestamp = source->second.frame_timestamp.has_timestamp
            ? source->second.frame_timestamp.last_timestamp_ns : 0;
    int64_t frameTimestamp = 0;
    if (!updateCallback(userData, previousTimestamp, transform, &frameTimestamp)) {
        setLastError("SurfaceTexture timestamp-aware frame update callback failed");
        return false;
    }
    if (!source->second.frame_timestamp.should_convert(frameTimestamp)) {
        return true;
    }
    if (!session->renderer->copyExternalTextureToRenderTarget(
            source->second.externalTexture, framebuffer->second,
            source->second.width, source->second.height,
            platformWidth(session), platformHeight(session), transform)) {
        return false;
    }
    source->second.frame_timestamp.record_converted(frameTimestamp);
    ++texture->second.updates;
    *frameConverted = true;
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_video_source_delete(
        WlcSessionId id, WlcVideoSourceId sourceId) {
    clearLastError();
    if (sourceId == 0) {
        setLastError("Video source deletion requires a valid source handle");
        return false;
    }

    WlcTextureId outputTexture = 0;
    {
        std::lock_guard<std::mutex> lock(gSessionsMutex);
        RenderSession* session = findSessionLocked(id);
        if (!session || session->ownerThread != std::this_thread::get_id()) {
            setLastError("Invalid session or thread for video source delete");
            return false;
        }
        if (session->frameActive || !session->renderTargetStack.empty()) {
            setLastError("Video source deletion is not allowed during an active render pass");
            return false;
        }
        const auto source = session->videoSources.find(sourceId);
        if (source == session->videoSources.end()) {
            setLastError("Unknown or stale video source handle");
            return false;
        }
        if (source->second.externalTexture != 0) {
            if (!platformMakeCurrent(session)) {
                setPlatformError(session, "Platform make-current during video source delete failed");
                return false;
            }
            if (!session->renderer->destroyExternalTexture(source->second.externalTexture)) {
                return false;
            }
            source->second.externalTexture = 0;
        }
        outputTexture = source->second.outputTexture;
    }

    // Delete through the normal ResourceManager path outside the session lock.
    // Keep the source entry until this succeeds so a failed release can be retried.
    if (outputTexture != 0 && !wlc_graphics_texture_delete(id, outputTexture)) return false;

    {
        std::lock_guard<std::mutex> lock(gSessionsMutex);
        RenderSession* session = findSessionLocked(id);
        if (!session || session->ownerThread != std::this_thread::get_id()) {
            setLastError("Session changed while deleting video source");
            return false;
        }
        const auto source = session->videoSources.find(sourceId);
        if (source != session->videoSources.end()
                && source->second.externalTexture == 0
                && source->second.outputTexture == outputTexture) {
            session->videoSources.erase(source);
        }
    }
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_render_target_begin(
        WlcSessionId id, WlcTextureId targetId, float red, float green, float blue, float alpha) {
    clearLastError();
    if (!validChannel(red) || !validChannel(green) || !validChannel(blue) || !validChannel(alpha)) {
        setLastError("Invalid render-target clear color"); return false;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id() || !session->frameActive) {
        setLastError("Render-target begin requires an active frame on the owning thread"); return false;
    }
    auto target = session->resources.renderTargets.find(targetId);
    auto texture = session->resources.textures.find(targetId);
    if (target == session->resources.renderTargets.end() || texture == session->resources.textures.end()) {
        setLastError("Unknown render-target handle"); return false;
    }
    if (session->renderTargetStack.size() >= 4) {
        setLastError("Render-target nesting limit reached (4)"); return false;
    }
    if (std::find(session->renderTargetStack.begin(), session->renderTargetStack.end(), targetId)
            != session->renderTargetStack.end()) {
        setLastError("A render target cannot be sampled while it is already active for drawing"); return false;
    }
    if (platformMakeCurrent(session) == false) {
        setPlatformError(session, "Platform make-current during render-target begin failed"); return false;
    }
    try { session->renderTargetStack.push_back(targetId); }
    catch (const std::bad_alloc&) { setLastError("Unable to grow render-target nesting stack"); return false; }
    if (!session->renderer->beginRenderTarget(target->second,
            texture->second.width, texture->second.height, red, green, blue, alpha)) {
        // Keep the failed target on the stack unless the previous framebuffer is
        // confirmed restored. This prevents subsequent draws from silently
        // targeting the wrong FBO when rollback itself encounters a GL error.
        WlcBackendFramebufferHandle restoreFramebuffer = 0;
        int32_t restoreWidth = platformWidth(session);
        int32_t restoreHeight = platformHeight(session);
        if (session->renderTargetStack.size() > 1) {
            const WlcTextureId parent = session->renderTargetStack[
                    session->renderTargetStack.size() - 2];
            const auto parentFbo = session->resources.renderTargets.find(parent);
            const auto parentTexture = session->resources.textures.find(parent);
            if (parentFbo == session->resources.renderTargets.end()
                    || parentTexture == session->resources.textures.end()) {
                setLastError("Parent render target disappeared while rolling back failed begin");
                return false;
            }
            restoreFramebuffer = parentFbo->second;
            restoreWidth = static_cast<int32_t>(parentTexture->second.width);
            restoreHeight = static_cast<int32_t>(parentTexture->second.height);
        }
        if (session->renderer->restoreRenderTarget(restoreFramebuffer,
                restoreWidth, restoreHeight)) {
            session->renderTargetStack.pop_back();
        } else {
            const std::string restoreError = getLastError();
            const std::string message = "Render-target begin failed and previous framebuffer "
                    "restoration also failed: " + restoreError;
            setLastError(message.c_str());
        }
        return false;
    }
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_render_target_end(WlcSessionId id) {
    clearLastError();
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id() || !session->frameActive) {
        setLastError("Render-target end requires an active frame on the owning thread"); return false;
    }
    if (session->renderTargetStack.empty()) {
        setLastError("No active render target to end"); return false;
    }
    if (platformMakeCurrent(session) == false) {
        setPlatformError(session, "Platform make-current during render-target end failed"); return false;
    }
    // Resolve the destination before changing the logical nesting stack.
    // Commit the pop only after the renderer confirms the framebuffer/viewport restore.
    WlcBackendFramebufferHandle restoreFramebuffer = 0;
    int32_t restoreWidth = platformWidth(session);
    int32_t restoreHeight = platformHeight(session);
    if (session->renderTargetStack.size() > 1) {
        const WlcTextureId parentId = session->renderTargetStack[
                session->renderTargetStack.size() - 2];
        const auto parentFbo = session->resources.renderTargets.find(parentId);
        const auto parentTexture = session->resources.textures.find(parentId);
        if (parentFbo == session->resources.renderTargets.end()
                || parentTexture == session->resources.textures.end()) {
            setLastError("Parent render target disappeared from the active stack"); return false;
        }
        restoreFramebuffer = parentFbo->second;
        restoreWidth = static_cast<int32_t>(parentTexture->second.width);
        restoreHeight = static_cast<int32_t>(parentTexture->second.height);
    }
    if (!session->renderer->restoreRenderTarget(restoreFramebuffer,
            restoreWidth, restoreHeight)) {
        return false;
    }
    session->renderTargetStack.pop_back();
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_set_sampling(
        WlcSessionId id, WlcTextureId handle, int32_t minFilter,
        int32_t magFilter, int32_t wrapS, int32_t wrapT) {
    clearLastError();
    if ((minFilter != 0 && minFilter != 1) ||
            (magFilter != 0 && magFilter != 1) ||
            wrapS < 0 || wrapS > 2 || wrapT < 0 || wrapT > 2) {
        setLastError("Invalid texture sampling mode; filters must be 0..1 and wraps 0..2");
        return false;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for texture sampling update");
        return false;
    }
    if (session->frameActive) {
        setLastError("Texture sampling cannot change during an active compositor frame");
        return false;
    }
    auto it = session->resources.textures.find(handle);
    if (it == session->resources.textures.end()) {
        setLastError("Unknown independent texture handle for sampling update");
        return false;
    }
    it->second.sampling = {
        static_cast<WlcTextureFilter>(minFilter),
        static_cast<WlcTextureFilter>(magFilter),
        static_cast<WlcTextureWrap>(wrapS),
        static_cast<WlcTextureWrap>(wrapT)
    };
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_upload_format(WlcSessionId id, WlcTextureId handle, const uint8_t* pixels, uint32_t width, uint32_t height, WlcPixelFormat format) {
    clearLastError();
    if (format < WLC_PIXEL_FORMAT_RGBA8 || format > WLC_PIXEL_FORMAT_RG8) {
        setLastError("Unsupported texture pixel format; expected RGBA8(0), RGB8(1), R8(2) or RG8(3)");
        return false;
    }
    const uint32_t bytesPerPixel = pixelFormatBytesPerPixel(format);
    if (bytesPerPixel == 0) {
        setLastError("Unsupported texture pixel format; expected RGBA8(0), RGB8(1), R8(2) or RG8(3)");
        return false;
    }
    const uint64_t bytes = static_cast<uint64_t>(width)
            * static_cast<uint64_t>(height) * bytesPerPixel;
    if (!pixels || !width || !height || width > 8192 || height > 8192 || bytes > kMaxTextureBytes) {
        setLastError("Invalid independent texture dimensions or pixel-format byte size");
        return false;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) { setLastError("Invalid session or thread for texture upload"); return false; }
    if (session->frameActive) { setLastError("Texture upload is not allowed during an active compositor frame"); return false; }
    auto it = session->resources.textures.find(handle);
    if (it == session->resources.textures.end()) { setLastError("Unknown independent texture handle"); return false; }
    if (session->resources.renderTargets.find(handle) != session->resources.renderTargets.end()) {
        setLastError("Render-target storage cannot be replaced by a pixel upload");
        return false;
    }
    if (!session->renderer->supportsPixelFormat(format)) {
        setLastError("R8/RG8 texture formats require an OpenGL ES 3 context");
        return false;
    }
    if (platformMakeCurrent(session) == false) { setPlatformError(session, "Platform make-current during texture upload failed"); return false; }
    TextureResource& texture = it->second;
    const bool sameStorage = texture.width == width && texture.height == height && texture.format == static_cast<int32_t>(format);
    if (!sameStorage && !session->resources.can_replace_storage(
            texture.bytes, bytes, kMaxSessionTextureBytes)) {
        setLastError("Session GPU texture budget exceeded (128 MiB including pooled render targets)");
        return false;
    }
    double gpuUploadMs = 0.0;
    if (!session->renderer->uploadTexture(texture.backendTexture, pixels,
            width, height, format, sameStorage, &gpuUploadMs)) {
        return false;
    }
    if (sameStorage) {
        logError("PERF: native_texture_subimage=%.3fms size=%ux%u format=%d",
                gpuUploadMs, width, height, static_cast<int>(format));
        ++texture.updates;
    } else {
        logError("PERF: native_texture_storage_and_upload=%.3fms size=%ux%u format=%d",
                gpuUploadMs, width, height, static_cast<int>(format));
        session->resources.replace_storage(texture.bytes, bytes);
        texture.bytes = bytes;
        texture.width = width;
        texture.height = height;
        texture.format = static_cast<int32_t>(format);
        ++texture.allocations;
    }
    return true;
}
extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_upload(WlcSessionId id, WlcTextureId handle, const uint8_t* pixels, uint32_t width, uint32_t height) {
    return wlc_graphics_texture_upload_format(id, handle, pixels, width, height, WLC_PIXEL_FORMAT_RGBA8);
}


extern "C" bool wlc_graphics_internal_execute_effects(
        WlcSessionId id, WlcTextureId sourceHandle, WlcTextureId outputHandle,
        const int32_t* passTypes, const float* passParameters,
        uint32_t passCount) {
    clearLastError();
    if (sourceHandle == 0 || outputHandle == 0 || sourceHandle == outputHandle
            || passTypes == nullptr || passParameters == nullptr
            || passCount == 0 || passCount > WLC_EFFECTS_MAX_PASSES) {
        setLastError("Invalid Effects chain arguments");
        return false;
    }

    // Stable built-in IDs: 0 normal, 1 tint, 2 gaussian_blur, 3 color_adjust.
    // Color Adjust packs brightness, contrast, saturation; slot four is reserved.
    static const char* const passIds[] = {"normal", "tint", "gaussian_blur", "color_adjust"};
    static const uint32_t parameterCounts[] = {0, 4, 1, 3};
    WlcEffectsPass passes[WLC_EFFECTS_MAX_PASSES]{};
    float values[WLC_EFFECTS_MAX_PASSES][4]{};
    for (uint32_t i = 0; i < passCount; ++i) {
        const int32_t type = passTypes[i];
        if (type < 0 || type >= static_cast<int32_t>(
                sizeof(passIds) / sizeof(passIds[0]))) {
            setLastError("Effects chain contains an unsupported built-in pass type");
            return false;
        }
        const uint32_t count = parameterCounts[type];
        for (uint32_t parameter = 0; parameter < count; ++parameter) {
            const float value = passParameters[i * 4U + parameter];
            if (!std::isfinite(value)) {
                setLastError("Effects chain parameters must be finite");
                return false;
            }
            values[i][parameter] = value;
        }
        if (type == 1) {
            for (uint32_t channel = 0; channel < 4; ++channel) {
                if (values[i][channel] < 0.0f || values[i][channel] > 1.0f) {
                    setLastError("Tint parameters must be within [0, 1]");
                    return false;
                }
            }
        } else if (type == 2) {
            if (values[i][0] < 1.0f || values[i][0] > 24.0f
                    || std::floor(values[i][0]) != values[i][0]) {
                setLastError("Gaussian Blur radius must be an integer from 1 to 24");
                return false;
            }
        } else if (type == 3) {
            if (values[i][0] < -1.0f || values[i][0] > 1.0f
                    || values[i][1] < 0.0f || values[i][1] > 2.0f
                    || values[i][2] < 0.0f || values[i][2] > 2.0f) {
                setLastError("Color Adjust requires brightness [-1,1], contrast [0,2], saturation [0,2]");
                return false;
            }
        }
        passes[i] = {
            passIds[type], 1,
            count == 0 ? nullptr : values[i],
            count,
            type == 2 ? 1U : 0U
        };
    }

    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (session == nullptr || session->renderer == nullptr
            || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for Effects chain execution");
        return false;
    }
    if (session->frameActive || !session->renderTargetStack.empty()) {
        setLastError("Effects chain execution requires no active frame or nested render target");
        return false;
    }
    auto source = session->resources.textures.find(sourceHandle);
    auto output = session->resources.textures.find(outputHandle);
    auto outputFramebuffer = session->resources.renderTargets.find(outputHandle);
    if (source == session->resources.textures.end()
            || output == session->resources.textures.end()
            || outputFramebuffer == session->resources.renderTargets.end()
            || !output->second.isRenderTarget
            || source->second.width == 0 || source->second.height == 0
            || source->second.width > 4096 || source->second.height > 4096
            || source->second.format != WLC_PIXEL_FORMAT_RGBA8
            || output->second.format != WLC_PIXEL_FORMAT_RGBA8
            || source->second.width != output->second.width
            || source->second.height != output->second.height
            || source->second.backendTexture == output->second.backendTexture) {
        setLastError("Effects require an RGBA8 source and a distinct same-size output render target");
        return false;
    }

    const int32_t parentWidth = platformWidth(session);
    const int32_t parentHeight = platformHeight(session);
    if (parentWidth <= 0 || parentHeight <= 0) {
        setLastError("Effects parent surface has invalid dimensions");
        return false;
    }
    if (!platformMakeCurrent(session)) {
        setPlatformError(session, "Platform make-current during Effects execution failed");
        return false;
    }

    const WlcRendererTarget target{
        output->second.backendTexture, outputFramebuffer->second
    };
    const WlcEffectsExecutionResult result = session->renderer->executeEffects(
            source->second.backendTexture, source->second.width, source->second.height,
            source->second.isRenderTarget, passes, passCount, session,
            acquireEffectsTarget, releaseEffectsTarget,
            target, 0, parentWidth, parentHeight);
    if (result.status != WlcEffectsResult::Success
            || result.outputTexture != target.texture) {
        if (getLastError().empty()) setLastError("Renderer Effects chain execution failed");
        return false;
    }
    ++output->second.updates;
    return true;
}

bool wlc_graphics_internal_register_custom_shader(
        WlcSessionId id, const WlcCustomShaderDescriptor& descriptor,
        WlcCustomShaderId* output) {
    clearLastError();
    if (output != nullptr) *output = 0;
    if (output == nullptr) {
        setLastError("Custom shader registration output is null");
        return false;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (session == nullptr || session->renderer == nullptr
            || session->ownerThread != std::this_thread::get_id()
            || session->frameActive || !session->renderTargetStack.empty()) {
        setLastError("Custom shader registration requires an idle owning render session");
        return false;
    }
    WlcCustomShaderBackend* customBackend = customShaderBackend(session);
    if (customBackend == nullptr
            || !customBackend->registerCustomShader(descriptor, output)) {
        setLastError("Custom shader descriptor registration failed");
        return false;
    }
    return true;
}

bool wlc_graphics_internal_has_custom_shader(
        WlcSessionId id, WlcCustomShaderId shaderId, uint32_t revision) {
    clearLastError();
    if (shaderId == 0 || revision == 0) return false;
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (session == nullptr || session->renderer == nullptr
            || session->ownerThread != std::this_thread::get_id()) return false;
    WlcCustomShaderBackend* customBackend = customShaderBackend(session);
    const WlcCustomShaderDescriptor* descriptor = customBackend == nullptr
            ? nullptr : customBackend->findCustomShader(shaderId);
    return descriptor != nullptr && descriptor->revision == revision;
}

bool wlc_graphics_internal_unregister_custom_shader(
        WlcSessionId id, WlcCustomShaderId shaderId) {
    clearLastError();
    if (shaderId == 0) return false;
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (session == nullptr || session->renderer == nullptr
            || session->ownerThread != std::this_thread::get_id()
            || session->frameActive || !session->renderTargetStack.empty()) {
        setLastError("Custom shader release requires an idle owning render session");
        return false;
    }
    if (!platformMakeCurrent(session)) {
        setPlatformError(session, "Platform make-current during custom shader release failed");
        return false;
    }
    WlcCustomShaderBackend* customBackend = customShaderBackend(session);
    if (customBackend == nullptr || !customBackend->unregisterCustomShader(shaderId)) {
        setLastError("Custom shader descriptor release failed");
        return false;
    }
    return true;
}

bool wlc_graphics_internal_execute_custom_shader(
        WlcSessionId id, WlcTextureId sourceHandle, WlcTextureId outputHandle,
        WlcCustomShaderId shaderId, uint32_t revision, bool hasSnapshot,
        const WlcCustomShaderParameterValue* values, uint32_t valueCount) {
    clearLastError();
    if (sourceHandle == 0 || outputHandle == 0 || sourceHandle == outputHandle
            || shaderId == 0 || revision == 0
            || valueCount > WlcCustomShaderRegistry::kMaxParameterCount
            || (valueCount != 0 && values == nullptr)) {
        setLastError("Invalid custom shader Effects arguments");
        return false;
    }

    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (session == nullptr || session->renderer == nullptr
            || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for custom shader execution");
        return false;
    }
    if (session->frameActive || !session->renderTargetStack.empty()) {
        setLastError("Custom shader execution requires no active frame or nested render target");
        return false;
    }
    WlcCustomShaderBackend* customBackend = customShaderBackend(session);
    const WlcCustomShaderDescriptor* descriptor = customBackend == nullptr
            ? nullptr : customBackend->findCustomShader(shaderId);
    if (descriptor == nullptr || descriptor->revision != revision
            || (hasSnapshot && valueCount == 0 && !descriptor->parameters.empty())
            || (!hasSnapshot && (values != nullptr || valueCount != 0))) {
        setLastError("Custom shader ID, descriptor revision, or snapshot presence is invalid");
        return false;
    }

    auto source = session->resources.textures.find(sourceHandle);
    auto output = session->resources.textures.find(outputHandle);
    auto outputFramebuffer = session->resources.renderTargets.find(outputHandle);
    if (source == session->resources.textures.end()
            || output == session->resources.textures.end()
            || outputFramebuffer == session->resources.renderTargets.end()
            || !output->second.isRenderTarget
            || source->second.width == 0 || source->second.height == 0
            || source->second.width > 4096 || source->second.height > 4096
            || source->second.format != WLC_PIXEL_FORMAT_RGBA8
            || output->second.format != WLC_PIXEL_FORMAT_RGBA8
            || source->second.width != output->second.width
            || source->second.height != output->second.height
            || source->second.backendTexture == output->second.backendTexture) {
        setLastError("Custom shader requires an RGBA8 source and a distinct same-size output render target");
        return false;
    }

    const int32_t parentWidth = platformWidth(session);
    const int32_t parentHeight = platformHeight(session);
    if (parentWidth <= 0 || parentHeight <= 0) {
        setLastError("Custom shader parent surface has invalid dimensions");
        return false;
    }
    if (!platformMakeCurrent(session)) {
        setPlatformError(session, "Platform make-current during custom shader execution failed");
        return false;
    }

    const WlcEffectsPass pass{
        descriptor->id.c_str(), descriptor->revision,
        nullptr, 0, 0, shaderId, values, valueCount
    };
    const WlcRendererTarget target{
        output->second.backendTexture, outputFramebuffer->second
    };
    const WlcEffectsExecutionResult result = session->renderer->executeEffects(
            source->second.backendTexture, source->second.width, source->second.height,
            source->second.isRenderTarget, &pass, 1, session,
            acquireEffectsTarget, releaseEffectsTarget,
            target, 0, parentWidth, parentHeight);
    if (result.status != WlcEffectsResult::Success
            || result.outputTexture != target.texture) {
        if (getLastError().empty()) setLastError("Renderer custom shader pass execution failed");
        return false;
    }
    ++output->second.updates;
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_blur(
        WlcSessionId id, WlcTextureId handle, int32_t radius) {
    clearLastError();
    const auto blurTotalStart = std::chrono::steady_clock::now();
    if (radius < 1 || radius > 24) {
        setLastError("Gaussian blur radius must be between 1 and 24 pixels");
        return false;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for texture blur");
        return false;
    }
    if (session->frameActive) {
        setLastError("Texture blur is not allowed during an active compositor frame");
        return false;
    }
    auto it = session->resources.textures.find(handle);
    if (it == session->resources.textures.end() || it->second.width == 0
            || it->second.format != WLC_PIXEL_FORMAT_RGBA8
            || session->resources.renderTargets.find(handle) != session->resources.renderTargets.end()) {
        setLastError("Gaussian blur requires an uploaded RGBA8 independent texture");
        return false;
    }
    const auto makeCurrentStart = std::chrono::steady_clock::now();
    if (platformMakeCurrent(session) == false) {
        setPlatformError(session, "Platform make-current during Gaussian blur failed");
        return false;
    }
    const double makeCurrentMs = std::chrono::duration<double, std::milli>(
            std::chrono::steady_clock::now() - makeCurrentStart).count();
    const auto pipelineStart = std::chrono::steady_clock::now();
    if (!session->renderer->prepareBlur()) return false;
    const double pipelineMs = std::chrono::duration<double, std::milli>(
            std::chrono::steady_clock::now() - pipelineStart).count();
    const auto scratchStart = std::chrono::steady_clock::now();

    const uint32_t width = it->second.width;
    const uint32_t height = it->second.height;
    const uint64_t bytes = static_cast<uint64_t>(width) * height * 4ULL;
    if (bytes > kMaxTextureBytes) {
        setLastError("Gaussian blur scratch target exceeds the 64 MiB limit");
        return false;
    }
    if (session->blurScratchWidth != width || session->blurScratchHeight != height) {
        session->resources.release_active_bytes(session->blurScratchBytes);
        session->blurScratchBytes = 0;
        session->blurScratchWidth = 0;
        session->blurScratchHeight = 0;
        if (!session->resources.can_fit(bytes, kMaxSessionTextureBytes)) {
            setLastError("Session GPU texture budget exceeded by Gaussian blur scratch target");
            return false;
        }
        if (!session->renderer->prepareBlurScratch(width, height)) {
            return false;
        }
        session->blurScratchBytes = bytes;
        session->blurScratchWidth = width;
        session->blurScratchHeight = height;
        session->resources.add_active_bytes(bytes);
    }

    const double scratchMs = std::chrono::duration<double, std::milli>(
            std::chrono::steady_clock::now() - scratchStart).count();
    WlcRendererBlurTimings blurTimings{};
    if (!session->renderer->blurTexture(it->second.backendTexture, width, height, radius,
            platformWidth(session), platformHeight(session), &blurTimings)) {
        return false;
    }
    ++it->second.updates;
    const double totalMs = std::chrono::duration<double, std::milli>(
            std::chrono::steady_clock::now() - blurTotalStart).count();
    logError("PERF: native_blur total=%.3fms make_current=%.3fms pipeline=%.3fms "
            "scratch=%.3fms program=%.3fms passes=%.3fms size=%ux%u radius=%d iterations=%d",
            totalMs, makeCurrentMs, pipelineMs, scratchMs, blurTimings.programMs,
            blurTimings.passesMs, width, height, radius, blurTimings.iterations);
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw(WlcSessionId id, WlcTextureId handle) {
    clearLastError(); std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) { setLastError("Invalid session or thread for texture draw"); return false; }
    if (session->frameActive) { setLastError("Fullscreen texture draw is not allowed during an active compositor frame"); return false; }
    auto it = session->resources.textures.find(handle);
    if (it == session->resources.textures.end() || !it->second.width) { setLastError("Unknown or empty independent texture handle"); return false; }
    if (platformMakeCurrent(session) == false) { setPlatformError(session, "Platform make-current during texture draw failed"); return false; }
    return drawTextureOnSession(session, it->second.backendTexture,
            it->second.sampling, it->second.isRenderTarget);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_frame_begin(
        WlcSessionId id, float red, float green, float blue, float alpha) {
    clearLastError();
    if (!validChannel(red) || !validChannel(green) || !validChannel(blue) || !validChannel(alpha)) {
        setLastError("Invalid compositor clear color");
        return false;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for frame begin");
        return false;
    }
    if (session->frameActive) {
        setLastError("A compositor frame is already active");
        return false;
    }
    if (platformMakeCurrent(session) == false) {
        setPlatformError(session, "Platform make-current during frame begin failed");
        return false;
    }
    const int32_t width = platformWidth(session);
    const int32_t height = platformHeight(session);
    if (width <= 0 || height <= 0) {
        setLastError("Render surface has invalid dimensions");
        return false;
    }
    session->renderTargetStack.clear();
    if (!session->renderer->beginFrame(width, height, red, green, blue, alpha)) {
        return false;
    }
    session->frameActive = true;
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region(
        WlcSessionId id, WlcTextureId handle, float x, float y, float width, float height,
        float rotationRadians, float opacity) {
    return wlc_graphics_texture_draw_region_uv(id, handle, x, y, width, height,
            rotationRadians, opacity, 0.0f, 0.0f, 1.0f, 1.0f);
}

static bool drawTextureRegionUvTintMultiMask(
        WlcSessionId id, WlcTextureId handle, WlcTextureId maskHandle, WlcTextureId maskHandle2,
        int maskMode, int maskMode2, int combineMode, int channelMode, int blendMode,
        float x, float y, float width, float height,
        float rotationRadians, float pivotX, float pivotY, float opacity,
        float red, float green, float blue, float tintAlpha,
        float u0, float v0, float u1, float v1) {
    clearLastError();
    if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(width) ||
            !std::isfinite(height) || !std::isfinite(rotationRadians) ||
            !std::isfinite(pivotX) || !std::isfinite(pivotY) || pivotX < 0.0f || pivotX > 1.0f ||
            pivotY < 0.0f || pivotY > 1.0f || !validChannel(opacity) || !validChannel(red) || !validChannel(green) ||
            !validChannel(blue) || !validChannel(tintAlpha) || maskMode < 0 || maskMode > 3
            || channelMode < 0 || channelMode > 4 || maskMode2 < 0 || maskMode2 > 3
            || combineMode < 0 || combineMode > 3 || blendMode < 0 || blendMode > 3 ||
            !std::isfinite(u0) || !std::isfinite(v0) ||
            !std::isfinite(u1) || !std::isfinite(v1) || u0 < 0.0f || v0 < 0.0f ||
            u1 > 1.0f || v1 > 1.0f || u1 <= u0 || v1 <= v0 ||
            x < 0.0f || y < 0.0f || width <= 0.0f || height <= 0.0f ||
            x + width > 1.0f || y + height > 1.0f) {
        setLastError("Invalid compositor bounds, rotation, pivot, opacity, or normalized atlas UV rectangle");
        return false;
    }
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for compositor layer draw");
        return false;
    }
    if (!session->frameActive) {
        setLastError("Compositor layer draw requires an active frame");
        return false;
    }
    auto it = session->resources.textures.find(handle);
    if (it == session->resources.textures.end() || !it->second.width || !it->second.height) {
        setLastError("Unknown or empty texture handle for compositor layer draw");
        return false;
    }
    auto maskIt = session->resources.textures.end();
    if (maskHandle != 0) {
        maskIt = session->resources.textures.find(maskHandle);
        if (maskIt == session->resources.textures.end() || !maskIt->second.width || !maskIt->second.height) {
            setLastError("Unknown or empty mask texture handle for compositor layer draw");
            return false;
        }
    }
    auto maskIt2 = session->resources.textures.end();
    if (maskHandle2 != 0) {
        maskIt2 = session->resources.textures.find(maskHandle2);
        if (maskIt2 == session->resources.textures.end() || !maskIt2->second.width || !maskIt2->second.height) {
            setLastError("Unknown or empty second mask texture handle for compositor layer draw");
            return false;
        }
    }
    WlcCompositorDrawPacketInput packetInput{};
    packetInput.geometry.x = x;
    packetInput.geometry.y = y;
    packetInput.geometry.width = width;
    packetInput.geometry.height = height;
    packetInput.geometry.rotationRadians = rotationRadians;
    packetInput.geometry.pivotX = pivotX;
    packetInput.geometry.pivotY = pivotY;
    packetInput.geometry.u0 = u0;
    packetInput.geometry.v0 = v0;
    packetInput.geometry.u1 = u1;
    packetInput.geometry.v1 = v1;
    packetInput.geometry.flipV = it->second.isRenderTarget;
    packetInput.mask.firstEnabled = maskHandle != 0;
    packetInput.mask.secondEnabled = maskHandle2 != 0;
    packetInput.mask.firstMode = maskMode;
    packetInput.mask.secondMode = maskMode2;
    packetInput.mask.combineMode = combineMode;
    packetInput.mask.channelMode = channelMode;
    packetInput.blendMode = blendMode;
    packetInput.sourcePremultiplied = it->second.isRenderTarget;
    packetInput.destinationIsRenderTarget = !session->renderTargetStack.empty();
    packetInput.opacity = opacity;
    packetInput.tintRed = red;
    packetInput.tintGreen = green;
    packetInput.tintBlue = blue;
    packetInput.tintAlpha = tintAlpha;
    WlcCompositorDrawPacket drawPacket{};
    if (!wlc_compositor_build_draw_packet(packetInput, &drawPacket)) {
        setLastError("Unable to resolve compositor draw packet");
        return false;
    }

    WlcCompositorDrawResources resources{};
    resources.source = {it->second.backendTexture, it->second.sampling};
    if (maskHandle != 0) {
        resources.firstMask = {maskIt->second.backendTexture, maskIt->second.sampling};
    }
    if (maskHandle2 != 0) {
        resources.secondMask = {maskIt2->second.backendTexture, maskIt2->second.sampling};
    }

    if (resources.source.object == 0) {
        setLastError("Compositor draw rejected: source backend texture handle is zero");
        return false;
    }
    if ((packetInput.mask.firstEnabled && resources.firstMask.object == 0)
            || (packetInput.mask.secondEnabled && resources.secondMask.object == 0)) {
        setLastError("Compositor draw rejected: enabled mask has a zero backend texture handle");
        return false;
    }
    if (!platformMakeCurrent(session)) {
        setPlatformError(session, "Platform make-current during compositor layer draw failed");
        return false;
    }
    if (!session->renderer->drawCompositorPacket(drawPacket, resources)) {
        if (getLastError().empty()) {
            char message[160] = {};
            std::snprintf(message, sizeof(message),
                    "Renderer rejected compositor draw without a diagnostic (channelMode=%d)",
                    channelMode);
            setLastError(message);
            logError("%s", message);
        }
        return false;
    }
    return true;
}

static bool drawTextureRegionUvTintMaskPivot(
        WlcSessionId id, WlcTextureId handle, WlcTextureId maskHandle, int maskMode, int channelMode,
        float x, float y, float width, float height, float rotationRadians, float pivotX, float pivotY,
        float opacity, float red, float green, float blue, float tintAlpha,
        float u0, float v0, float u1, float v1) {
    return drawTextureRegionUvTintMultiMask(id, handle, maskHandle, 0, maskMode, 0, 0, channelMode, 0,
            x, y, width, height, rotationRadians, pivotX, pivotY, opacity,
            red, green, blue, tintAlpha, u0, v0, u1, v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_uv_tint_mask(
        WlcSessionId id, WlcTextureId handle, WlcTextureId maskHandle, int maskMode,
        float x, float y, float width, float height,
        float rotationRadians, float opacity, float red, float green, float blue, float tintAlpha,
        float u0, float v0, float u1, float v1) {
    return drawTextureRegionUvTintMaskPivot(id, handle, maskHandle, maskMode, 0,
            x, y, width, height, rotationRadians, 0.5f, 0.5f, opacity,
            red, green, blue, tintAlpha, u0, v0, u1, v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_multi_mask(
        WlcSessionId id, WlcTextureId textureHandle, WlcTextureId mask1Handle, WlcTextureId mask2Handle,
        int32_t mask1Channel, int32_t mask2Channel, int32_t combineMode, int32_t channelMode,
        float x, float y, float width, float height, float rotationRadians, float opacity,
        float u0, float v0, float u1, float v1) {
    if (channelMode < 0 || channelMode > 4 || mask1Channel < 0 || mask1Channel > 3
            || mask2Channel < 0 || mask2Channel > 3 || combineMode < 0 || combineMode > 3
            || mask1Handle == 0 || mask2Handle == 0 || mask1Handle == mask2Handle) {
        setLastError("Invalid multi-mask handles, channel selection, or combine mode");
        return false;
    }
    return drawTextureRegionUvTintMultiMask(id, textureHandle, mask1Handle, mask2Handle,
            mask1Channel, mask2Channel, combineMode, channelMode, 0,
            x, y, width, height, rotationRadians, 0.5f, 0.5f, opacity,
            1.0f, 1.0f, 1.0f, 1.0f, u0, v0, u1, v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_blend(
        WlcSessionId id, WlcTextureId textureHandle, int32_t blendMode,
        float x, float y, float width, float height, float rotationRadians, float opacity) {
    if (blendMode < 0 || blendMode > 3) {
        setLastError("Invalid compositor blend mode; expected 0..3");
        return false;
    }
    return drawTextureRegionUvTintMultiMask(id, textureHandle, 0, 0, 0, 0, 0, 0, blendMode,
            x, y, width, height, rotationRadians, 0.5f, 0.5f, opacity,
            1.0f, 1.0f, 1.0f, 1.0f, 0.0f, 0.0f, 1.0f, 1.0f);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_channels(
        WlcSessionId id, WlcTextureId textureHandle, WlcTextureId maskHandle,
        int32_t channelMode, int32_t maskChannel,
        float x, float y, float width, float height, float rotationRadians, float opacity,
        float u0, float v0, float u1, float v1) {
    if (channelMode < 0 || channelMode > 4 || maskChannel < 0 || maskChannel > 3) {
        setLastError("Invalid channel interpretation; channelMode must be 0..4 and maskChannel must be 0..3");
        return false;
    }
    return drawTextureRegionUvTintMaskPivot(id, textureHandle, maskHandle, maskChannel, channelMode,
            x, y, width, height, rotationRadians, 0.5f, 0.5f, opacity,
            1.0f, 1.0f, 1.0f, 1.0f, u0, v0, u1, v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_pivot(
        WlcSessionId id, WlcTextureId textureHandle,
        float x, float y, float width, float height, float rotationRadians,
        float opacity, float pivotX, float pivotY) {
    return drawTextureRegionUvTintMaskPivot(id, textureHandle, 0, 0, 0,
            x, y, width, height, rotationRadians, pivotX, pivotY, opacity,
            1.0f, 1.0f, 1.0f, 1.0f, 0.0f, 0.0f, 1.0f, 1.0f);
}


extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_fit(
        WlcSessionId id, WlcTextureId handle, float x, float y, float width, float height,
        float rotationRadians, float opacity, int fitMode) {
    clearLastError();
    if (fitMode < 0 || fitMode > 2 || !std::isfinite(x) || !std::isfinite(y) ||
            !std::isfinite(width) || !std::isfinite(height) ||
            !std::isfinite(rotationRadians) || !validChannel(opacity) ||
            x < 0.0f || y < 0.0f || width <= 0.0f || height <= 0.0f ||
            x + width > 1.0f || y + height > 1.0f) {
        setLastError("Invalid image-fit mode, compositor bounds, rotation, or opacity");
        return false;
    }
    uint32_t sourceWidth = 0, sourceHeight = 0;
    int32_t viewportWidth = 0, viewportHeight = 0;
    {
        std::lock_guard<std::mutex> lock(gSessionsMutex);
        RenderSession* session = findSessionLocked(id);
        if (!session || session->ownerThread != std::this_thread::get_id()) {
            setLastError("Invalid session or thread for image-fit draw");
            return false;
        }
        auto it = session->resources.textures.find(handle);
        if (it == session->resources.textures.end() || !it->second.width || !it->second.height) {
            setLastError("Unknown or empty texture handle for image-fit draw");
            return false;
        }
        sourceWidth = it->second.width;
        sourceHeight = it->second.height;
        viewportWidth = platformWidth(session);
        viewportHeight = platformHeight(session);
    }
    if (viewportWidth <= 0 || viewportHeight <= 0) {
        setLastError("Render surface has invalid dimensions for image-fit draw");
        return false;
    }
    float drawX=x, drawY=y, drawWidth=width, drawHeight=height;
    float u0=0.0f, v0=0.0f, u1=1.0f, v1=1.0f;
    const float sourceAspect=static_cast<float>(sourceWidth)/static_cast<float>(sourceHeight);
    const float targetAspect=(width*static_cast<float>(viewportWidth))/(height*static_cast<float>(viewportHeight));
    if (fitMode==1) {
        if (sourceAspect>targetAspect) {
            drawHeight=width*static_cast<float>(viewportWidth)/(sourceAspect*static_cast<float>(viewportHeight));
            drawY=y+(height-drawHeight)*0.5f;
        } else {
            drawWidth=height*sourceAspect*static_cast<float>(viewportHeight)/static_cast<float>(viewportWidth);
            drawX=x+(width-drawWidth)*0.5f;
        }
    } else if (fitMode==2) {
        if (sourceAspect>targetAspect) {
            const float visible=targetAspect/sourceAspect, inset=(1.0f-visible)*0.5f;
            u0=inset; u1=1.0f-inset;
        } else {
            const float visible=sourceAspect/targetAspect, inset=(1.0f-visible)*0.5f;
            v0=inset; v1=1.0f-inset;
        }
    }
    return drawTextureRegionUvTintMaskPivot(id,handle,0,0,0,drawX,drawY,drawWidth,drawHeight,
            rotationRadians,0.5f,0.5f,opacity,1.0f,1.0f,1.0f,1.0f,u0,v0,u1,v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_uv_tint(
        WlcSessionId id, WlcTextureId handle, float x, float y, float width, float height,
        float rotationRadians, float opacity, float red, float green, float blue, float tintAlpha,
        float u0, float v0, float u1, float v1) {
    return wlc_graphics_texture_draw_region_uv_tint_mask(id, handle, 0, 0, x, y, width, height,
            rotationRadians, opacity, red, green, blue, tintAlpha, u0, v0, u1, v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_uv(
        WlcSessionId id, WlcTextureId handle, float x, float y, float width, float height,
        float rotationRadians, float opacity, float u0, float v0, float u1, float v1) {
    return wlc_graphics_texture_draw_region_uv_tint_mask(id, handle, 0, 0, x, y, width, height,
            rotationRadians, opacity, 1.0f, 1.0f, 1.0f, 1.0f, u0, v0, u1, v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_tint(
        WlcSessionId id, WlcTextureId handle, float x, float y, float width, float height,
        float rotationRadians, float opacity, float red, float green, float blue, float tintAlpha) {
    return wlc_graphics_texture_draw_region_uv_tint_mask(id, handle, 0, 0, x, y, width, height,
            rotationRadians, opacity, red, green, blue, tintAlpha, 0.0f, 0.0f, 1.0f, 1.0f);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_draw_region_mask(
        WlcSessionId id, WlcTextureId textureHandle, WlcTextureId maskHandle,
        float x, float y, float width, float height, float rotationRadians,
        float opacity, float u0, float v0, float u1, float v1, int maskMode) {
    return wlc_graphics_texture_draw_region_uv_tint_mask(id, textureHandle, maskHandle, maskMode,
            x, y, width, height, rotationRadians, opacity, 1.0f, 1.0f, 1.0f, 1.0f,
            u0, v0, u1, v1);
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_frame_end(WlcSessionId id) {
    clearLastError();
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) {
        setLastError("Invalid session or thread for frame end");
        return false;
    }
    if (!session->frameActive) {
        setLastError("No active compositor frame to present");
        return false;
    }
    if (!session->renderTargetStack.empty()) {
        setLastError("Cannot present while a render target is still active");
        return false;
    }
    session->renderer->preparePresent();
    const bool swapped = platformSwapBuffers(session);
    session->frameActive = false;
    if (!swapped) {
        setPlatformError(session, "Platform swap after compositor frame failed");
        return false;
    }
    session->renderer->finishPresent();
    return true;
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_delete(WlcSessionId id, WlcTextureId handle) {
    clearLastError(); std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) { setLastError("Invalid session or thread for texture delete"); return false; }
    if (session->frameActive) { setLastError("Texture deletion is not allowed during an active compositor frame"); return false; }
    auto it = session->resources.textures.find(handle);
    if (it == session->resources.textures.end()) { setLastError("Unknown independent texture handle"); return false; }
    if (platformMakeCurrent(session) == false) { setPlatformError(session, "Platform make-current during texture delete failed"); return false; }
    auto framebuffer = session->resources.renderTargets.find(handle);
    if (framebuffer != session->resources.renderTargets.end() && it->second.isRenderTarget) {
        RenderTargetPoolEntry pooled;
        pooled.textureHandle = it->second.backendTexture;
        pooled.framebufferHandle = framebuffer->second;
        pooled.width = it->second.width;
        pooled.height = it->second.height;
        pooled.bytes = it->second.bytes;
        if (!session->resources.cache_render_target(
                pooled, 4, 32ULL * 1024ULL * 1024ULL)) {
            if (!session->renderer->destroyRenderTarget(
                    {it->second.backendTexture, framebuffer->second})) return false;
        }
        session->resources.renderTargets.erase(framebuffer);
    } else if (it->second.backendTexture) {
        if (!session->renderer->destroyTextures(&it->second.backendTexture, 1)) return false;
    }
    session->resources.release_active_bytes(it->second.bytes);
    session->resources.textures.erase(it);
    gLiveIndependentTextures.fetch_sub(1);
    return true;
}

extern "C" WLC_GRAPHICS_API uint64_t wlc_graphics_live_texture_count(void) {
    return gLiveIndependentTextures.load();
}

extern "C" WLC_GRAPHICS_API uint32_t wlc_graphics_texture_count(WlcSessionId id) {
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) return 0;
    return static_cast<uint32_t>(session->resources.textures.size());
}

extern "C" WLC_GRAPHICS_API bool wlc_graphics_texture_get_stats(WlcSessionId id, WlcTextureId handle, uint32_t* width, uint32_t* height, uint64_t* allocations, uint64_t* updates) {
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (!session || session->ownerThread != std::this_thread::get_id()) { setLastError("Invalid session or thread for texture stats"); return false; }
    auto it = session->resources.textures.find(handle);
    if (it == session->resources.textures.end()) { setLastError("Unknown independent texture handle"); return false; }
    if (width) *width = it->second.width;
    if (height) *height = it->second.height;
    if (allocations) *allocations = it->second.allocations;
    if (updates) *updates = it->second.updates;
    return true;
}
extern "C" WLC_GRAPHICS_API uint32_t wlc_graphics_active_session_count(void) {
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    return static_cast<uint32_t>(gSessions.size());
}


extern "C" void wlc_graphics_internal_set_logger(
        WlcGraphicsLogCallback callback) {
    gLogCallback.store(callback);
}

extern "C" void wlc_graphics_internal_set_last_error(const char* message) {
    setLastError(message);
}
extern "C" void wlc_graphics_internal_get_last_error(char* output, size_t capacity) {
    if (output == nullptr || capacity == 0) return;
    const std::string message = getLastError();
    std::snprintf(output, capacity, "%s", message.c_str());
}
extern "C" uint32_t wlc_graphics_internal_session_state(WlcSessionId id) {
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionAnyLocked(id);
    return session == nullptr ? static_cast<uint32_t>(WLC_GRAPHICS_SESSION_UNKNOWN)
                              : static_cast<uint32_t>(session->state);
}

extern "C" bool wlc_graphics_internal_session_stats(
        WlcSessionId id, char* output, size_t capacity) {
    if (output == nullptr || capacity == 0) return false;
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (session == nullptr) return false;
    uint64_t activeRenderTargetBytes = 0;
    for (const auto& entry : session->resources.textures) {
        if (entry.second.isRenderTarget) activeRenderTargetBytes += entry.second.bytes;
    }
    const uint64_t committedBytes = session->resources.textureBytes
            + session->resources.renderTargetPoolBytes;
    std::snprintf(output, capacity,
            "allocations=%llu updates=%llu size=%ux%u active_texture_count=%llu active_texture_bytes=%llu rt_active_count=%llu rt_active_render_target_bytes=%llu rt_allocations=%llu rt_reuses=%llu rt_pool_misses=%llu rt_pool_rejections=%llu rt_pool_count=%llu rt_pool_bytes=%llu gpu_committed_bytes=%llu gpu_budget_bytes=%llu rt_pool_entry_limit=4 rt_pool_budget_bytes=33554432 resource_scope=independent_handles_and_render_targets",
            static_cast<unsigned long long>(session->textureAllocations),
            static_cast<unsigned long long>(session->textureUpdates),
            session->textureWidth, session->textureHeight,
            static_cast<unsigned long long>(session->resources.textures.size()),
            static_cast<unsigned long long>(session->resources.textureBytes),
            static_cast<unsigned long long>(session->resources.renderTargets.size()),
            static_cast<unsigned long long>(activeRenderTargetBytes),
            static_cast<unsigned long long>(session->resources.renderTargetAllocations),
            static_cast<unsigned long long>(session->resources.renderTargetReuses),
            static_cast<unsigned long long>(session->resources.renderTargetPoolMisses),
            static_cast<unsigned long long>(session->resources.renderTargetPoolRejections),
            static_cast<unsigned long long>(session->resources.renderTargetPool.size()),
            static_cast<unsigned long long>(session->resources.renderTargetPoolBytes),
            static_cast<unsigned long long>(committedBytes),
            static_cast<unsigned long long>(kMaxSessionTextureBytes));
    return true;
}
extern "C" bool wlc_graphics_internal_session_gl_info(
        WlcSessionId id, char* output, size_t capacity) {
    if (output == nullptr || capacity == 0) return false;
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionAnyLocked(id);
    if (session == nullptr) return false;
    std::snprintf(output, capacity, "%s", session->contextDiagnostics);
    return true;
}

extern "C" bool wlc_graphics_internal_texture_stats(
        WlcSessionId id, WlcTextureId handle, char* output, size_t capacity) {
    if (output == nullptr || capacity == 0) return false;
    std::lock_guard<std::mutex> lock(gSessionsMutex);
    RenderSession* session = findSessionLocked(id);
    if (session == nullptr) return false;
    auto it = session->resources.textures.find(handle);
    if (it == session->resources.textures.end()) return false;
    const TextureResource& texture = it->second;
    const char* formatName = texture.format == WLC_PIXEL_FORMAT_RGBA8 ? "RGBA8"
            : texture.format == WLC_PIXEL_FORMAT_RGB8 ? "RGB8"
            : texture.format == WLC_PIXEL_FORMAT_R8 ? "R8" : "RG8";
    uint64_t activeRenderTargetBytes = 0;
    for (const auto& entry : session->resources.textures) {
        if (entry.second.isRenderTarget) activeRenderTargetBytes += entry.second.bytes;
    }
    const uint64_t committedBytes = session->resources.textureBytes
            + session->resources.renderTargetPoolBytes;
    std::snprintf(output, capacity,
            "texture=%llu size=%ux%u format=%s bytes=%llu allocations=%llu updates=%llu rt_allocations=%llu rt_reuses=%llu rt_pool_misses=%llu rt_pool_rejections=%llu rt_pool_count=%llu rt_pool_bytes=%llu rt_active_count=%llu rt_active_render_target_bytes=%llu rt_active_bytes=%llu active_texture_count=%llu active_texture_bytes=%llu gpu_committed_bytes=%llu gpu_budget_bytes=%llu rt_pool_entry_limit=4 rt_pool_budget_bytes=33554432",
            static_cast<unsigned long long>(handle), texture.width, texture.height, formatName,
            static_cast<unsigned long long>(texture.bytes),
            static_cast<unsigned long long>(texture.allocations),
            static_cast<unsigned long long>(texture.updates),
            static_cast<unsigned long long>(session->resources.renderTargetAllocations),
            static_cast<unsigned long long>(session->resources.renderTargetReuses),
            static_cast<unsigned long long>(session->resources.renderTargetPoolMisses),
            static_cast<unsigned long long>(session->resources.renderTargetPoolRejections),
            static_cast<unsigned long long>(session->resources.renderTargetPool.size()),
            static_cast<unsigned long long>(session->resources.renderTargetPoolBytes),
            static_cast<unsigned long long>(session->resources.renderTargets.size()),
            static_cast<unsigned long long>(activeRenderTargetBytes),
            static_cast<unsigned long long>(session->resources.textureBytes),
            static_cast<unsigned long long>(session->resources.textures.size()),
            static_cast<unsigned long long>(session->resources.textureBytes),
            static_cast<unsigned long long>(committedBytes),
            static_cast<unsigned long long>(kMaxSessionTextureBytes));
    return true;
}
