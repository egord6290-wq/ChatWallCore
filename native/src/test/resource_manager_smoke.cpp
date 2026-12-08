#include "wlc_resource_manager.h"
bool wlc_resource_manager_smoke_test() {
    ResourceManager resources;
    if (!resources.can_register(1, 16)) return false;
    if (!resources.can_fit(1024, 128ULL * 1024ULL * 1024ULL)) return false;
    resources.add_active_bytes(2048);
    if (!resources.can_replace_storage(2048, 4096, 128ULL * 1024ULL * 1024ULL)) return false;
    resources.replace_storage(2048, 4096);
    if (resources.textureBytes != 4096) return false;
    resources.release_active_bytes(4096);
    return resources.textureBytes == 0;
}
