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
        '__version__ = "0.48.6-mediacodec-production-loop-backend-build1"',
        '__build_marker__ = "20261215-engine-mediacodec-production-loop-backend-034"',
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
        "PlaybackInfoListener", "PlaybackCompletionListener", "MediaPlayer playback telemetry:", "MediaPlayer playback summary:", "playback_window_seconds", "continuous_window_seconds=", "distinct_frame_samples", "Decoded source frames stalled for more than 3 seconds during playback", "MediaPlayer position stalled for more than 3 seconds during playback", "MediaPlayer stopped before the continuous playback window ended", "position_advanced=", "VideoEngine resumed presentations but distinct decoded timestamps did not advance", "Video bridge pause/resume telemetry:", "Video bridge SurfaceTexture callback telemetry:", "videoFrameListenerStats", "listener_callbacks_delta=", "listener_accepted_delta=", "listener_dispatch_failures_delta=",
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
        'VERSION = "0.30.14-mediacodec-production-loop-backend-build1"',
        "createVideoEngineForRenderer", "videoCreateSessionFromSource",
        "videoFrameListenerStats", "videoDiagnosticReinstallFrameListener", "videoDiagnosticReinstallFrameListenerOnDedicatedThread", "videoFrameCallbackThreadName", "nativeVideoSourceCreate", "nativeVideoSourceUpdate", "nativeVideoSourceDelete",
        "nativeVideoSourcePresent", "nativeVideoSourceStats",
        "isBoundToRenderer", "entry.getValue().release()")
    require(graphics,
        "class VideoSourceState", "createVideoSource", "updateVideoSource",
        "deleteVideoSource", "scheduleVideoFrame", "nativeCreateVideoSource",
        "nativeUpdateVideoSource", "nativeUpdateVideoSourceIfChanged", "nativeDeleteVideoSource",
        "presentVideoSource", "getVideoSourceStats", "recordFrameTimestamp", "distinctFrameTimestamps", "duplicateFrameTimestamps", "nonMonotonicFrameTimestamps", "firstFrameTimestampNs", "lastFrameTimestampNs", "frameUpdateFailures.incrementAndGet", "frameConversions", "nativeUpdateVideoSourceIfChanged",
        "lastFrameIntervalNs", "lastTimestampRegressionGapNs", "maxTimestampRegressionGapNs",
        "lastTimestampBeforeRegressionNs", "lastTimestampAfterRegressionNs", "System.nanoTime()",
        "newInstance(Integer.valueOf((int) handles[1]))",
        "setDefaultBufferSize", "framePending.compareAndSet(false, true)", "Runnable frameListener", "frameHandler",
        "frameHandler.getClass().getMethod(\"post\", Runnable.class)", "videoSurfaceTextures.clear()", "ScheduledExecutorService", "scheduleWithFixedDelay", "startVideoFramePump", "stopVideoFramePump", "framePumpFuture", "VIDEO_FRAME_PUMP_INTERVAL_MS")
    require(graphics,
        "loopCacheTextureId", "loopCacheReady", "loopCacheCaptures", "loopCacheRestores",
        "loopCacheFailures", "mediaPlayerLoopBoundaries", "timestampLoopBoundaries",
        
        "frameSequence", "framePumpGeneration", "captureLoopCacheIfNeeded",
        "notifyVideoLoopBoundary", "copyVideoTextureToRenderTarget", "resetVideoLoopCache",
        "nativeExecuteEffects")
    assert "startVideoFramePump(final long sourceId,\n                final Runnable frameListener, final Object frameHandler) {" in graphics
    assert "return startVideoFramePump(sourceId, frameListener, frameHandler, null);" in graphics, (
        "the three-argument diagnostic pump API must remain source-compatible")
    timestamp_method = graphics.split("boolean recordFrameTimestamp()", 1)[1].split(
        "public static final class Renderer", 1)[0]
    assert "timestampLoopBoundaries.incrementAndGet()" in timestamp_method, (
        "timestamp regressions must remain separately observable as loop-boundary evidence")
    source_create = graphics.split("public synchronized Future<long[]> createVideoSource", 1)[1].split(
        "public synchronized Future<Boolean> updateVideoSource", 1)[0]
    assert "renderTargetCreate(sessionId, width, height)" in source_create
    assert "new VideoSourceState(surfaceTexture, handles[2], loopCacheTextureId)" in source_create
    assert "nativeDeleteTexture(sessionId, loopCacheTextureId)" in source_create
    loop_copy = graphics.split("private boolean copyVideoTextureToRenderTarget", 1)[1].split(
        "private void captureLoopCacheIfNeeded", 1)[0]
    assert "nativeExecuteEffects" in loop_copy and "new int[] {0}" in loop_copy
    assert "frameBegin(" not in loop_copy and "frameEnd(" not in loop_copy
    boundary = graphics.split("public synchronized void notifyVideoLoopBoundary", 1)[1].split(
        "public synchronized Future<Boolean> deleteVideoSource", 1)[0]
    assert boundary.index("frameSequence.get() > frameSequenceAtBoundary") < boundary.index(
        "copyVideoTextureToRenderTarget"), "a newly decoded loop frame must win over the cached frame"
    assert "framePumpGeneration.get() != pumpGenerationAtBoundary" in boundary
    delete_video = graphics.split("public synchronized Future<Boolean> deleteVideoSource", 1)[1].split(
        "public synchronized Future<Long> createTexture", 1)[0]
    assert "nativeDeleteTexture(sessionId, state.loopCacheTextureId)" in delete_video
    pump = graphics.split("public synchronized boolean startVideoFramePump", 1)[1].split(
        "public synchronized void stopVideoFramePump", 1)[0]
    assert pump.index("monitor.run()") < pump.index("nativeUpdateVideoSourceIfChanged")
    assert "if (converted) state.frameSequence.incrementAndGet()" in pump and "if (converted && newFrame) captureLoopCacheIfNeeded(state)" in pump

    callback_path = graphics.split("public synchronized void scheduleVideoFrame", 1)[1].split(
        "public synchronized boolean startVideoFramePump", 1)[0]
    assert "if (converted) state.frameSequence.incrementAndGet()" in callback_path and "if (converted && newFrame) captureLoopCacheIfNeeded(state)" in callback_path, (
        "a callback-driven first conversion must also seed the cache")
    manual_path = graphics.split("public synchronized Future<Boolean> updateVideoSource", 1)[1].split(
        "// Engine-internal access only;", 1)[0]
    assert "if (updateStatus == 2) state.frameSequence.incrementAndGet()" in manual_path and "if (updateStatus == 2 && newFrame) captureLoopCacheIfNeeded(state)" in manual_path, (
        "a manually sampled first conversion must also seed the cache")

    require(video, "LOOP_MONITOR_INTERVAL_NS", "LOOP_POSITION_WRAP_TOLERANCE_MS",
        "playbackDurationMs", "lastPlaybackPositionMs", "checkForLoopBoundary",
        "notifyVideoLoopBoundary", "resetVideoLoopCache", "getCurrentPosition",
        "renderer.startVideoFramePump", "renderer.stopVideoFramePump",
        "renderer.deleteVideoSource(oldSource)", "MediaPlayer", "setLooping", "Boolean.TRUE")
    loop_start = video.split("public synchronized boolean start()", 1)[1].split(
        "private void checkForLoopBoundary", 1)[0]
    assert "checkForLoopBoundary()" in loop_start and "renderer.startVideoFramePump" in loop_start
    loop_check = video.split("private void checkForLoopBoundary()", 1)[1].split(
        "public synchronized void pause()", 1)[0]
    assert "previous >= durationMs - tolerance" in loop_check and "position <= tolerance" in loop_check
    first_lock = loop_check.index("synchronized (this)")
    position_query = loop_check.index("invoke(currentPlayer")
    second_lock = loop_check.index("synchronized (this)", first_lock + 1)
    assert first_lock < position_query < second_lock, (
        "MediaPlayer position reflection must happen outside the VideoEngine monitor")
    pause_block = video.split("public synchronized void pause()", 1)[1].split(
        "public synchronized boolean resume()", 1)[0]
    assert "lastPlaybackPositionMs=-1" in pause_block
    release_block = video.split("private void releaseObjects(boolean keepSource)", 1)[1].split(
        "public synchronized boolean isPrepared()", 1)[0]
    assert "playbackDurationMs=0" in release_block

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
    assert "nonMonotonicFrameTimestamps.incrementAndGet();\n                    timestampLoopBoundaries.incrementAndGet();\n                    return true;" in timestamp_method, (
        "a loop-boundary timestamp reset must still notify the Consumer of a new frame")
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
        "0.48.6-mediacodec-production-loop-backend-build1",
        "engine/video-single-poll-wakeup-diagnostic-v1",
        "engine/video-frame-conversion-dedupe-v1",
        "Проверить Engine Video Texture Bridge",
        "Выбрать MP4 для Video Bridge теста",
        "VIDEO_TEXTURE_BRIDGE PASS:", "nativeVideoSourcePresent", "nativeVideoSourceStats", "distinct_source_frames", "measured_source_fps", "timestamp_api", "VideoEngine resumed presentations but distinct decoded timestamps did not advance",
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
