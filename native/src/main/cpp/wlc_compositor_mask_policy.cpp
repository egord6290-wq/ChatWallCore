#include "wlc_compositor_mask_policy.h"

bool wlc_compositor_build_mask_policy(const WlcCompositorMaskInput& input,
                                      WlcCompositorMaskPolicy* output) noexcept {
    if (output == nullptr
            || input.firstMode < 0 || input.firstMode > 3
            || input.secondMode < 0 || input.secondMode > 3
            || input.combineMode < 0 || input.combineMode > 3
            || input.channelMode < 0 || input.channelMode > 3
            || (input.secondEnabled && !input.firstEnabled)) {
        return false;
    }

    WlcCompositorMaskPolicy policy{};
    policy.firstEnabled = input.firstEnabled;
    policy.secondEnabled = input.secondEnabled;
    policy.firstMode = input.firstMode;
    policy.secondMode = input.secondMode;
    policy.combineMode = input.combineMode;
    policy.channelMode = input.channelMode;
    *output = policy;
    return true;
}
