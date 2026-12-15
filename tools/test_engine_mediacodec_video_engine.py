#!/usr/bin/env python3
"""Static lifecycle and continuity guards for the production MediaCodec backend."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def require(source, *tokens):
    for token in tokens:
        assert token in source, "missing MediaCodec production contract token: " + token


def main():
    codec = read("src/main/java/com/chatwallcore/MediaCodecVideoEngine.java")
    core = read("src/main/java/com/chatwallcore/ChatWallCore.java")
    facade = read("plugin/chatwall_engine.py")
    workflow = read(".github/workflows/build-engine-plugin.yml")
    docs = read("native/VIDEO_TEXTURE_BRIDGE_V1.md")

    require(codec,
        "createDecoderByType", "android.media.MediaExtractor", "android.media.MediaCodec",
        "selectTrack", "getSampleTime", "getSampleFlags", "SAMPLE_FLAG_SYNC",
        "seekTo", "cycleBaseUs + sampleTimeUs - firstSampleUs", "maxQueuedPtsUs = Math.max",
        "queueInputBuffer", "releaseOutputBuffer", "timelineOriginNs + accumulatedPauseNs",
        "awaitPresentationTime", "LockSupport.parkNanos", "Math.min(remainingNs, 5000000L)",
        "timelineOriginNs == Long.MIN_VALUE",
        "renderer.startVideoFramePump", "renderer.stopVideoFramePump",
        "public boolean pause()", "public boolean resume()", "public void release()",
        "worker.join()", "oldCodec", "oldExtractor", "oldSurface",
        "videoWidth", "videoHeight", "getStats()", "getLastError()")
    assert codec.count('callStatic(codecClass, "createDecoderByType"') == 1
    assert codec.count('call(localExtractor, "seekTo"') == 1
    assert "ptsUs <= maxQueuedPtsUs" not in codec
    assert ".flush(" not in codec
    assert "BUFFER_FLAG_END_OF_STREAM" not in codec
    assert "queueInputBuffer" in codec and "releaseOutputBuffer" in codec

    require(core,
        "MEDIA_CODEC_VIDEO_ENGINES", "createMediaCodecVideoEngineForLease",
        "videoCodecCreateSessionFromSource", "videoCodecPause", "videoCodecResume",
        "videoCodecInfo", "videoCodecStats", "videoCodecError", "videoCodecDestroy",
        "boundCodecVideoEngines", "MEDIA_CODEC_VIDEO_ENGINES.values()")

    require(facade,
        "video.mediacodec_loop_backend",
        "create_media_codec_video_engine", "create_media_codec_video_session_from_source",
        "video_media_codec_info", "video_media_codec_stats", "video_media_codec_error",
        "video_media_codec_control", "createMediaCodecSessionFromSource",
        "videoCodecStats", "videoCodecDestroy")

    require(workflow,
        "tools/test_engine_mediacodec_video_engine.py",
        "MediaCodecVideoEngine.java",
        "video.mediacodec_loop_backend",
        "Быстрая проверка EGL (автозакрытие)",
        "Расширенная GPU-регрессия (долгая)")

    require(docs,
        "MediaCodecVideoEngine", "video.mediacodec_loop_backend",
        "one persistent MediaExtractor", "no EOS", "no MediaCodec.flush()",
        "MediaPlayer compatibility path")

    print("Production MediaCodec video backend lifecycle guards: PASS")


if __name__ == "__main__":
    main()
