#include "wlc_resource_manager.h"

bool ResourceManager::can_register(size_t count, size_t limit) const noexcept {
    return count <= limit && textures.size() <= limit - count;
}

bool ResourceManager::can_fit(uint64_t bytes, uint64_t budget) const noexcept {
    if (bytes > budget || textureBytes > budget - bytes) return false;
    return renderTargetPoolBytes <= budget - bytes - textureBytes;
}

bool ResourceManager::can_replace_storage(uint64_t oldBytes, uint64_t newBytes,
                                          uint64_t budget) const noexcept {
    if (oldBytes > textureBytes || newBytes > budget) return false;
    const uint64_t base = textureBytes - oldBytes;
    if (base > budget - newBytes) return false;
    return renderTargetPoolBytes <= budget - newBytes - base;
}

void ResourceManager::replace_storage(uint64_t oldBytes, uint64_t newBytes) noexcept {
    if (oldBytes <= textureBytes) textureBytes -= oldBytes;
    else textureBytes = 0;
    textureBytes += newBytes;
}

void ResourceManager::add_active_bytes(uint64_t bytes) noexcept {
    textureBytes += bytes;
}

void ResourceManager::release_active_bytes(uint64_t bytes) noexcept {
    textureBytes = bytes <= textureBytes ? textureBytes - bytes : 0;
}

bool ResourceManager::take_pooled_render_target(
        uint32_t width, uint32_t height, RenderTargetPoolEntry* output) noexcept {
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
    ++renderTargetPoolMisses;
    return false;
}

bool ResourceManager::cache_render_target(const RenderTargetPoolEntry& entry,
                                          size_t maxEntries,
                                          uint64_t maxBytes) noexcept {
    if (renderTargetPool.size() >= maxEntries || entry.bytes > maxBytes
            || renderTargetPoolBytes > maxBytes - entry.bytes) {
        ++renderTargetPoolRejections;
        return false;
    }
    try {
        renderTargetPool.push_back(entry);
    } catch (...) {
        ++renderTargetPoolRejections;
        return false;
    }
    renderTargetPoolBytes += entry.bytes;
    return true;
}
