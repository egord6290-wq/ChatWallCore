#pragma once
#include "wlc_graphics.h"
#include "wlc_graphics_resource_types.h"
#include <cstddef>
#include <cstdint>
#include <unordered_map>
#include <vector>

struct TextureResource {
    WlcBackendTextureHandle backendTexture = 0;
    uint32_t width = 0;
    uint32_t height = 0;
    uint64_t allocations = 0;
    uint64_t updates = 0;
    uint64_t bytes = 0;
    int32_t format = WLC_PIXEL_FORMAT_RGBA8;
    WlcTextureSampling sampling{};
    bool isRenderTarget = false;
};

struct RenderTargetPoolEntry {
    WlcBackendTextureHandle textureHandle = 0;
    WlcBackendFramebufferHandle framebufferHandle = 0;
    uint32_t width = 0;
    uint32_t height = 0;
    uint64_t bytes = 0;
};

/* Per-session registry and GPU budget ledger. No backend API types or calls. */
class ResourceManager {
public:
    std::unordered_map<WlcTextureId, TextureResource> textures;
    std::unordered_map<WlcTextureId, WlcBackendFramebufferHandle> renderTargets;
    std::vector<RenderTargetPoolEntry> renderTargetPool;
    WlcTextureId nextTextureId = 1;
    uint64_t textureBytes = 0;
    uint64_t renderTargetPoolBytes = 0;
    uint64_t renderTargetAllocations = 0;
    uint64_t renderTargetReuses = 0;
    uint64_t renderTargetPoolMisses = 0;
    uint64_t renderTargetPoolRejections = 0;

    bool can_register(size_t count, size_t limit) const noexcept;
    bool can_fit(uint64_t bytes, uint64_t budget) const noexcept;
    bool can_replace_storage(uint64_t oldBytes, uint64_t newBytes,
                             uint64_t budget) const noexcept;
    void replace_storage(uint64_t oldBytes, uint64_t newBytes) noexcept;
    void add_active_bytes(uint64_t bytes) noexcept;
    void release_active_bytes(uint64_t bytes) noexcept;
    bool take_pooled_render_target(uint32_t width, uint32_t height,
                                   RenderTargetPoolEntry* output) noexcept;
    bool cache_render_target(const RenderTargetPoolEntry& entry,
                             size_t maxEntries, uint64_t maxBytes) noexcept;
};
