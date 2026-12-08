#pragma once
#include "wlc_graphics.h"
#include <GLES2/gl2.h>
#include <cstddef>
#include <cstdint>
#include <unordered_map>
#include <vector>

struct TextureResource {
    GLuint glId = 0;
    uint32_t width = 0;
    uint32_t height = 0;
    uint64_t allocations = 0;
    uint64_t updates = 0;
    uint64_t bytes = 0;
    int32_t format = WLC_PIXEL_FORMAT_RGBA8;
    GLint minFilter = GL_LINEAR;
    GLint magFilter = GL_LINEAR;
    GLint wrapS = GL_CLAMP_TO_EDGE;
    GLint wrapT = GL_CLAMP_TO_EDGE;
    bool isRenderTarget = false;
};

struct RenderTargetPoolEntry {
    GLuint textureId = 0;
    GLuint framebufferId = 0;
    uint32_t width = 0;
    uint32_t height = 0;
    uint64_t bytes = 0;
};

/* Per-session registry and GPU budget ledger. No GLES calls or GL destruction. */
class ResourceManager {
public:
    std::unordered_map<WlcTextureId, TextureResource> textures;
    std::unordered_map<WlcTextureId, GLuint> renderTargets;
    std::vector<RenderTargetPoolEntry> renderTargetPool;
    WlcTextureId nextTextureId = 1;
    uint64_t textureBytes = 0;
    uint64_t renderTargetPoolBytes = 0;
    uint64_t renderTargetAllocations = 0;
    uint64_t renderTargetReuses = 0;

    bool can_register(size_t count, size_t limit) const noexcept {
        return count <= limit && textures.size() <= limit - count;
    }
    bool can_fit(uint64_t bytes, uint64_t budget) const noexcept {
        if (bytes > budget || textureBytes > budget - bytes) return false;
        return renderTargetPoolBytes <= budget - bytes - textureBytes;
    }
    bool can_replace_storage(uint64_t oldBytes, uint64_t newBytes,
                             uint64_t budget) const noexcept {
        if (oldBytes > textureBytes || newBytes > budget) return false;
        const uint64_t base = textureBytes - oldBytes;
        if (base > budget - newBytes) return false;
        return renderTargetPoolBytes <= budget - newBytes - base;
    }
    void replace_storage(uint64_t oldBytes, uint64_t newBytes) noexcept {
        if (oldBytes <= textureBytes) textureBytes -= oldBytes;
        else textureBytes = 0;
        textureBytes += newBytes;
    }
    void add_active_bytes(uint64_t bytes) noexcept { textureBytes += bytes; }
    void release_active_bytes(uint64_t bytes) noexcept {
        textureBytes = bytes <= textureBytes ? textureBytes - bytes : 0;
    }
    bool take_pooled_render_target(uint32_t width, uint32_t height,
                                   RenderTargetPoolEntry* output) {
        if (output == nullptr) return false;
        for (auto it = renderTargetPool.begin(); it != renderTargetPool.end(); ++it) {
            if (it->width != width || it->height != height) continue;
            *output = *it;
            renderTargetPoolBytes = it->bytes <= renderTargetPoolBytes
                    ? renderTargetPoolBytes - it->bytes : 0;
            renderTargetPool.erase(it);
            ++renderTargetReuses;
            return true;
        }
        return false;
    }
    bool cache_render_target(const RenderTargetPoolEntry& entry,
                             size_t maxEntries, uint64_t maxBytes) {
        if (renderTargetPool.size() >= maxEntries || entry.bytes > maxBytes
                || renderTargetPoolBytes > maxBytes - entry.bytes) return false;
        try {
            renderTargetPool.push_back(entry);
        } catch (...) {
            return false;
        }
        renderTargetPoolBytes += entry.bytes;
        return true;
    }
};
