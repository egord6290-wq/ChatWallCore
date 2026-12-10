#pragma once

struct WlcCompositorMaskInput {
    bool firstEnabled = false;
    bool secondEnabled = false;
    int firstMode = 0;
    int secondMode = 0;
    int combineMode = 0;
    int channelMode = 0;
};

struct WlcCompositorMaskPolicy {
    bool firstEnabled = false;
    bool secondEnabled = false;
    int firstMode = 0;
    int secondMode = 0;
    int combineMode = 0;
    int channelMode = 0;
};

// Resolves shader-facing mask configuration without GLES types or calls.
// Mask channel selectors and combine mode remain 0..3; texture channel
// interpretation additionally supports mode 4 (opaque red-channel preview).
bool wlc_compositor_build_mask_policy(const WlcCompositorMaskInput& input,
                                      WlcCompositorMaskPolicy* output) noexcept;
