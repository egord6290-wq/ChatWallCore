#include "wlc_video_frame_timestamp.h"

#include <cassert>

int main() {
    WlcVideoFrameTimestampState state;
    assert(state.should_convert(100));
    state.record_converted(100);
    assert(!state.should_convert(100));
    assert(state.should_convert(101));
    state.record_converted(101);
    assert(!state.should_convert(101));

    // MediaPlayer loop boundary: a lower timestamp is a new frame, not a duplicate.
    assert(state.should_convert(1));
    state.record_converted(1);
    assert(!state.should_convert(1));

    // Missing timestamps retain the old safe behavior and never poison the cache.
    assert(state.should_convert(0));
    assert(state.should_convert(-1));
    assert(!state.should_convert(1));
    return 0;
}
