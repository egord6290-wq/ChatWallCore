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
        "cancelAndWait", "beginTeardown", "CLOSING.containsKey(key)",
        "finishBeforeStart", "session.cancelled.get()",
        "session.finished.countDown()",
        "((Thread) callbackThread).join()",
        "durationSeconds > 300", "renderer.presentVideoSource(sourceId).get()",
        "previewFrames.get()", "previewFailures.get()", "previewMaxGapNs.get()"
    )
    run_body = probe.split("public static long[] run", 1)[1].split(
        "private static Object call", 1
    )[0]
    assert ".join();" in run_body and "Long.valueOf(1000L)" not in run_body, (
        "callback thread must be fully joined before releasing the output Surface"
    )
    assert ".flush(" not in run_body, "probe must not flush MediaCodec at the loop boundary"
    assert "BUFFER_FLAG_END_OF_STREAM" not in run_body, "probe must not queue decoder EOS"
    assert "queueInputBuffer" in run_body, "probe must continuously feed extractor samples"
    assert "MediaPlayer" not in probe, "prototype must use the single MediaCodec backend only"

    require(core,
        'VERSION = "0.30.14-mediacodec-production-loop-backend-build1"',
        "nativeMediaCodecLoopProbe", "MediaCodecLoopProbe.run",
        "MediaCodecLoopProbe.prepare", "MediaCodecLoopProbe.beginTeardown",
        "MediaCodecLoopProbe.finishBeforeStart"
    )
    detach_body = core.split("public static Future<Boolean> nativeDetachSurface", 1)[1].split(
        "public static boolean nativeFutureIsDone", 1
    )[0]
    assert detach_body.index("MediaCodecLoopProbe.beginTeardown") < detach_body.index("synchronized (ChatWallCore.class)"), \
        "Surface teardown must cancel the probe before taking the renderer registry lock"
    require(plugin,
        '__version__ = "0.48.6-mediacodec-production-loop-backend-build1"',
        '__build_marker__ = "20261215-engine-mediacodec-production-loop-backend-034"',
        "MediaCodec visual soak · 5 минут",
        "nativeMediaCodecLoopProbe", "max_loop_surface_callback_gap_ms",
        "source_timestamp_regressions", "preview_frames", "preview_failures",
        "max_preview_gap_ms", "Integer(300)", "MediaCodec visual soak",
        "self._log_lines.append(text)",
        "self._refresh_log_view()", "MEDIACODEC_LOOP_PROBE PASS:",
        "MEDIACODEC_LOOP_PROBE FAIL:"
    )
    assert "_persist_diagnostic_log_line" not in plugin
    assert "_restore_persisted_diagnostic_logs" not in plugin
    assert "os.fsync" not in plugin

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
        "Real-device validation",
        "fully joins the callback thread before releasing its output Surface"
    )

    print("Engine MediaCodec loop probe static guards: PASS")


if __name__ == "__main__":
    main()
