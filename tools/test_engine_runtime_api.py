#!/usr/bin/env python3
"""Static contract guards for the typed Runtime API, leases and adaptive CPU cache."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def require(source, *tokens):
    for token in tokens:
        assert token in source, "missing runtime API contract token: " + token


def main():
    engine = read("plugin/chatwall_engine.py")
    core = read("src/main/java/com/chatwallcore/ChatWallCore.java")
    cache = read("src/main/java/com/chatwallcore/AssetCacheManager.java")
    graphics = read("src/main/java/com/chatwallcore/NativeGraphics.java")
    video_engine = read("src/main/java/com/chatwallcore/VideoEngine.java")
    build = read(".github/workflows/build-engine-plugin.yml")
    dex_build = read(".github/workflows/build-dex.yml")
    docs = read("native/RUNTIME_API_CONTRACT_V1.md")
    lease_test = read("src/test/java/com/chatwallcore/RuntimeLeaseSmoke.java")

    require(engine,
        '__version__ = "0.48.6-mediacodec-production-loop-backend-build1"',
        '__build_marker__ = "20261215-engine-mediacodec-production-loop-backend-034"',
        'class EngineRuntimeFacade(object):',
        'API_VERSION = 1', 'API_REVISION = 4',
        '"renderer.consumer_leases": True',
        '"renderer.serial_executor": True',
        '"renderer.atomic_scene": True',
        'def get_runtime_api(self, consumer_id=None):',
        '"api_revision": 4', '"runtime": facade',
        'create_renderer_for_lease', 'destroy_renderer_for_lease',
        'def render_scene(', 'def _run_runtime_lease_lifecycle_test(', 'RUNTIME_LEASE_LIFECYCLE PASS:', 'cycles=8', 'def create_video_engine(', 'def update_video_source(', 'def delete_video_source(', 'def resource_stats(', 'def scene_layer_add(', 'def scene_group_add(', 'def register_custom_shader(', 'def execute_effects(', 'def draw_texture_channels(', 'def video_on_prepared(', 'def asset_remove_assignment(',
        'def video_source_stats(self, video_engine_id):', 'def video_frame_listener_stats(self, video_engine_id):', 'def create_media_codec_video_engine(self, renderer_id):', 'def create_media_codec_video_session_from_source(', 'def video_media_codec_stats(self, video_engine_id):', 'def video_media_codec_control(self, action, video_engine_id):',
        'video.texture_bridge.diagnostics', 'video.texture_bridge.playback_position_diagnostics', 'video.mediacodec_loop_backend', 'nativeVideoSourceStats', 'videoFrameListenerStats',
        '"video_source_stats": core.getDeclaredMethod("nativeVideoSourceStats", Integer.TYPE, Long.TYPE)',
        'return self._method("_native_api", "video_source_stats",',
        '"videoFrameListenerStats": core.getDeclaredMethod("videoFrameListenerStats", Integer.TYPE)',
        'self._video_engine_renderers', 'self._video_sources',
        'def close(self):', 'release_lease',
        'RUNTIME_LEASE_RELEASE')
    assert "test_budget_bytes" not in engine
    assert "ASSET_CACHE_TEST: temporary_cpu_budget_bytes" not in engine
    typed = engine.split('"api_revision": 4', 1)[1].split('def on_plugin_load', 1)[0]
    assert '"core_class"' not in typed and '"class_loader"' not in typed
    assert '"native_api": self._native_api' in engine, "legacy v1 bridge must remain during migration"

    codec_video_engine = read("src/main/java/com/chatwallcore/MediaCodecVideoEngine.java")
    require(codec_video_engine, "createDecoderByType", "MediaExtractor", "seekTo", "queueInputBuffer",
            "releaseOutputBuffer", "startVideoFramePump", "stopVideoFramePump", "worker.join()")
    assert ".flush(" not in codec_video_engine and "BUFFER_FLAG_END_OF_STREAM" not in codec_video_engine

    require(video_engine,
        "getDuration", "getCurrentPosition", "isPlaying",
        "readPlayerLong", "readPlayerPlaying", "current_position_ms", "duration_ms", "is_playing")

    require(cache,
        'DEFAULT_BUDGET = 32L * 1024L * 1024L',
        'MAX_BUDGET = 128L * 1024L * 1024L',
        'private long maxBudgetBytes = MAX_BUDGET',
        'private long budgetBytes = DEFAULT_BUDGET',
        'Math.min(maxBudgetBytes / 2L, DEFAULT_BUDGET)')

    require(core,
        'VERSION = "0.30.14-mediacodec-production-loop-backend-build1"',
        'NATIVE_RENDERER_OWNERS',
        'RUNTIME_LEASE_RENDERERS',
        'acquireRuntimeLease(String ownerId)',
        'createNativeRendererForLease(int leaseId)',
        'destroyNativeRendererForLease(int leaseId, int rendererId)',
        'releaseRuntimeLease(int leaseId)', 'runtimeLeaseStats()',
        'nativeRendererBelongsToLease(int leaseId, int rendererId)',
        'createVideoEngineForLease(int leaseId, int rendererId)',
        'NATIVE_RENDERER_OWNERS.remove(Integer.valueOf(id))',
        'renderer.close()')

    require(graphics,
        'Executors.newSingleThreadScheduledExecutor',
        'new Thread(task, "ChatWallNativeRender")',
        'ScheduledExecutorService', 'scheduleWithFixedDelay', 'startVideoFramePump',
        'Future<Boolean> renderScene(', 'NativeGraphics.nativeRenderScene(',
        'NativeGraphics.frameBegin(sessionId',
        'NativeGraphics.frameEnd(sessionId)',
        'if (sessionId == 0L) return Boolean.TRUE;',
        'already detached; no native detach is issued')

    require(lease_test,
        'verifyRuntimeReflectionContract()', 'nativeSceneLayerAdd',
        'acquireRuntimeLease("chat_live_wallpapers_next")',
        'releaseRuntimeLease(first)',
        "VideoEngine videoEngine = new VideoEngine()",
        "videoStats.length == 29",
        "videoStats[26] == -1L && videoStats[27] == -1L && videoStats[28] == -1L",
        'verifyAlreadyDetachedRendererIsIdempotent()',
        'repeated detach must remain successful',
        'Runtime lease smoke passed')

    require(docs,
        'api_revision = 4',
        'get_runtime_api("chat_live_wallpapers_next")',
        'runtime.close()',
        '32 MiB working budget',
        '128 MiB maximum',
        'Future.get()',
        'ChatWallNativeRender')

    cleanup = engine.split('def _destroy_renderer_async', 1)[1]
    cleanup = cleanup.split('cleanup = threading.Thread(', 1)[0]
    assert cleanup.index('except Exception as exception:') < cleanup.index('expected_live = getattr('), \
        "texture teardown verification must run independently of detach result"

    require(dex_build, 'ChatWallCore-dex-0.30.14-mediacodec-production-loop-backend-build1')
    require(build,
        'runtimeLeaseSmoke',
        'tools/test_engine_runtime_api.py',
        'Быстрая проверка EGL (автозакрытие)',
        'Расширенная GPU-регрессия (долгая)')

    print("Engine typed Runtime API and ownership guards: PASS")


if __name__ == "__main__":
    main()
