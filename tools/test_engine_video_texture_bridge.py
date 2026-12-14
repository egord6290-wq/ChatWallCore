#!/usr/bin/env python3
"""Static contract guards for the Engine-owned SurfaceTexture/GPU video bridge."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def require(source: str, *tokens: str) -> None:
    for token in tokens:
        assert token in source, "missing video bridge contract token: " + token


def main() -> None:
    engine = read("plugin/chatwall_engine.py")
    core = read("src/main/java/com/chatwallcore/ChatWallCore.java")
    graphics = read("src/main/java/com/chatwallcore/NativeGraphics.java")
    video = read("src/main/java/com/chatwallcore/VideoEngine.java")
    public_api = read("native/include/wlc_graphics.h")
    native_core = read("native/src/main/cpp/native_graphics.cpp")
    jni = read("native/src/main/cpp/native_graphics_jni.cpp")
    adapter = read("native/src/main/cpp/wlc_gles_external_texture_adapter.cpp")
    cmake = read("native/CMakeLists.txt")
    engine_workflow = read(".github/workflows/build-engine-plugin.yml")
    native_workflow = read(".github/workflows/build-native.yml")
    video_docs = read("native/VIDEO_TEXTURE_BRIDGE_V1.md")

    playback_block = engine.split("playback_window_seconds = min(30.0", 1)[1].split(
        "with frame_lock:", 1)[0]
    assert "if frame_count[0] >= 12" not in playback_block, (
        "continuous playback diagnostic must not exit after the minimum frame count")
    require(engine,
        '__version__ = "0.47.4-video-loop-boundary-telemetry-build1"',
        '__build_marker__ = "20261214-engine-video-loop-boundary-telemetry-022"',
        'VIDEO_PICKER_REQUEST = 62020', '_run_video_texture_bridge_test',
        'videoCreateSessionFromSource', 'nativeVideoSourceCreate',
        'nativeDrawTextureRegionFit', 'MediaMetadataRetriever',
        'VIDEO_TEXTURE_BRIDGE PASS:', 'VIDEO_TEXTURE_BRIDGE FAIL:',
        'draw_pending = [False]', 'target=render_video_frame',
        'videoPause', 'videoResume',
        '"createForRenderer"', '"createSessionFromSource"',
        '"createSource"', '"updateSource"', '"deleteSource"',
        'RUNNABLE_CLASS = Class.forName(String("java.lang.Runnable"))', 'class FrameListener(dynamic_proxy(Runnable)):',
        "distinct_source_frames", "measured_source_fps", "timestamp_api",
        "PlaybackInfoListener", "PlaybackCompletionListener", "MediaPlayer playback telemetry:", "MediaPlayer playback summary:", "playback_window_seconds", "continuous_window_seconds=", "two_loop_window", "position_wraps=", "position_wrap_count", "distinct_frame_samples", "Decoded source frames stalled for more than 3 seconds during playback", "MediaPlayer position stalled for more than 3 seconds during playback", "MediaPlayer stopped before the continuous playback window ended", "position_advanced=", "VideoEngine resumed presentations but distinct decoded timestamps did not advance", "Video bridge pause/resume telemetry:", "Video bridge SurfaceTexture callback telemetry:", "videoFrameListenerStats", "listener_callbacks_delta=", "listener_accepted_delta=", "listener_dispatch_failures_delta=",
        "Video bridge MediaPlayer decoder metrics:", "getMetrics()",
        "MediaPlayer_decoder_metrics=", "Video bridge resume sample:", "resume_decoder_metrics_samples", "read_decoder_metrics_snapshot", "decoder_metrics=", "Video bridge listener rebind experiment:",
        "Video bridge rebind sample:", "Video bridge listener rebind result:",
        "videoDiagnosticReinstallFrameListener", "videoDiagnosticReinstallFrameListenerOnDedicatedThread", "videoFrameCallbackThreadName", "run_dedicated_handler_experiment", "Video bridge dedicated HandlerThread experiment:", "Video bridge dedicated HandlerThread sample:", "Video bridge dedicated HandlerThread result:",
        "nativeVideoSourceUpdate", "Video bridge SurfaceTexture single-poll trigger:",
        "Video bridge SurfaceTexture passive sample:", "Video bridge SurfaceTexture single-poll result:",
        "single_manual_update_ok=", "passive_listener_callbacks_delta=", "passive_presented_delta=", "consumer_dispatch_handler_identity=", "continuous-playback-stall", "pause-resume-stall-cycle-", "resume_samples", "rebind_samples", "VideoEngine resumed presentations but distinct decoded timestamps did not advance", "resume_player_is_playing=", "resume_position_ms=", "resume_notifications_delta=", "resume_updates_delta=", "resume_update_failures_delta=", "resume_distinct_timestamps_delta", "for pause_cycle in range(1, 4)", "Video bridge pause/resume cycle ")
    single_poll_block = engine.split("# One-shot wake-up probe", 1)[1].split("rebind_callbacks_delta =", 1)[0]
    assert single_poll_block.count('"nativeVideoSourceUpdate"') == 1, "single-poll probe must issue exactly one manual update"
    passive_block = single_poll_block.split("# Passive observation window", 1)[1]
    assert '"nativeVideoSourceUpdate"' not in passive_block, "passive observation must not manually update SurfaceTexture"

    require(core,
        'VERSION = "0.30.5-video-loop-boundary-telemetry-build1"',
        "createVideoEngineForRenderer", "videoCreateSessionFromSource",
        "videoFrameListenerStats", "videoDiagnosticReinstallFrameListener", "videoDiagnosticReinstallFrameListenerOnDedicatedThread", "videoFrameCallbackThreadName", "nativeVideoSourceCreate", "nativeVideoSourceUpdate", "nativeVideoSourceDelete", "nativeVideoSourceLoopTimingStats",
        "nativeVideoSourcePresent", "nativeVideoSourceStats",
        "isBoundToRenderer", "entry.getValue().release()")
    require(graphics,
        "class VideoSourceState", "createVideoSource", "updateVideoSource",
        "deleteVideoSource", "scheduleVideoFrame", "nativeCreateVideoSource",
        "nativeUpdateVideoSource", "nativeUpdateVideoSourceIfChanged", "nativeDeleteVideoSource",
        "presentVideoSource", "getVideoSourceStats", "recordFrameTimestamp", "distinctFrameTimestamps", "duplicateFrameTimestamps", "nonMonotonicFrameTimestamps", "firstFrameTimestampNs", "lastFrameTimestampNs", "frameUpdateFailures.incrementAndGet", "frameConversions", "nativeUpdateVideoSourceIfChanged", "loopBoundaryCount", "lastLoopBoundaryGapNs", "lastCompletedLoopDurationNs", "maxDistinctFrameGapNs", "maxFramePumpIntervalNs", "convertedUpdateTotalNs", "duplicateUpdateTotalNs", "getVideoSourceLoopTimingStats",
        "newInstance(Integer.valueOf((int) handles[1]))",
        "setDefaultBufferSize", "framePending.compareAndSet(false, true)", "Runnable frameListener", "frameHandler",
        "frameHandler.getClass().getMethod(\"post\", Runnable.class)", "videoSurfaceTextures.clear()", "ScheduledExecutorService", "scheduleWithFixedDelay", "startVideoFramePump", "stopVideoFramePump", "framePumpFuture", "VIDEO_FRAME_PUMP_INTERVAL_MS")
    require(video,
        "createSessionFromSource", "getVideoSourceSurfaceTexture", "releaseObjects(true)", "Runnable frameListener",
        "setOnFrameAvailableListener", "surfaceTextureHandler = handler", "renderer.scheduleVideoFrame(source, frameListener, frameHandler)", "renderer.startVideoFramePump", "renderer.stopVideoFramePump",
        "frameCallbacks", "frameAccepted", "frameDroppedNoPlayer", "frameDroppedInactive",
        "frameDroppedStaleGeneration", "frameDroppedStaleSource", "frameMissingHandler",
        "frameDispatchAttempts", "frameDispatchFailures", "getFrameListenerStats",
        "frameListenerInstallAttempts", "frameListenerInstallFailures", "surfaceTextureHandler", "HandlerThread", "frameDedicatedHandlerInstallAttempts", "frameDedicatedHandlerInstallFailures", "frameCallbackThreadName", "quitHandlerThread",
        "frameListenerReinstallAttempts", "frameListenerReinstallFailures",
        "diagnosticReinstallFrameListener", "identityHash(surfaceTexture)",
        "frameListenerInstallAttempts", "frameListenerReinstallAttempts",
        "renderer.deleteVideoSource(oldSource)", "MediaPlayer", "setLooping", "Boolean.TRUE")
    require(video, "private boolean prepareAsync()", "return prepareAsync()")
    resume_failure_path = engine.split("if final_frames < paused_count + 5:", 1)[1].split(
        "if resumed_distinct_frames", 1)[0]
    require(resume_failure_path, "videoDiagnosticReinstallFrameListener", "run_dedicated_handler_experiment",
            "Video bridge listener rebind experiment:", "Video bridge listener rebind result:",
            "Video bridge SurfaceTexture passive sample:", "Video bridge SurfaceTexture single-poll result:")
    start_method = video.split("public synchronized boolean start()", 1)[1].split(
        "public synchronized void pause()", 1)[0]
    pause_method = video.split("public synchronized void pause()", 1)[1].split(
        "public synchronized boolean resume()", 1)[0]
    error_method = video.split("public synchronized void markError()", 1)[1].split(
        "public synchronized void release()", 1)[0]
    release_method = video.split("private void releaseObjects(boolean keepSource)", 1)[1].split(
        "public synchronized boolean isPrepared()", 1)[0]
    assert "renderer.startVideoFramePump" in start_method, "MediaPlayer start must activate the continuous frame pump"
    assert "renderer.stopVideoFramePump" in pause_method, "pause must stop periodic frame sampling"
    assert "renderer.stopVideoFramePump" in error_method, "error must stop periodic frame sampling"
    assert "renderer.stopVideoFramePump" in release_method, "release must stop periodic frame sampling"
    timestamp_method = graphics.split("boolean recordFrameTimestamp()", 1)[1].split(
        "public static final class Renderer", 1)[0]
    assert "nonMonotonicFrameTimestamps.incrementAndGet();" in timestamp_method and (
        "loopBoundaryCount.incrementAndGet();" in timestamp_method
        and timestamp_method.index("loopBoundaryCount.incrementAndGet();") < timestamp_method.index("return true;")), (
        "a loop-boundary timestamp reset must be counted and still notify the Consumer")
    callback_method = graphics.split("public synchronized void scheduleVideoFrame", 1)[1].split(
        "public synchronized boolean startVideoFramePump", 1)[0]
    assert "state.framePumpFuture" in callback_method and "state.coalescedNotifications.incrementAndGet()" in callback_method, (
        "SurfaceTexture callbacks must not queue duplicate GPU updates while the continuous pump is active")
    pump_method = graphics.split("public synchronized boolean startVideoFramePump", 1)[1].split(
        "public synchronized void stopVideoFramePump", 1)[0]
    assert "scheduleWithFixedDelay" in pump_method and "catch (Throwable failure)" in pump_method, (
        "a transient SurfaceTexture update failure must not cancel the continuous pump")
    source_session = video.split("createSessionFromSource", 1)[1].split(
        "private boolean installFrameAvailableListener", 1)[0]
    assert source_session.index("installFrameAvailableListener()") < source_session.index("return prepareAsync()"), (
        "SurfaceTexture frame listener must be installed before MediaPlayer starts preparing")

    require(public_api,
        "WlcVideoSourceId", "WlcVideoFrameUpdateCallback",
        "wlc_graphics_video_source_create", "wlc_graphics_video_source_update",
        "wlc_graphics_video_source_delete")
    require(native_core,
        'constexpr char kVersion[] = "0.37.1-video-frame-conversion-dedupe-build1";',
        "kMaxSessionVideoSources = 2", "videoSources",
        "wlc_graphics_video_source_create", "wlc_graphics_video_source_update",
        "wlc_graphics_video_source_delete", "copyExternalTextureToRenderTarget")
    require(jni,
        "nativeCreateVideoSource", "nativeUpdateVideoSource", "nativeUpdateVideoSourceIfChanged", "nativeDeleteVideoSource",
        "updateTexImage", "getTimestamp", "getTransformMatrix", "updateSurfaceTextureFrameIfChanged")
    require(adapter,
        "GL_TEXTURE_EXTERNAL_OES", "GL_OES_EGL_image_external",
        "GL_OES_EGL_image_external_essl3", "baseExternalAvailable", "useEs3Shader", "samplerExternalOES",
        "uTextureMatrix", "eglGetProcAddress", "wlc_gles_external_texture_copy")
    external_create = adapter.split("GLuint wlc_gles_external_texture_create", 1)[1].split(
        "bool wlc_gles_external_texture_copy", 1)[0]
    assert "glActiveTexture(GL_TEXTURE0)" in external_create, (
        "SurfaceTexture texture name must be bound on texture unit zero")
    assert "glBindTexture(kTextureExternalOes, 0)" not in external_create, (
        "SurfaceTexture constructor requires its external texture name to remain bound")

    android_target = cmake.split("if(ANDROID)", 1)[1]
    require(android_target, "src/main/cpp/wlc_gles_external_texture_adapter.cpp")
    host_shader_smoke = cmake.split("add_executable(wlc_gles_shader_manager_smoke", 1)[1].split(")", 1)[0]
    assert "wlc_gles_external_texture_adapter.cpp" not in host_shader_smoke, (
        "Android-only external image adapter must not enter the host GLES stub target")

    video_frame_scheduler = graphics.split(
        "public synchronized void scheduleVideoFrame", 1)[1].split(
        "public synchronized Future<Boolean> deleteVideoSource", 1)[0]
    assert "NativeGraphics.frameBegin(" not in video_frame_scheduler, (
        "video updates must not bypass Consumer scene composition")
    assert "textureDrawRegionFit(" not in video_frame_scheduler, (
        "video updates must not draw a fullscreen overlay outside the scene")

    require(engine_workflow,
        "0.37.1-video-frame-conversion-dedupe-build1",
        "0.47.4-video-loop-boundary-telemetry-build1",
        "engine/video-single-poll-wakeup-diagnostic-v1",
        "engine/video-frame-conversion-dedupe-v1",
        "Проверить Engine Video Texture Bridge",
        "Выбрать MP4 для Video Bridge теста",
        "VIDEO_TEXTURE_BRIDGE PASS:", "nativeVideoSourcePresent", "nativeVideoSourceStats", "nativeVideoSourceLoopTimingStats", "distinct_source_frames", "measured_source_fps", "timestamp_api", "Video bridge loop-boundary timing:", "timestamp_loop_boundaries=", "completed_loop_fps=", "conversion_path_increment_estimate_ms=", "VideoEngine resumed presentations but distinct decoded timestamps did not advance",
        "Быстрая проверка EGL (автозакрытие)",
        "Расширенная GPU-регрессия (долгая)")
    require(video_docs,
        "Each renderer session permits at most two live video sources",
        "4096 px per dimension and 64 MiB",
        "Engine's shared GPU budget",
        "source-backed playback path does not draw directly to the Surface", "Continuous Engine frame pump", "16 ms", "does not depend on SurfaceTexture callback delivery")

    require(native_workflow,
        "ChatWallNative-0.37.1-video-frame-conversion-dedupe-build1",
        "Java_com_chatwallcore_NativeGraphics_nativeCreateVideoSource",
        "Java_com_chatwallcore_NativeGraphics_nativeUpdateVideoSource", "Java_com_chatwallcore_NativeGraphics_nativeUpdateVideoSourceIfChanged",
        "Java_com_chatwallcore_NativeGraphics_nativeDeleteVideoSource",
        "wlc_graphics_video_source_create",
        "wlc_graphics_video_source_update",
        "wlc_graphics_video_source_delete")


    loop_timing_method = graphics.split("boolean recordFrameTimestamp()", 1)[1].split(
        "public static final class Renderer", 1)[0]
    assert "timestamp < previous" in loop_timing_method and "loopBoundaryCount.incrementAndGet()" in loop_timing_method, (
        "a positive SurfaceTexture timestamp regression must be counted as an observed loop boundary")
    pump_timing_method = graphics.split("public synchronized boolean startVideoFramePump", 1)[1].split(
        "public synchronized void stopVideoFramePump", 1)[0]
    for token in ("pollStartNs", "nativeUpdateTotalNs", "convertedUpdateTotalNs",
                  "duplicateUpdateTotalNs", "maxFramePumpIntervalNs"):
        assert token in pump_timing_method, "missing frame-pump timing counter: " + token
    loop_stats_method = graphics.split("getVideoSourceLoopTimingStats", 1)[1].split(
        "Creates an Engine-owned SurfaceTexture source", 1)[0]
    assert "new long[] {" in loop_stats_method and "lastCompletedLoopFrameCount" in loop_stats_method, (
        "loop timing snapshot must expose completed-loop and current-loop metrics")
    require(core, "nativeVideoSourceLoopTimingStats", "getVideoSourceLoopTimingStats")
    require(engine, "nativeVideoSourceLoopTimingStats", "Video bridge loop-boundary timing:",
            "timestamp_loop_boundaries=", "completed_loop_fps=", "conversion_path_increment_estimate_ms=")

    timestamp_state = read("native/src/main/cpp/wlc_video_frame_timestamp.h")
    timestamp_smoke = read("native/src/test/video_frame_timestamp_dedupe_smoke.cpp")
    require(timestamp_state, "should_convert", "record_converted",
            "timestamp_ns <= 0", "timestamp_ns != last_timestamp_ns")
    require(timestamp_smoke, "state.should_convert(100)", "state.should_convert(101)",
            "state.should_convert(1)", "state.should_convert(0)")
    dedupe_callback = jni.split("bool updateSurfaceTextureFrameIfChanged", 1)[1].split(
        "bool copyJavaString", 1)[0]
    assert dedupe_callback.index('"updateTexImage"') < dedupe_callback.index('"getTimestamp"') < dedupe_callback.index(
        'frameTimestamp == previousTimestampNs') < dedupe_callback.index('"getTransformMatrix"'), (
        "timestamp equality must be checked after latching and before transform readback")
    dedupe_native = native_core.split("wlc_graphics_internal_video_source_update_if_changed", 1)[1].split(
        "wlc_graphics_video_source_delete", 1)[0]
    assert dedupe_native.index("should_convert(frameTimestamp)") < dedupe_native.index(
        "copyExternalTextureToRenderTarget"), "duplicate timestamps must skip the OES-to-RGBA blit"
    assert "wlc_graphics_internal_video_source_update_if_changed" not in public_api, (
        "timestamp-aware JNI bridge must not expand the public C API")

    print("Engine video texture bridge static guards: PASS")


if __name__ == "__main__":
    main()
