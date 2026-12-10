#include "wlc_resource_manager.h"

bool wlc_resource_manager_smoke_test() {
    ResourceManager resources;
    TextureResource texture{};
    if (texture.backendTexture != 0 || texture.sampling.minFilter != WlcTextureFilter::Linear
            || texture.sampling.magFilter != WlcTextureFilter::Linear
            || texture.sampling.wrapS != WlcTextureWrap::ClampToEdge
            || texture.sampling.wrapT != WlcTextureWrap::ClampToEdge) return false;
    constexpr uint64_t kBudget = 128ULL * 1024ULL * 1024ULL;
    if (!resources.can_register(1, 16)) return false;
    if (!resources.can_fit(1024, kBudget)) return false;
    if (resources.can_fit(kBudget + 1, kBudget)) return false;

    resources.add_active_bytes(2048);
    if (!resources.can_replace_storage(2048, 4096, kBudget)) return false;
    resources.replace_storage(2048, 4096);
    if (resources.textureBytes != 4096) return false;

    RenderTargetPoolEntry target{};
    target.textureHandle = 7;
    target.framebufferHandle = 9;
    target.width = 32;
    target.height = 16;
    target.bytes = 2048;
    if (!resources.cache_render_target(target, 4, 32ULL * 1024ULL * 1024ULL)) return false;
    if (resources.renderTargetPoolBytes != target.bytes) return false;

    RenderTargetPoolEntry reused{};
    if (!resources.take_pooled_render_target(32, 16, &reused)) return false;
    if (reused.textureHandle != target.textureHandle || reused.framebufferHandle != target.framebufferHandle) return false;
    if (resources.renderTargetPoolBytes != 0 || resources.renderTargetReuses != 1) return false;

    resources.release_active_bytes(4096);
    return resources.textureBytes == 0;
}
