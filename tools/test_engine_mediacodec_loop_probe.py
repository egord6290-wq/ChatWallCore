#!/usr/bin/env python3
"""Static contract guards for the isolated MediaExtractor/MediaCodec loop probe."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def require(source: str, *tokens: str) -> None:
    for token in tokens:
        assert token in source, "missing MediaCodec loop probe contract token: " + token


def main() -> None:
    probe = read("src/main/java/com/chatwallcore/MediaCodecLoopProbe.java")
    core = read("src/main/java/com/chatwallcore/ChatWallCore.java")
    plugin = read("plugin/chatwall_engine.py")
    workflow = read(".github/workflows/build-engine-plugin.yml")
    docs = read("native/MEDIACODEC_LOOP_PROBE_V1.md")

    require(probe,
        "android.media.MediaExtractor", "android.media.MediaCodec",
        "createDecoderByType", "getInputBuffer", "queueInputBuffer",
        "dequeueOutputBuffer", "releaseOutputBuffer",
        "SEEK_TO_PREVIOUS_SYNC", "SAMPLE_FLAG_SYNC",
        "cycleBaseUs += trackDurationUs",
        "presentationTimeUs", "startVideoFramePump", "stopVideoFramePump",
        "HandlerThread", "getTimestamp", "maxLoopGapNs",
        "callbackStats[3]", "trackDurationUs", "ConcurrentHashMap<Integer, ProbeSession>",
        "cancelAndWait", "finishBeforeStart", "session.cancelled.get()",
        "session.finished.countDown()"
    )
    run_body = probe.split("public static long[] run", 1)[1].split(
        "private static Object call", 1
    )[0]
    assert ".flush(" not in run_body, "probe must not flush MediaCodec at the loop boundary"
    assert "BUFFER_FLAG_END_OF_STREAM" not in run_body, "probe must not queue decoder EOS"
    assert "queueInputBuffer" in run_body, "probe must continuously feed extractor samples"
    assert "MediaPlayer" not in probe, "prototype must use the single MediaCodec backend only"

    require(core,
        'VERSION = "0.30.9-mediacodec-loop-probe-build1"',
        "nativeMediaCodecLoopProbe", "MediaCodecLoopProbe.run",
        "MediaCodecLoopProbe.prepare", "MediaCodecLoopProbe.cancelAndWait",
        "MediaCodecLoopProbe.finishBeforeStart"
    )
    detach_body = core.split("public static synchronized Future<Boolean> nativeDetachSurface", 1)[1].split(
        "public static boolean nativeFutureIsDone", 1
    )[0]
    assert detach_body.index("MediaCodecLoopProbe.cancelAndWait") < detach_body.index("findNativeRenderer"), \
        "Surface detach must wait for probe cleanup before touching the renderer"
    destroy_body = core.split("public static synchronized void nativeDestroyRenderer", 1)[1].split(
        "public static synchronized void shutdown", 1
    )[0]
    assert destroy_body.index("MediaCodecLoopProbe.cancelAndWait") < destroy_body.index("NATIVE_RENDERERS.remove"), \
        "renderer destruction must wait for probe cleanup before removing the renderer"
    require(plugin,
        '__version__ = "0.48.0-mediacodec-loop-probe-build1"',
        '__build_marker__ = "20261215-engine-mediacodec-loop-probe-028"',
        "MediaCodec loop probe (один декодер, без EOS/flush)",
        "nativeMediaCodecLoopProbe", "max_loop_surface_callback_gap_ms",
        "source_timestamp_regressions", "MEDIACODEC_LOOP_PROBE PASS:",
        "MEDIACODEC_LOOP_PROBE FAIL:"
    )
    require(workflow,
        "engine/mediacodec-extractor-loop-probe-v1",
        "python3 tools/test_engine_mediacodec_loop_probe.py",
        "MediaCodecLoopProbe.java", "nativeMediaCodecLoopProbe",
        "MEDIACODEC_LOOP_PROBE PASS:"
    )
    require(docs,
        "diagnostic-only", "MediaExtractor", "MediaCodec",
        "without queueing EOS", "MediaCodec.flush()",
        "monotonic presentation timeline", "Audio is not decoded",
        "Real-device validation"
    )

    print("Engine MediaCodec loop probe static guards: PASS")


if __name__ == "__main__":
    main()
