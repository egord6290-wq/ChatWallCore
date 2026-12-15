#!/usr/bin/env python3
"""Package the standalone Chat Live Wallpapers Consumer without Engine payloads."""
import argparse
import ast
from pathlib import Path


REQUIRED = (
    '__id__ = "chat_live_wallpapers_next"',
    '__version__ = "0.7.11-chat-bubble-dialog-compat-build1"',
    '__build_marker__ = "20261216-consumer-chat-bubble-dialog-compat-024"',
    "class EngineRuntime(object):",
    "class ChatLiveWallpapersNextPlugin(BasePlugin):",
    "class DiagnosticLogBuffer(object):",
    "Settings: calls=%d rows=%d bubble_rows=%d",
    "self._settings_build_calls += 1",
    "create_settings returned:",
    "create_settings entered",
    "class ChatAssignmentStore(object):",
    "class EngineAssetCacheClient(object):",
    "class EngineNativeRendererClient(object):",
    "class EngineVideoSessionClient(object):",
    "class _ChatWallpaperVideoPreparedCallback",
    "class _ChatWallpaperVideoSizeCallback",
    "class _ChatWallpaperVideoErrorCallback",
    "class _ChatWallpaperVideoFrameCallback",
    "class _ChatWallpaperCodecPreparedCallback",
    "class _ChatWallpaperCodecErrorCallback",
    "def _present_video_locked",
    "def _present_video_frame_worker",
    "def require_video_bridge(self):",
    "def video_diagnostics_available(self):",
    "def media_codec_video_available(self):",
    "def media_codec_video_diagnostics_available(self):",
    "MediaCodec backend setup failed; falling back to MediaPlayer",
    "MP4 MediaCodec decoder stats:",
    "video_media_codec_control",
    "create_media_codec_video_session_from_source",
    "video.texture_bridge.playback_position_diagnostics",
    "def diagnostic_snapshot(self):",
    "def _new_video_diagnostic_state():",
    "def _video_position_observation(",
    "def _video_probe_cadence(",
    "def _video_internal_transition_probe(",
    "VIDEO_INTERNAL_TRANSITION_MS = (2000, 4000)",
    "MP4 source-internal transition probe:",
    "MP4 media-loop edge probe:",
    "def _video_engine_regression_observation(",
    "last_logged_engine_regression_realtime_ns",
    "regression_age_ms=", "last_frame_arrival_age_ms=",
    "MP4 MediaPlayer loop boundary candidate:",
    "listener_stats[26]", "listener_stats[27]", "listener_stats[28]",
    "def _video_stats_worker(self, token, callback_seq):",
    "video_source_stats",
    "video_frame_listener_stats",
    "MP4 Engine timestamp regression:",
    "MP4 consumer frame timing:",
    "def present_texture(self, texture_id):",
    "class ChatWallpaperSurfaceHost(object):",
    "class _PhotoViewerFullscreenHook(MethodHook):",
    "class _MessageDrawableBubbleHook(MethodHook):",
    'identityHashCode(param)',
    "def _install_message_drawable_hooks(self):",
    "boolean_name = \"boolean\"",
    "class _BubbleOpacitySeekBarDelegate",
    "setSeparatorsCount(8)",
    "class _BubbleOpacityDialogButtonClick",
    "android.view.View$OnClickListener",
    "builder.setItems(",
    "dialog.getButton(-1)",
    "positive_button.setOnClickListener(callback)",
    "def _log_bubble_hook_stats_if_needed(self):",
    "def _begin_message_bubble_draw(self, drawable):",
    "message_bubble_style_v1",
    "message_bubble_in_opacity_v1",
    "message_bubble_out_opacity_v1",
    "class _RoundVideoDiagnosticRunnable",
    "def _install_photo_viewer_hooks",
    "def _set_fullscreen_video_active",
    "def _start_round_video_diagnostics",
    "def _stop_round_video_diagnostics",
    "def _poll_round_video_diagnostics",
    "def _round_diag_media_state",
    "def _round_diag_hierarchy",
    "def _round_diag_is_round_video_for_chat",
    "def _round_diag_find_round_container",
    "def _round_layer_move_host",
    "def _ensure_round_video_layer_order",
    "detachViewFromParent",
    "attachViewToParent",
    "def set_visible",
    "def normalize_media_mime",
    "def media_extension_for_detected_mime",
    "def is_mp4_container_header",
    "def compute_video_output_size",
    "MediaMetadataRetriever",
    "TextureView",
    "SurfaceTextureListener",
    "class MediaSourceCatalog(object):",
    "def open_media_picker",
    "MAX_VIDEO_SOURCE_BYTES = 256 * 1024 * 1024",
    "def _find_activity_result_method",
    "class _MediaPickerResultHook(MethodHook):",
    "self.hook_method(method, callback)",
    "def _import_source_worker",
    "def _decode_static_bitmap",
    "def compute_bitmap_sample_size",
    "def is_duplicate_picker_result",
    "ACTION_OPEN_DOCUMENT",
    "BitmapFactory",
    'self.get_setting("media_sources_v1", "")',
    'self.get_setting("assignments_v1", "")',
    "def set_global_assignment",
    "def _make_source_action_handler",
    "Settings action clicked:",
    "on_click=self._make_source_action_handler(",
    "def handle_click(view)",
    "class _SourcePickerDialogClick",
    "class _ActionMenuDialogClick",
    "def _register_chat_menu_item",
    "MenuItemType.CHAT_ACTION_MENU",
    "def open_chat_menu",
    "def _show_action_menu",
    "Выбрать обои для этого чата",
    "Выбрать общие обои",
    "def _cleanup_unreferenced_media_sources",
    "previous_assignment",
    "def set_chat_assignment",
    "def clear_chat_assignment",
    "def show_logs_dialog",
    "def copy_logs_to_clipboard",
    "def copy_compact_logs_to_clipboard",
    "def clear_logs",
    "get_runtime_api",
    "api_version",
    "api_revision",
    "renderer.atomic_scene",
    "renderer.consumer_leases",
    "render_scene",
    "asset_preload",
    "on_plugin_unload",
)
FORBIDDEN = (
    "CHATWALL DEX BEGIN",
    "CHATWALL NATIVE BEGIN",
    "base64.b64decode",
    "lzma.decompress",
    "DexClassLoader",
    "android.opengl",
    "EGL14",
    "GLES20",
    "System.load",
    "nativeGraphicsLoadFromPath",
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    source = args.source.read_text(encoding="utf-8")
    missing = [item for item in REQUIRED if item not in source]
    forbidden = [item for item in FORBIDDEN if item in source]
    if missing:
        raise SystemExit("Missing Consumer foundation contract: " + repr(missing))
    if forbidden:
        raise SystemExit("Consumer must not embed/load Engine or call EGL/GLES: " + repr(forbidden))
    ast.parse(source, filename=str(args.source))
    compile(source, str(args.output), "exec")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(source, encoding="utf-8")
    print("Created %s (%d bytes)" % (args.output, args.output.stat().st_size))


if __name__ == "__main__":
    main()
