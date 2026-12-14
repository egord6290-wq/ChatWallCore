#ifndef CHATWALL_WLC_VIDEO_FRAME_TIMESTAMP_H
#define CHATWALL_WLC_VIDEO_FRAME_TIMESTAMP_H

#include <cstdint>

// SurfaceTexture timestamps can move backwards when MediaPlayer loops. Only an
// exactly repeated positive timestamp is a duplicate; zero means unavailable.
struct WlcVideoFrameTimestampState {
    int64_t last_timestamp_ns = 0;
    bool has_timestamp = false;

    bool should_convert(int64_t timestamp_ns) const noexcept {
        return timestamp_ns <= 0 || !has_timestamp || timestamp_ns != last_timestamp_ns;
    }

    void record_converted(int64_t timestamp_ns) noexcept {
        if (timestamp_ns <= 0) return;
        last_timestamp_ns = timestamp_ns;
        has_timestamp = true;
    }
};

#endif
