#!/usr/bin/env python3
# MediaCodec backend is opt-in; MediaPlayer remains the compatibility fallback.
"""Host contract and state-machine checks for the clean live wallpapers Consumer."""
import argparse
import ast
from pathlib import Path


REQUIRED_SOURCE = (
    '__id__ = "chat_live_wallpapers_next"',
    '__version__ = "0.7.18-bubble-native-rounding-probe-build1"',
    '__build_marker__ = "20261217-consumer-bubble-native-rounding-probe-035"',
    "class EngineRuntime(object):",
    "class ChatSessionRegistry(object):",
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
    "last_callback_gap_ns", "last_present_gap_ns",
    "listener_stats[26]", "listener_stats[27]", "listener_stats[28]",
    "len(listener_stats) < 29",
    "MP4 MediaPlayer loop boundary candidate:",
    "catalog_duration_ms=", "player_duration_ms=", "remaining_ms=",
    "def _video_stats_worker(self, token, callback_seq):",
    "MP4 Engine timestamp regression:",
    "MP4 consumer frame timing:",
    "time.monotonic_ns()",
    "source_stats[12]", "source_stats[15]", "source_stats[16]",
    "def present_texture(self, texture_id):",
    "class ChatWallpaperSurfaceHost(object):",
    "class _ChatWallpaperTextureCallback(dynamic_proxy(_SurfaceTextureListenerIface)):",
    "def normalize_media_mime",
    "def media_extension_for_detected_mime",
    "def is_mp4_container_header",
    "def compute_video_output_size",
    "MAX_VIDEO_SOURCE_BYTES = 256 * 1024 * 1024",
    "MediaMetadataRetriever",
    "extractMetadata(24)",
    "def _find_background_anchor",
    "class MediaSourceCatalog(object):",
    "def compute_bitmap_sample_size",
    "def is_duplicate_picker_result",
    "def open_media_picker",
    "def _find_activity_result_method",
    "class _MediaPickerResultHook(MethodHook):",
    "self.hook_method(method, callback)",
    "def _import_source_worker",
    "def _decode_static_bitmap",
    "ACTION_OPEN_DOCUMENT",
    "onActivityResultFragment",
    "BitmapFactory",
    "MAX_SOURCE_BYTES",
    'self.get_setting("media_sources_v1", "")',
    "asset_client.preload",
    "def is_referenced",
    'self.get_setting("assignments_v1", "")',
    "def set_global_assignment",
    "def _make_source_action_handler",
    "Settings action clicked:",
    "on_click=self._make_source_action_handler(",
    "def handle_click(view)",
    "class _SourcePickerDialogClick",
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
    'dialog=%d fragment=%d',
    "class DiagnosticLogBuffer(object):",
    "def copy_logs_to_clipboard",
    "def copy_compact_logs_to_clipboard",
    "def show_logs_dialog",
    "def clear_logs",
    "Отладка и логи",
    "class _ChatLifecycleHook(MethodHook):",
    "class _MessageDrawableBubbleHook(MethodHook):",
    "class _MessageBubbleFactoryHook(MethodHook):",
    "MESSAGE_BUBBLE_FACTORY_SPECS",
    "MESSAGE_BUBBLE_FACTORY_ROUNDING = 1.0",
    "drawable.setRoundingRadius(float(MESSAGE_BUBBLE_FACTORY_ROUNDING))",
    "MessageDrawable.setRoundingRadius(float) unavailable",
    "styled=%d rounding=%.2f",
    "def _install_message_bubble_factory_hook(self):",
    "def _factory_message_bubble_drawable(self, cell, key, original):",
    "WeakHashMap",
    "Theme.getThemeDrawable(key)",
    "param.setResult(replacement)",
    'identityHashCode(param)',
    "def _load_bubble_preferences(self):",
    "def _install_message_drawable_hooks(self):",
    "boolean_name = \"boolean\"",
    "MessageDrawable.drawCached(Canvas, PathDrawParams, boolean)",
    "class _BubbleOpacitySeekBarDelegate",
    "class _BubbleOpacityDialogButtonClick",
    "android.view.View$OnClickListener",
    "setSeparatorsCount(8)",
    "needVisuallyDivideSteps",
    "def _show_bubble_opacity_dialog(self, direction):",
    'builder.setPositiveButton("Готово", None)',
    "dialog.getButton(-1)",
    "positive_button.setOnClickListener(callback)",
    "def _record_bubble_geometry_probe_rejection(self, reason):",
    '"no_active_dialog": 0',
    '"no_wallpaper_host": 0',
    '"texture_not_found": 0',
    '"texture_unmeasured": 0',
    '"path_unavailable": 0',
    "Bubble geometry probe: samples=%d remaining=%d rejections=%s",
    "def _capture_message_bubble_geometry(self, param):",
    'self._record_bubble_geometry_probe_rejection("no_active_dialog")',
    'self._record_bubble_geometry_probe_rejection("no_wallpaper_host")',
    'self._record_bubble_geometry_probe_rejection("texture_not_found")',
    'self._record_bubble_geometry_probe_rejection("texture_unmeasured")',
    'self._record_bubble_geometry_probe_rejection("path_unavailable")',
    "if dialog_id is None:",
    "if host is None:",
    "if view is None:",
    "if int(view.getWidth()) <= 0 or int(view.getHeight()) <= 0:",
    "# Count only eligible host-backed attempts.",
    "self._bubble_geometry_probe_remaining = remaining - 1",
    "self._bubble_geometry_probe_remaining = 8",
    "self._bubble_geometry_probe_remaining = remaining - 1",
    "path.computeBounds(bounds, True)",
    "canvas.getMatrix()",
    "canvas.getClipBounds(clip)",
    "Bubble geometry probe %d/8:",
    "self._bubble_geometry_probe_samples += 1",
    "def _log_bubble_hook_stats_if_needed(self):",
    "def _begin_message_bubble_draw(self, drawable):",
    "def _end_message_bubble_draw(drawable, state):",
    'message_bubble_in_opacity_v1',
    'message_bubble_out_opacity_v1',
    'MessageDrawable.drawCached hook',
    "class _PhotoViewerFullscreenHook(MethodHook):",
    "class ChatLiveWallpapersNextPlugin(BasePlugin):",
    "def _install_photo_viewer_hooks",
    "def _on_photo_viewer_fullscreen_state",
    "def _set_fullscreen_video_active",
    "get_runtime_api",
    "api_revision",
    "renderer.atomic_scene",
    '"createView"',
    '"onResume"',
    '"onPause"',
    '"onFragmentDestroy"',
    "def _find_chat_method",
    "def _install_chat_hooks",
    "def _on_chat_lifecycle",
    "getSuperclass()",
    'getSimpleName()) != "ChatActivity"',
    "def on_plugin_unload",
)
FORBIDDEN_SOURCE = (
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
    "_native_call(",
    "createNativeRenderer",
)


def load_java_int_coercer(source):
    tree = ast.parse(source)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == "_coerce_java_int"
    )
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {}
    exec(compile(ast.fix_missing_locations(module), "<java_int_coercer>", "exec"), namespace)
    return namespace["_coerce_java_int"]


def test_java_int_coercer(coercer):
    class JavaLong:
        def __init__(self, value): self.value = str(value)
        def __int__(self): raise TypeError("Java boxed Long does not expose Python __int__")
        def __str__(self): return self.value
    assert coercer(JavaLong("-2442742151"), "dialog_id") == -2442742151
    assert coercer(JavaLong("1750186969"), "dialog_id") == 1750186969
    try:
        coercer(True, "dialog_id")
        raise AssertionError("bool must not be accepted as an integer identity")
    except TypeError:
        pass


def load_video_position_observation(source):
    tree = ast.parse(source)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == "_video_position_observation"
    )
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {}
    exec(compile(ast.fix_missing_locations(module), "<video_position_observation>", "exec"), namespace)
    return namespace["_video_position_observation"]


def load_video_probe_helpers(source):
    tree = ast.parse(source)
    nodes = [
        item for item in tree.body
        if isinstance(item, ast.FunctionDef)
        and item.name in ("_video_probe_cadence", "_video_internal_transition_probe")
    ]
    namespace = {
        "VIDEO_INTERNAL_TRANSITION_MS": (2000, 4000),
        "VIDEO_INTERNAL_TRANSITION_WINDOW_MS": 250,
        "VIDEO_PROBE_ARM_WINDOW_MS": 800,
    }
    module = ast.Module(body=nodes, type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), "<video_probe_helpers>", "exec"), namespace)
    return namespace["_video_probe_cadence"], namespace["_video_internal_transition_probe"]


def test_video_transition_probe(cadence, transition):
    assert cadence(1000, 5991) == 12
    assert cadence(1500, 5991) == 2
    assert cadence(3200, 5991) == 2
    assert cadence(5200, 5991) == 2
    assert cadence(3000, 5991) == 12
    assert transition(1750) == ("internal_cycle_1", -250)
    assert transition(2000) == ("internal_cycle_1", 0)
    assert transition(4250) == ("internal_cycle_2", 250)
    assert transition(1700) is None
    assert transition(-1) is None


def test_video_position_observation(observe):
    state = {
        "last_player_position_ms": 9900,
        "last_player_position_sample_ns": 1,
    }
    wrapped = observe(state, 10000, 25, 1, 200000001)
    assert wrapped["position_regressed"] is True
    assert wrapped["loop_boundary_candidate"] is True
    assert wrapped["remaining_ms"] == 9975
    assert wrapped["previous_position_ms"] == 9900
    assert wrapped["sample_gap_ms"] == 200.0
    assert state["last_player_position_ms"] == 25

    forward = observe(state, 10000, 225, 1, 400000001)
    assert forward["position_regressed"] is False
    assert forward["loop_boundary_candidate"] is False
    assert forward["remaining_ms"] == 9775

    unavailable = observe(state, -1, -1, -1, 600000001)
    assert unavailable["position_regressed"] is False
    assert unavailable["remaining_ms"] == -1
    assert state["last_player_position_ms"] == 225


def load_video_engine_regression_observation(source):
    tree = ast.parse(source)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef)
        and item.name == "_video_engine_regression_observation"
    )
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {}
    exec(compile(ast.fix_missing_locations(module), "<video_engine_regression_observation>", "exec"), namespace)
    return namespace["_video_engine_regression_observation"]


def test_video_engine_regression_observation(observe):
    state = {"last_logged_engine_regression_realtime_ns": 0}
    stats = [0] * 18
    stats[6] = 1
    stats[12] = 750000000
    stats[13] = 750000000
    stats[14] = 1000000000
    stats[15] = 5900000000
    stats[16] = 100000000
    stats[17] = 1100000000
    first = observe(state, stats, 1200000000)
    assert first["is_new"] is True
    assert first["previous_pts_ms"] == 5900.0
    assert first["next_pts_ms"] == 100.0
    assert first["frame_gap_ms"] == 750.0
    assert first["regression_age_ms"] == 200.0
    assert first["last_frame_arrival_age_ms"] == 100.0
    repeated = observe(state, stats, 1300000000)
    assert repeated["is_new"] is False
    assert repeated["regression_age_ms"] == 300.0

    stats[14] = 1400000000
    stats[15] = 100000000
    stats[16] = 200000000
    second = observe(state, stats, 1500000000)
    assert second["is_new"] is True
    assert second["previous_pts_ms"] == 100.0
    assert second["next_pts_ms"] == 200.0


def load_registry(source: str):
    tree = ast.parse(source)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.ClassDef) and item.name == "ChatSessionRegistry"
    )
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {}
    exec(compile(ast.fix_missing_locations(module), "<ChatSessionRegistry>", "exec"), namespace)
    return namespace["ChatSessionRegistry"]


def test_registry(registry_class) -> None:
    registry = registry_class()
    registry.on_create(11, 101)
    registry.on_create(22, 202)

    first = registry.on_resume(11, 101)
    assert first["active_fragment"] == 11 and first["active_dialog"] == 101
    first_generation = first["generation"]

    second = registry.on_resume(22, 202)
    assert second["active_fragment"] == 22 and second["active_dialog"] == 202
    assert second["generation"] > first_generation

    # A late pause from the previous fragment must not clear the new active chat.
    stale_pause = registry.on_pause(11)
    assert stale_pause["active_fragment"] == 22
    assert stale_pause["active_dialog"] == 202

    paused = registry.on_pause(22)
    assert paused["active_fragment"] is None and paused["active_dialog"] is None
    assert paused["last_dialog"] == 202

    registry.on_resume(11, 101)
    destroyed = registry.on_destroy(11)
    assert destroyed["active_fragment"] is None
    assert destroyed["last_dialog"] == 101
    assert destroyed["known_fragments"] == 1

    registry.on_resume(22, 202)
    registry.clear()
    cleared = registry.snapshot()
    assert cleared["active_fragment"] is None
    assert cleared["active_dialog"] is None
    assert cleared["last_dialog"] is None
    assert cleared["known_fragments"] == 0


def load_assignment_store(source):
    tree = ast.parse(source)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.ClassDef) and item.name == "ChatAssignmentStore"
    )
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {"json": __import__("json")}
    exec(compile(ast.fix_missing_locations(module), "<ChatAssignmentStore>", "exec"), namespace)
    return namespace["ChatAssignmentStore"]


def test_assignment_store(store_class) -> None:
    persisted = {"value": ""}
    events = []
    store = store_class(
        lambda: persisted["value"],
        lambda raw: persisted.__setitem__("value", raw),
        logger=events.append,
    )
    assert store.resolve(101) is None
    store.set_global("asset:global")
    assert store.is_referenced("asset:global")
    assert store.resolve(101) == "asset:global"
    store.set_chat(-100123, "asset:private")
    assert store.resolve(-100123) == "asset:private"
    assert store.resolve(101) == "asset:global"
    store.set_chat(202, store_class.OFF)
    assert store.resolve(202) is None
    store.clear_chat(202)
    assert store.resolve(202) == "asset:global"

    restored = store_class(
        lambda: persisted["value"],
        lambda raw: persisted.__setitem__("value", raw),
        logger=events.append,
    )
    assert restored.resolve(-100123) == "asset:private"
    assert restored.resolve(202) == "asset:global"
    assert restored.snapshot()["chat_overrides"] == 1

    restored.set_global(None)
    assert restored.resolve(202) is None
    assert restored.resolve(-100123) == "asset:private"
    try:
        restored.set_chat(0, "asset:invalid")
        raise AssertionError("dialog_id=0 must be rejected")
    except ValueError:
        pass
    assert events == []




def load_media_source_catalog(source):
    tree = ast.parse(source)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.ClassDef) and item.name == "MediaSourceCatalog"
    )
    helper = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == "compute_video_output_size"
    )
    module = ast.Module(body=[helper, node], type_ignores=[])
    namespace = {"json": __import__("json"), "MAX_VIDEO_OUTPUT_DIMENSION": 2048}
    exec(compile(ast.fix_missing_locations(module), "<MediaSourceCatalog>", "exec"), namespace)
    return namespace["MediaSourceCatalog"]


def test_media_source_catalog(catalog_class) -> None:
    persisted = {"value": ""}
    events = []
    catalog = catalog_class(
        lambda: persisted["value"],
        lambda raw: persisted.__setitem__("value", raw),
        logger=events.append,
    )
    source_id = "a" * 32
    record = {
        "source_id": source_id,
        "relative_path": "chat_live_wallpapers_next/sources/" + source_id + ".png",
        "mime_type": "image/png",
        "display_name": "wallpaper.png",
        "size_bytes": 2048,
        "width": 1920,
        "height": 1080,
        "created_at": "2026-12-12T00:00:00",
    }
    added = catalog.add(record)
    assert added["source_id"] == source_id
    assert catalog.get(source_id)["width"] == 1920
    assert catalog.get(source_id)["kind"] == "image"  # legacy schema-1 records remain valid
    video_id = "c" * 32
    video = {
        "source_id": video_id,
        "relative_path": "chat_live_wallpapers_next/sources/" + video_id + ".mp4",
        "mime_type": "video/mp4",
        "kind": "video",
        "display_name": "clip.mp4",
        "size_bytes": 4 * 1024 * 1024,
        "width": 3840,
        "height": 2160,
        "duration_ms": 12500,
        "rotation_degrees": 90,
        "created_at": "2026-12-13T00:00:00",
    }
    added_video = catalog.add(video)
    assert added_video["kind"] == "video"
    assert (added_video["output_width"], added_video["output_height"]) == (1152, 2048)
    assert catalog.snapshot()["source_count"] == 2

    restored = catalog_class(
        lambda: persisted["value"],
        lambda raw: persisted.__setitem__("value", raw),
        logger=events.append,
    )
    assert restored.list_sources()[0]["display_name"] == "wallpaper.png"
    assert restored.get(video_id)["duration_ms"] == 12500
    assert restored.remove(video_id)["mime_type"] == "video/mp4"
    assert restored.remove(source_id)["mime_type"] == "image/png"
    assert restored.get(source_id) is None
    assert restored.snapshot()["source_count"] == 0

    invalid = dict(record)
    invalid["source_id"] = "b" * 32
    invalid["relative_path"] = "../../outside.png"
    try:
        catalog_class._validate(invalid)
        raise AssertionError("path traversal must be rejected")
    except ValueError:
        pass
    invalid = dict(record)
    invalid["mime_type"] = "image/gif"
    try:
        catalog_class._validate(invalid)
        raise AssertionError("animated/unsupported MIME must be rejected in static import stage")
    except ValueError:
        pass
    invalid = dict(video)
    invalid["duration_ms"] = 0
    try:
        catalog_class._validate(invalid)
        raise AssertionError("zero-duration MP4 must be rejected")
    except ValueError:
        pass
    invalid = dict(video)
    invalid["relative_path"] = "chat_live_wallpapers_next/sources/" + video_id + ".mov"
    try:
        catalog_class._validate(invalid)
        raise AssertionError("MP4 catalog record must use .mp4 extension")
    except ValueError:
        pass
    invalid = dict(record)
    invalid["size_bytes"] = catalog_class.MAX_SOURCE_BYTES + 1
    try:
        catalog_class._validate(invalid)
        raise AssertionError("oversized source must be rejected")
    except ValueError:
        pass
    assert events == []


def load_sample_size(source):
    tree = ast.parse(source)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == "compute_bitmap_sample_size"
    )
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {
        "MAX_DECODE_DIMENSION": 4096,
        "MAX_DECODED_BITMAP_BYTES": 16 * 1024 * 1024,
    }
    exec(compile(ast.fix_missing_locations(module), "<compute_bitmap_sample_size>", "exec"), namespace)
    return namespace["compute_bitmap_sample_size"]


def test_sample_size(sample_function) -> None:
    assert sample_function(1920, 1080) == 1
    sample = sample_function(12000, 8000)
    width = (12000 + sample - 1) // sample
    height = (8000 + sample - 1) // sample
    assert width <= 4096 and height <= 4096
    assert width * height * 4 <= 16 * 1024 * 1024
    try:
        sample_function(0, 100)
        raise AssertionError("invalid image bounds must be rejected")
    except ValueError:
        pass


def load_asset_cache_client(source):
    tree = ast.parse(source)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.ClassDef) and item.name == "EngineAssetCacheClient"
    )
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {}
    exec(compile(ast.fix_missing_locations(module), "<EngineAssetCacheClient>", "exec"), namespace)
    return namespace["EngineAssetCacheClient"]


def test_asset_cache_client(client_class) -> None:
    assignments, active, states, queued = {}, {}, {}, []
    generations, leases = [0], [0]
    def assign(chat_id, key):
        generations[0] += 1; assignments[chat_id] = (key, generations[0]); return generations[0]
    def remove_assignment(chat_id): assignments.pop(chat_id, None); active.pop(chat_id, None)
    def activate(chat_id, generation):
        assert type(generation) is int, "Consumer must pass Python int; Engine facade owns Java Long boxing"
        current = assignments.get(chat_id)
        if current is None or current[1] != generation: return 0
        leases[0] += 1; active[chat_id] = (generation, leases[0]); return leases[0]
    def deactivate(chat_id, generation, lease):
        assert type(generation) is int and type(lease) is int
        if active.get(chat_id) != (generation, lease): return False
        active.pop(chat_id, None); return True
    def preload(chat_id, key, generation, priority, decoder):
        assert type(generation) is int
        assert type(priority) is int, "Consumer must pass primitive Python int; Engine facade owns Java Integer boxing"
        if assignments.get(chat_id) != (key, generation): return False
        queued.append((chat_id, key, generation, priority, decoder)); states[key] = 1; return True
    class TypedApi:
        asset_assign = staticmethod(assign)
        asset_remove_assignment = staticmethod(remove_assignment)
        asset_activate = staticmethod(activate)
        asset_deactivate = staticmethod(deactivate)
        asset_preload = staticmethod(preload)
        asset_get = staticmethod(lambda key: "prepared:" + key if states.get(key) == 3 else None)
        asset_state = staticmethod(lambda key: states.get(key, 0))
        asset_failure = staticmethod(lambda key: None)
        asset_invalidate = staticmethod(lambda key: states.pop(key, None))
        asset_stats = staticmethod(lambda: "entries=0 queued=%d" % len(queued))
    api, events = TypedApi(), []
    class JavaLong:
        def __init__(self, value): self.value = int(value)
        def __int__(self): raise TypeError("boxed Java Long must not cross typed facade boundary")
        def __str__(self): return str(self.value)
    client = client_class(api, events.append, str, JavaLong)
    binding = client.activate(-100123, "asset:wallpaper")
    assert binding["chat_key"] == "chat_live_wallpapers_next:chat:-100123"
    assert binding["cache_key"] == "chat_live_wallpapers_next:asset:asset:wallpaper"
    decoder = object()
    assert client.preload(-100123, "asset:wallpaper", decoder, client_class.PRIORITY_IMMEDIATE)
    assert queued[-1][3] == client_class.PRIORITY_IMMEDIATE and queued[-1][4] is decoder
    assert client.state_name(-100123) == "queued" and client.get(-100123) is None
    generation, lease = binding["generation"], binding["lease"]
    assert client.release(-100123) and not api.asset_deactivate(binding["chat_key"], generation, lease)
    rebound = client.activate(-100123, "asset:wallpaper")
    assert rebound["generation"] == generation and rebound["lease"] != lease
    try:
        client.preload(-100123, "asset:wallpaper", decoder, 3)
        raise AssertionError("invalid priority accepted")
    except ValueError: pass
    assert client.remove(-100123)
    client.activate(789, "asset:cleanup")
    original = api.asset_deactivate
    def fail(*args): raise RuntimeError("simulated deactivate failure")
    api.asset_deactivate = fail
    try:
        client.release(789)
        raise AssertionError("deactivate failure not propagated")
    except RuntimeError: pass
    assert client._bindings[789]["lease"] is not None and client.remove(789)
    api.asset_deactivate = original
    client.activate(456, "asset:second")
    client.close()
    assert assignments == {} and active == {}
    assert any("Asset cache assignment removed" in event for event in events)
    try:
        client.chat_key(0)
        raise AssertionError("dialog_id=0 accepted")
    except ValueError: pass


def test_log_buffer(buffer_class) -> None:
    buffer = buffer_class(3)
    buffer.append("boot")
    buffer.append("chat resumed")
    buffer.append("ERROR: hook failed")
    buffer.append("chat paused")
    entries = buffer.snapshot()
    assert len(entries) == 3
    assert "boot" not in "\n".join(entries)
    assert "ERROR: hook failed" in "\n".join(entries)
    assert "chat paused" in buffer.compact(500)
    buffer.clear()
    assert buffer.snapshot() == []
    assert buffer.compact() == "Логи пока пусты."



def test_settings_action_callbacks(plugin_node) -> None:
    methods = {
        node.name: node for node in plugin_node.body
        if isinstance(node, ast.FunctionDef)
    }
    factory = methods.get("_make_source_action_handler")
    rows = methods.get("_media_settings_rows")
    settings = methods.get("create_settings")
    if factory is None or rows is None or settings is None:
        raise SystemExit("Media settings callback factory/rows are missing")
    nested = [
        node for node in ast.walk(factory)
        if isinstance(node, ast.FunctionDef) and node.name == "handle_click"
    ]
    if len(nested) != 1:
        raise SystemExit("Expected one explicit Text.on_click handler")
    args = nested[0].args
    if (len(args.args) != 1 or args.args[0].arg != "view"
            or args.vararg is not None or args.kwarg is not None
            or args.kwonlyargs):
        raise SystemExit("Text.on_click handler must accept exactly one View argument")

    actions = set()
    for node in ast.walk(rows):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.func.id != "Text":
            continue
        for keyword in node.keywords:
            if keyword.arg != "on_click":
                continue
            value = keyword.value
            if (not isinstance(value, ast.Call)
                    or not isinstance(value.func, ast.Attribute)
                    or value.func.attr != "_make_source_action_handler"
                    or not value.args
                    or not isinstance(value.args[0], ast.Constant)):
                raise SystemExit("Every interactive media row must use the explicit callback factory")
            actions.add(value.args[0].value)
    rendered = ast.unparse(rows)
    for section in ("Общие обои (для всех чатов)", "Обои отдельных чатов"):
        if section not in rendered:
            raise SystemExit("Wallpaper settings section is missing: " + section)
    if "Медиатека" in rendered or "selected_media_source_id_v1" in rendered:
        raise SystemExit("Settings must not expose a media library or a separate source selector")
    if actions != {"import_picker", "import_video_picker", "clear_global"}:
        raise SystemExit("Only direct global picker and global reset actions are allowed: " + repr(sorted(actions)))
    if rendered.count("import_picker") != 1:
        raise SystemExit("Global wallpaper selection must be a single direct picker button")
    if any(isinstance(node, (ast.For, ast.AsyncFor, ast.ListComp, ast.GeneratorExp))
           for node in ast.walk(rows)):
        raise SystemExit("Settings must not create media-library rows or selectors")

    passive_status = (
        "Состояние общих обоев",
        "Назначения отдельных чатов",
        "Состояние интеграции",
        "Последний открытый чат",
        "Активный чат:",
        "Графическое ядро ChatWallEngine",
    )
    full_settings = ast.unparse(settings)
    for token in (
        "self._settings_build_calls += 1",
        "create_settings entered",
        "self._settings_last_row_count = len(rows)",
        "self._settings_last_bubble_row_count = sum(",
        "create_settings returned:",
        "return rows",
    ):
        if token not in full_settings:
            raise SystemExit("Settings construction diagnostics are incomplete: " + token)
    if methods.get("_show_bubble_style_dialog") is not None or methods.get("_set_bubble_style") is not None:
        raise SystemExit("Selectable bubble shape presets must be removed")
    opacity_dialog = methods.get("_show_bubble_opacity_dialog")
    if opacity_dialog is None:
        raise SystemExit("Bubble opacity dialog is missing")
    opacity_source = ast.unparse(opacity_dialog)
    if "setPositiveButton" not in opacity_source or "getButton" not in opacity_source or "setOnClickListener" not in opacity_source:
        raise SystemExit("Bubble opacity dialog must attach a compatible Android View listener after show()")
    if 'setPositiveButton("Готово", callback)' in opacity_source:
        raise SystemExit("Do not pass a Python proxy to Telegram's incompatible OnButtonClickListener overload")

    for label in (
        "Прозрачность входящих: ",
        "Прозрачность исходящих: ",
        "Состояние отрисовки: ",
    ):
        if label not in full_settings:
            raise SystemExit("Message-bubble settings row is missing: " + label)
    for label in passive_status:
        if label in rendered or label in full_settings:
            raise SystemExit("Passive status-only settings entry must be removed: " + label)
    for action in ("show_logs_dialog", "copy_logs_to_clipboard",
                   "copy_compact_logs_to_clipboard", "clear_logs"):
        if action not in full_settings:
            raise SystemExit("Functional diagnostics action was removed: " + action)



def load_picker_result_deduplicator(source):
    tree = ast.parse(source)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == "is_duplicate_picker_result"
    )
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {}
    exec(compile(ast.fix_missing_locations(module), "<is_duplicate_picker_result>", "exec"), namespace)
    return namespace["is_duplicate_picker_result"]


def test_picker_result_deduplication(helper) -> None:
    signature = "19905:-1:content://media/images/42"
    assert helper(signature, 10.0, signature, 9.0) is True
    assert helper(signature, 11.01, signature, 9.0) is False
    assert helper("19905:-1:content://media/images/43", 9.5, signature, 9.0) is False
    assert helper(signature, 8.9, signature, 9.0) is False
    assert helper(signature, 10.0, None, None) is False
    # The same image remains selectable after the short duplicate-callback window.
    assert helper(signature, 20.0, signature, 9.0) is False



def load_native_presentation_client(source):
    tree = ast.parse(source)
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "EngineNativeRendererClient")
    module = ast.Module(body=[node], type_ignores=[])
    class PrimitiveArray:
        @staticmethod
        def newInstance(component, size): return [None] * size
        @staticmethod
        def setLong(array, index, value): array[index] = int(value)
        @staticmethod
        def setFloat(array, index, value): array[index] = float(value)
        @staticmethod
        def setInt(array, index, value): array[index] = int(value)
    class Box: TYPE = object()
    def fake_jclass(name):
        if name == "java.lang.reflect.Array": return PrimitiveArray
        if name in ("java.lang.Long", "java.lang.Float", "java.lang.Integer"): return Box
        raise AssertionError("Unexpected Java class: " + name)
    namespace = {"threading": __import__("threading"), "RuntimeContractError": RuntimeError, "jclass": fake_jclass}
    exec(compile(ast.fix_missing_locations(module), "<EngineNativeRendererClient>", "exec"), namespace)
    return namespace["EngineNativeRendererClient"]


def test_native_presentation_client(client_class) -> None:
    calls = []
    class Future:
        def __init__(self, value): self.value = value
        def get(self): return self.value
    class TypedApi:
        def create_renderer(self): calls.append(("create_renderer", ())); return 17
        def attach_surface(self, *args): calls.append(("attach_surface", args)); return Future(501)
        def create_texture(self, *args): calls.append(("create_texture", args)); return Future(29)
        def upload_bitmap(self, *args): calls.append(("upload_bitmap", args)); return Future(True)
        def render_scene(self, *args): calls.append(("render_scene", args)); return Future(True)
        def delete_texture(self, *args): calls.append(("delete_texture", args)); return Future(True)
        def detach_surface(self, *args): calls.append(("detach_surface", args)); return Future(True)
        def destroy_renderer(self, *args): calls.append(("destroy_renderer", args)); return True
    events, api = [], TypedApi()
    client = client_class(api, events.append)
    surface, bitmap = object(), object()
    assert client.attach_surface(surface) == 29 and client.present_bitmap(bitmap) is True
    assert client.present_texture(44) is True
    assert client.detach_surface() is True
    client.close()
    names = [name for name, _ in calls]
    assert names == ["create_renderer", "attach_surface", "create_texture", "upload_bitmap",
                     "render_scene", "render_scene", "delete_texture", "detach_surface", "destroy_renderer"]
    scenes = [args for name, args in calls if name == "render_scene"]
    scene, video_scene = scenes
    assert scene[0] == 17 and list(scene[2]) == [29]
    assert video_scene[0] == 17 and list(video_scene[2]) == [44]
    assert list(scene[3]) == [0.0, 0.0, 1.0, 1.0, 0.0, 1.0] and list(scene[4]) == [2]
    assert next(args for name, args in calls if name == "upload_bitmap")[-1] is bitmap
    assert any("atomic scene submitted" in event for event in events)
    failed_calls = []
    class BrokenApi(TypedApi):
        def upload_bitmap(self, *args): failed_calls.append("upload_bitmap"); return Future(False)
        def render_scene(self, *args): failed_calls.append("render_scene"); return Future(True)
    failed = client_class(BrokenApi(), lambda message: None)
    failed.attach_surface(surface)
    try:
        failed.present_bitmap(bitmap)
        raise AssertionError("failed upload must not submit scene")
    except RuntimeError as error:
        assert "upload failed" in str(error)
    assert "render_scene" not in failed_calls
    failed.close()








def load_engine_runtime(source):
    tree = ast.parse(source)
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "EngineRuntime")
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {"RuntimeContractError": RuntimeError}
    exec(compile(ast.fix_missing_locations(module), "<EngineRuntime>", "exec"), namespace)
    return namespace["EngineRuntime"]


def test_engine_video_capability(runtime_class):
    class Api:
        def create_video_engine(self): pass
        def create_video_source(self): pass
        def create_video_session_from_source(self): pass
        def video_on_prepared(self): pass
        def video_mark_error(self): pass
        def video_control(self): pass
        def delete_video_source(self): pass
        def video_source_stats(self): pass
        def video_frame_listener_stats(self): pass
        def create_media_codec_video_engine(self): pass
        def create_media_codec_video_session_from_source(self): pass
        def video_media_codec_control(self): pass
        def video_media_codec_info(self): pass
        def video_media_codec_stats(self): pass
        def video_media_codec_error(self): pass
    runtime = runtime_class.__new__(runtime_class)
    runtime.capabilities = {
        "video.texture_bridge": True,
        "video.texture_bridge.diagnostics": True,
        "video.texture_bridge.playback_position_diagnostics": True,
    }
    runtime.api = Api()
    assert runtime.require_video_bridge() is True
    assert runtime.video_diagnostics_available is True
    runtime.capabilities["video.mediacodec_loop_backend"] = True
    assert runtime.media_codec_video_available is True
    assert runtime.media_codec_video_diagnostics_available is True
    runtime.capabilities = {"video.texture_bridge": True, "video.texture_bridge.diagnostics": True}
    assert runtime.media_codec_video_available is False
    assert runtime.video_diagnostics_available is False
    runtime.capabilities = {"video.texture_bridge": True}
    assert runtime.video_diagnostics_available is False
    runtime.capabilities = {"video.texture_bridge": False}
    try:
        runtime.require_video_bridge()
        raise AssertionError("missing Engine video capability must be rejected")
    except RuntimeError as error:
        assert "video.texture_bridge" in str(error)
    runtime.capabilities = {"video.texture_bridge": True}
    runtime.api = object()
    try:
        runtime.require_video_bridge()
        raise AssertionError("incomplete typed video facade must be rejected")
    except RuntimeError as error:
        assert "Typed Engine Video Texture Bridge is incomplete" in str(error)


def load_video_session_client(source):
    tree = ast.parse(source)
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "EngineVideoSessionClient")
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {"MAX_VIDEO_OUTPUT_DIMENSION": 2048, "RuntimeContractError": RuntimeError}
    exec(compile(ast.fix_missing_locations(module), "<EngineVideoSessionClient>", "exec"), namespace)
    return namespace["EngineVideoSessionClient"]


def test_video_session_client(client_class):
    calls = []
    class Future:
        def __init__(self, value): self.value = value
        def get(self): calls.append(("future_get", ())); return self.value
    class Api:
        def create_video_engine(self, renderer): calls.append(("create_video_engine", (renderer,))); return 7
        def create_video_source(self, renderer, width, height):
            calls.append(("create_video_source", (renderer, width, height)))
            return Future([71, 81])
        def create_video_session_from_source(self, *args):
            calls.append(("create_video_session_from_source", args)); return True
        def video_control(self, action, video_id):
            calls.append(("video_control", (action, video_id))); return True
        def video_on_prepared(self, video_id, width, height):
            calls.append(("video_on_prepared", (video_id, width, height))); return True
        def video_mark_error(self, video_id):
            calls.append(("video_mark_error", (video_id,))); return True
        def delete_video_source(self, renderer, source_id):
            calls.append(("delete_video_source", (renderer, source_id))); return Future(True)
    api, events = Api(), []
    callbacks = (object(), object(), object(), object())
    client = client_class(api, 17, "/private/clip.mp4", 2048, 1152, *callbacks, logger=events.append)
    assert client.source_id == 71 and client.texture_id == 81
    session_args = next(args for name, args in calls if name == "create_video_session_from_source")
    assert session_args[:3] == (7, "/private/clip.mp4", 71)
    assert session_args[3:7] == callbacks and session_args[7] == 0.0
    assert client.on_prepared(1920, 1080) and client.mark_error()
    assert client.pause() and client.resume()
    client.close()
    assert client.texture_id == 0 and client.source_id == 0
    assert [args[0] for name, args in calls if name == "video_control"] == ["pause", "resume", "destroy"]
    assert ("delete_video_source", (17, 71)) in calls
    assert ("video_on_prepared", (7, 1920, 1080)) in calls
    assert ("video_mark_error", (7,)) in calls
    assert any("backend=mediaplayer" in event for event in events)

    class FailedApi(Api):
        def create_video_session_from_source(self, *args):
            calls.append(("create_video_session_from_source", args)); return False
    try:
        client_class(FailedApi(), 17, "/private/bad.mp4", 1280, 720, *callbacks)
        raise AssertionError("Engine refusal must fail VideoSession construction")
    except RuntimeError as error:
        assert "could not prepare" in str(error)


def test_media_codec_video_session_client(client_class):
    calls = []
    class Future:
        def __init__(self, value): self.value = value
        def get(self): calls.append(("future_get", ())); return self.value
    class Api:
        def create_media_codec_video_engine(self, renderer):
            calls.append(("create_media_codec_video_engine", (renderer,))); return 9
        def create_video_source(self, renderer, width, height):
            calls.append(("create_video_source", (renderer, width, height)))
            return Future([91, 101])
        def create_media_codec_video_session_from_source(self, *args):
            calls.append(("create_media_codec_video_session_from_source", args)); return True
        def video_media_codec_control(self, action, video_id):
            calls.append(("video_media_codec_control", (action, video_id))); return True
        def video_media_codec_info(self, video_id):
            calls.append(("video_media_codec_info", (video_id,))); return [640, 360]
        def video_media_codec_stats(self, video_id):
            calls.append(("video_media_codec_stats", (video_id,))); return list(range(16))
        def video_media_codec_error(self, video_id):
            calls.append(("video_media_codec_error", (video_id,))); return "decoder failure"
        def video_source_stats(self, video_id):
            calls.append(("video_source_stats", (video_id,))); return Future(list(range(18)))
        def delete_video_source(self, renderer, source_id):
            calls.append(("delete_video_source", (renderer, source_id))); return Future(True)
    api, events = Api(), []
    prepared, error, frame = object(), object(), object()
    client = client_class(
        api, 17, "/private/loop.mp4", 1280, 720,
        prepared, None, error, frame, logger=events.append,
        diagnostics_enabled=True, backend="mediacodec",
    )
    assert client.backend == "mediacodec"
    assert client.source_id == 91 and client.texture_id == 101
    args = next(args for name, args in calls if name == "create_media_codec_video_session_from_source")
    assert args == (9, "/private/loop.mp4", 91, prepared, error, frame)
    assert client.video_info() == [640, 360]
    assert client.video_error() == "decoder failure"
    assert client.diagnostic_snapshot() == (list(range(18)), list(range(16)))
    assert client.on_prepared(640, 360) and client.mark_error()
    assert client.pause() and client.resume()
    client.close()
    assert [args[0] for name, args in calls if name == "video_media_codec_control"] == [
        "pause", "resume", "destroy"
    ]
    assert ("delete_video_source", (17, 91)) in calls
    assert any("backend=mediacodec" in event for event in events)

def load_media_video_helpers(source):
    tree = ast.parse(source)
    names = {"is_mp4_container_header", "compute_video_output_size"}
    nodes = [item for item in tree.body if isinstance(item, ast.FunctionDef) and item.name in names]
    if {node.name for node in nodes} != names:
        raise AssertionError("MP4 validation/size helpers are incomplete")
    module = ast.Module(body=nodes, type_ignores=[])
    namespace = {"MAX_VIDEO_OUTPUT_DIMENSION": 2048}
    exec(compile(ast.fix_missing_locations(module), "<media-video-helpers>", "exec"), namespace)
    return namespace["is_mp4_container_header"], namespace["compute_video_output_size"]


def test_media_video_helpers(is_mp4_header, output_size):
    header = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2mp41"
    assert is_mp4_header(header)
    assert is_mp4_header(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00")
    assert not is_mp4_header(b"\x00\x00\x00\x18moovisom")
    assert not is_mp4_header(b"short")
    assert output_size(3840, 2160, 0) == (2048, 1152)
    assert output_size(3840, 2160, 90) == (1152, 2048)
    assert output_size(1280, 720, 0) == (1280, 720)
    for args in ((0, 720, 0), (1920, 1080, 45), (1920, 1080, 0, 0)):
        try:
            output_size(*args)
            raise AssertionError("invalid MP4 output geometry must be rejected")
        except ValueError:
            pass


def load_media_mime_helpers(source):
    tree = ast.parse(source)
    names = {"normalize_media_mime", "media_extension_for_detected_mime"}
    nodes = [item for item in tree.body if isinstance(item, ast.FunctionDef) and item.name in names]
    if {node.name for node in nodes} != names:
        raise AssertionError("media MIME helpers are incomplete")
    module = ast.Module(body=nodes, type_ignores=[])
    namespace = {}
    exec(compile(ast.fix_missing_locations(module), "<media-mime-helpers>", "exec"), namespace)
    return namespace["normalize_media_mime"], namespace["media_extension_for_detected_mime"]


def test_media_mime_helpers(normalize, extension_for):
    assert normalize("IMAGE/JPG; charset=binary") == "image/jpeg"
    assert normalize(" image/png ") == "image/png"
    assert normalize(None) == ""
    # Provider MIME is diagnostic metadata only; unsupported declarations do not
    # select the extension or reject a file whose decoded content is PNG/JPEG.
    assert normalize("image/heic") == "image/heic"
    assert extension_for("image/png") == ".png"
    assert extension_for("image/jpeg") == ".jpg"
    assert extension_for("IMAGE/JPG") == ".jpg"
    for unsupported in ("image/heic", "image/gif", ""):
        try:
            extension_for(unsupported)
            raise AssertionError("unsupported decoded image content must be rejected")
        except ValueError:
            pass





def test_video_surface_host_contract(source):
    tree = ast.parse(source)
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    host = classes.get("ChatWallpaperSurfaceHost")
    plugin = classes.get("ChatLiveWallpapersNextPlugin")
    if host is None or plugin is None:
        raise AssertionError("Video wallpaper host/plugin is missing")
    methods = {node.name: node for node in host.body if isinstance(node, ast.FunctionDef)}
    required = {
        "_present_video_locked", "_close_video_session_locked", "_on_video_prepared",
        "_on_video_error", "_on_video_frame", "_present_video_frame_worker",
        "_cleanup_worker", "_video_callback_is_current",
    }
    if not required.issubset(methods):
        raise AssertionError("Video host lifecycle methods are incomplete: " + repr(sorted(required - set(methods))))
    present = ast.get_source_segment(source, methods["_present_video_locked"]) or ""
    frame = ast.get_source_segment(source, methods["_present_video_frame_worker"]) or ""
    cleanup = ast.get_source_segment(source, methods["_cleanup_worker"]) or ""
    dispatch = ast.get_source_segment(source, methods["_present_locked"]) or ""
    for token in ("runtime.require_video_bridge()", "EngineVideoSessionClient", "output_width", "output_height", "_is_current"):
        if token not in present:
            raise AssertionError("MP4 session creation is missing: " + token)
    for token in ("renderer.present_texture(session.texture_id)", "_video_callback_is_current", "run_on_ui_thread"):
        if token not in frame:
            raise AssertionError("Video output texture must be atomically presented and UI reveal posted: " + token)
    if 'source.get("kind") == "video"' not in dispatch or "_present_video_locked" not in dispatch:
        raise AssertionError("Video assignments must route to the Engine Video Texture Bridge")
    if cleanup.find("_close_video_session_locked()") < 0 or cleanup.find("renderer.close()") < 0:
        raise AssertionError("VideoEngine session must be released before its renderer")
    if cleanup.find("_close_video_session_locked()") > cleanup.find("renderer.close()"):
        raise AssertionError("VideoEngine session cleanup must precede renderer teardown")
    plugin_methods = {node.name: node for node in plugin.body if isinstance(node, ast.FunctionDef)}
    activate = ast.get_source_segment(source, plugin_methods["_activate_chat_asset"]) or ""
    if 'source.get("kind") == "video"' not in activate or "_ensure_chat_surface" not in activate:
        raise AssertionError("Per-chat/global MP4 assignments must reach the chat Surface host")
    print("PASS: MP4 assignments use Engine-owned VideoEngine output textures and generation-safe host teardown.")


def test_surface_host_contract(source):
    tree = ast.parse(source)
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    host = classes.get("ChatWallpaperSurfaceHost")
    if host is None:
        raise AssertionError("TextureView host is missing")
    methods = {node.name for node in host.body if isinstance(node, ast.FunctionDef)}
    required = {
        "attach", "fit", "set_visible", "on_surface_available", "on_surface_size_changed",
        "on_surface_destroyed", "set_asset", "_attach_worker",
        "_refresh_worker", "_cleanup_worker", "close",
    }
    if not required.issubset(methods):
        raise AssertionError("TextureView host lifecycle is incomplete: " + repr(sorted(required - methods)))
    if "EngineNativeRendererClient" not in source or "runtime.api" not in source:
        raise AssertionError("typed Renderer facade is not connected")
    if "_native_types" in source:
        raise AssertionError("obsolete raw Reflection renderer type helper remains")
    if "self._native_types()" in source:
        raise AssertionError("Surface attach worker still depends on removed Reflection types")
    if "onSurfaceTextureDestroyed" not in source or "return True" not in source:
        raise AssertionError("TextureView destruction callback must explicitly release TextureView ownership")
    visibility_method = next(
        node for node in host.body
        if isinstance(node, ast.FunctionDef) and node.name == "set_visible"
    )
    visibility_source = ast.get_source_segment(source, visibility_method) or ""
    if ("run_on_ui_thread(apply_visibility)" not in visibility_source
            or "box.setAlpha" not in visibility_source
            or "_visible" not in visibility_source):
        raise AssertionError("Wallpaper visibility must be changed on UI thread using alpha")
    if any(token in visibility_source for token in ("detach_surface", "_cleanup_worker", "on_surface_destroyed")):
        raise AssertionError("Fullscreen visibility must not detach or destroy the GPU Surface")
    present_method = next(
        node for node in host.body
        if isinstance(node, ast.FunctionDef) and node.name == "_present_locked"
    )
    if "_visible" not in (ast.get_source_segment(source, present_method) or ""):
        raise AssertionError("Asynchronous frame presentation must preserve fullscreen visibility state")
    worker = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "ChatLiveWallpapersNextPlugin"
    )
    worker_method = next(
        node for node in worker.body
        if isinstance(node, ast.FunctionDef) and node.name == "_import_source_worker"
    )
    worker_source = ast.get_source_segment(source, worker_method) or ""
    if '"mime_type": actual_mime' not in worker_source:
        raise AssertionError("Media catalog must persist decoder-confirmed MIME")
    picker_method = next(
        node for node in worker.body
        if isinstance(node, ast.FunctionDef) and node.name == "_on_media_picker_result"
    )
    picker_source = ast.get_source_segment(source, picker_method) or ""
    if "MediaSourceCatalog.ALLOWED_MIME" in picker_source:
        raise AssertionError("Provider-declared MIME must not reject a valid PNG/JPEG file")

    notifier = next(
        node for node in worker.body
        if isinstance(node, ast.FunctionDef) and node.name == "_notify_unsupported_media_format"
    )
    notifier_source = ast.get_source_segment(source, notifier) or ""
    if ("run_on_ui_thread(show)" not in notifier_source
            or "android.widget.Toast" not in notifier_source
            or "MP4 видео" not in notifier_source):
        raise AssertionError("Unsupported media format must show a user-facing Toast on the UI thread")
    if "_notify_unsupported_media_format()" not in worker_source:
        raise AssertionError("Unsupported decoded media format must trigger the user notification")
    if "Поддерживаются только PNG/JPEG и MP4;" not in worker_source:
        raise AssertionError("Unsupported decoded media formats must be classified before notification")
    if any(token in source for token in ("android.opengl", "EGL14", "GLES20", "nativeGraphicsLoadFromPath")):
        raise AssertionError("Consumer must not own EGL/GLES or load native Engine libraries")


def test_photo_viewer_fullscreen_contract(source):
    tree = ast.parse(source)
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    hook = classes.get("_PhotoViewerFullscreenHook")
    plugin = classes.get("ChatLiveWallpapersNextPlugin")
    if hook is None or plugin is None:
        raise AssertionError("PhotoViewer fullscreen hook integration is missing")
    hook_methods = {node.name for node in hook.body if isinstance(node, ast.FunctionDef)}
    if not {"before_hooked_method", "after_hooked_method"}.issubset(hook_methods):
        raise AssertionError("PhotoViewer transitions must be logged before and after the Java method")
    plugin_methods = {node.name: node for node in plugin.body if isinstance(node, ast.FunctionDef)}
    required = {"_install_photo_viewer_hooks", "_log_photo_viewer_hook",
                "_on_photo_viewer_fullscreen_state", "_set_fullscreen_video_active",
                "_photo_viewer_method_label", "_photo_viewer_args_label"}
    if not required.issubset(plugin_methods):
        raise AssertionError("PhotoViewer diagnostic observer methods are incomplete")
    install_source = ast.get_source_segment(source, plugin_methods["_install_photo_viewer_hooks"]) or ""
    before_source = ast.get_source_segment(source, plugin_methods["_log_photo_viewer_hook"]) or ""
    state_source = ast.get_source_segment(source, plugin_methods["_on_photo_viewer_fullscreen_state"]) or ""
    active_source = ast.get_source_segment(source, plugin_methods["_set_fullscreen_video_active"]) or ""
    for token in ("org.telegram.ui.PhotoViewer", "openPhoto", "closePhoto", "switchToPip",
                  "PhotoViewerProvider", "self.hook_method(method, callback)",
                  "method.toGenericString()"):
        if token not in install_source:
            raise AssertionError("PhotoViewer lifecycle hook contract is missing: " + token)
    if "isOpenedFullScreenVideo()" not in before_source or "PhotoViewer hook observed:" not in before_source:
        raise AssertionError("Every PhotoViewer hook invocation must log the pre-transition fullscreen state")
    if "isOpenedFullScreenVideo()" not in state_source or '"after"' not in state_source:
        raise AssertionError("PhotoViewer fullscreen state must be logged after the transition")
    if '_log_photo_viewer_hook(param, event, "after")' not in state_source:
        raise AssertionError("Post-transition hook invocation diagnostics are missing")
    if "host.set_visible(not active)" not in active_source:
        raise AssertionError("Fullscreen state must hide and restore wallpaper hosts")
    if "_fullscreen_video_active" not in active_source or "changed=%s" not in active_source:
        raise AssertionError("Unchanged fullscreen states must still be logged for diagnosis")


def test_round_video_hierarchy_diagnostics_contract(source):
    tree = ast.parse(source)
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    runnable = classes.get("_RoundVideoDiagnosticRunnable")
    plugin = classes.get("ChatLiveWallpapersNextPlugin")
    if runnable is None or plugin is None:
        raise AssertionError("Round-video diagnostic callback or plugin is missing")
    methods = {node.name: node for node in plugin.body if isinstance(node, ast.FunctionDef)}
    required = {
        "_start_round_video_diagnostics", "_stop_round_video_diagnostics",
        "_round_diag_class_name", "_round_diag_field", "_round_diag_media_state",
        "_round_diag_hierarchy", "_poll_round_video_diagnostics",
    }
    if not required.issubset(methods):
        raise AssertionError("Round-video diagnostic methods are incomplete: " + repr(sorted(required - set(methods))))
    start = ast.get_source_segment(source, methods["_start_round_video_diagnostics"]) or ""
    stop = ast.get_source_segment(source, methods["_stop_round_video_diagnostics"]) or ""
    media = ast.get_source_segment(source, methods["_round_diag_media_state"]) or ""
    hierarchy = ast.get_source_segment(source, methods["_round_diag_hierarchy"]) or ""
    poll = ast.get_source_segment(source, methods["_poll_round_video_diagnostics"]) or ""
    for token in ("android.os.Handler", "android.os.Looper", "postDelayed", "250"):
        if token not in start:
            raise AssertionError("Main-thread round-video poll scheduling is missing: " + token)
    if "removeCallbacks" not in stop:
        raise AssertionError("Round-video diagnostic callback must be cancelled on unload")
    for token in ("org.telegram.messenger.MediaController", "getPlayingMessageObject", "isRoundVideo", "getDialogId"):
        if token not in media:
            raise AssertionError("MediaController diagnostic is missing: " + token)
    for token in ("roundVideoContainer", "getChildCount", "indexOfChild", "getWidth", "getHeight", "BackgroundView"):
        if token not in hierarchy:
            raise AssertionError("View hierarchy diagnostic is missing: " + token)
    for forbidden in ("addView(", "removeView(", "detachViewFromParent", "attachViewToParent", "setAlpha(", "setVisibility("):
        if forbidden in hierarchy or forbidden in poll:
            raise AssertionError("Diagnostic-only observer must not mutate view hierarchy/visibility: " + forbidden)
    if ("Round-video diagnostic state changed:" not in poll
            or "postDelayed(callback, 100 if active else 250)" not in poll):
        raise AssertionError("Round-video diagnostic must log transitions and sample faster during playback")
    print("PASS: read-only MediaController and roundVideoContainer/ViewGroup diagnostics are lifecycle-bound.")


def test_round_video_layer_order_contract(source):
    tree = ast.parse(source)
    plugin = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "ChatLiveWallpapersNextPlugin"
    )
    methods = {node.name: node for node in plugin.body if isinstance(node, ast.FunctionDef)}
    required = {
        "_round_diag_is_round_video_for_chat", "_round_diag_find_round_container",
        "_round_layer_move_host", "_ensure_round_video_layer_order",
        "_poll_round_video_diagnostics", "_stop_round_video_diagnostics",
    }
    if not required.issubset(methods):
        raise AssertionError("Round-video layer ordering methods missing: " + repr(sorted(required - set(methods))))
    active = ast.get_source_segment(source, methods["_round_diag_is_round_video_for_chat"]) or ""
    finder = ast.get_source_segment(source, methods["_round_diag_find_round_container"]) or ""
    mover = ast.get_source_segment(source, methods["_round_layer_move_host"]) or ""
    ensure = ast.get_source_segment(source, methods["_ensure_round_video_layer_order"]) or ""
    poll = ast.get_source_segment(source, methods["_poll_round_video_diagnostics"]) or ""
    for token in ("MediaController", "getPlayingMessageObject", "isRoundVideo", "getDialogId"):
        if token not in active:
            raise AssertionError("Layer fix must be gated by matching active round video: " + token)
    for token in ("roundVideoContainer", "ChatActivity$", "getWidth", "getHeight", "getVisibility"):
        if token not in finder:
            raise AssertionError("Round-video container identification is incomplete: " + token)
    for token in ("self.ctx.getClassLoader()", "loader.loadClass", "detachViewFromParent", "attachViewToParent", "getLayoutParams", "requestLayout", "invalidate", "jint(target_index)"):
        if token not in mover:
            raise AssertionError("Surface-preserving ViewGroup reorder/reflection lookup is incomplete: " + token)
    for forbidden in ("removeView(", "addView(", "setAlpha(", "setVisibility(", "detach_surface", "on_surface_destroyed"):
        if forbidden in mover:
            raise AssertionError("Layer reorder must not detach Surface or use remove/add fallback: " + forbidden)
    if "wallpaper_index > round_index" not in ensure or "_round_layer_move_host" not in ensure:
        raise AssertionError("Wallpaper must move only when it is above the active round-video container")
    if "self._ensure_round_video_layer_order(fragment)" not in poll:
        raise AssertionError("Round-video layer ordering is not integrated into the main-thread sampler")
    if "removeCallbacks" not in (ast.get_source_segment(source, methods["_stop_round_video_diagnostics"]) or ""):
        raise AssertionError("Round-video polling must be cancelled on unload")
    print("PASS: round-video layer ordering is gated, bounded, and preserves the existing TextureView Surface.")


def test_bubble_native_geometry_contract(source):
    tree = ast.parse(source)
    plugin = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "ChatLiveWallpapersNextPlugin"
    )
    methods = {node.name: node for node in plugin.body if isinstance(node, ast.FunctionDef)}
    required = {"_bubble_reflection_fields_for", "_begin_message_bubble_draw",
                "_end_message_bubble_draw", "create_settings"}
    if not required.issubset(methods):
        raise AssertionError("Native-geometry bubble methods are missing")
    reflection = ast.get_source_segment(source, methods["_bubble_reflection_fields_for"]) or ""
    begin = ast.get_source_segment(source, methods["_begin_message_bubble_draw"]) or ""
    end = ast.get_source_segment(source, methods["_end_message_bubble_draw"]) or ""
    factory = ast.get_source_segment(source, methods["_factory_message_bubble_drawable"]) or ""
    install_factory = ast.get_source_segment(source, methods["_install_message_bubble_factory_hook"]) or ""
    settings = ast.get_source_segment(source, methods["create_settings"]) or ""
    if any(token in reflection for token in ("overrideRoundRadius", "overrideRounding")):
        raise AssertionError("Consumer must not reflect or mutate native bubble geometry")
    if any(token in begin + end for token in ("setRoundRadius", "setRoundingRadius",
                                                "overrideRoundRadius", "overrideRounding")):
        raise AssertionError("Bubble draw hook must preserve ExteraGram's native shape")
    if "drawable.setRoundingRadius(float(MESSAGE_BUBBLE_FACTORY_ROUNDING))" not in factory:
        raise AssertionError("Native rounding must be applied only when the factory creates a cell-owned drawable")
    if "setRoundingRadius" not in install_factory or '"float"' not in install_factory:
        raise AssertionError("Factory must verify the exact native rounding setter signature before hooking")
    if "_show_bubble_style_dialog" in source or "_set_bubble_style" in source:
        raise AssertionError("Selectable bubble shape presets must not remain")
    if "message_bubble_style_v1" in source:
        raise AssertionError("Obsolete bubble style setting must not be read or written")
    if "expected_bubble_rows=3" not in settings or "Форма:" in settings:
        raise AssertionError("Settings must expose opacity controls and hook status only")
    if "message_bubble_in_opacity_v1" not in source or "message_bubble_out_opacity_v1" not in source:
        raise AssertionError("Independent incoming/outgoing opacity settings must remain")
    stats = ast.get_source_segment(source, methods.get("_log_bubble_hook_stats_if_needed")) or ""
    if "_bubble_style" in stats or "style=%s" in stats:
        raise AssertionError("Bubble diagnostics must not reference the removed style preference")
    if "incoming=%d%% outgoing=%d%%" not in stats:
        raise AssertionError("Bubble diagnostics must retain both opacity values")
    print("PASS: native bubble Path remains host-rendered; rounding is applied only to factory-created drawables; opacity draw hook remains isolated.")


def test_bubble_drawable_factory_contract(source):
    tree = ast.parse(source)
    specs_node = next(
        node for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "MESSAGE_BUBBLE_FACTORY_SPECS"
                for target in node.targets)
    )
    specs = ast.literal_eval(specs_node.value)
    expected = {
        "drawableMsgIn": (0, False, False),
        "drawableMsgInSelected": (0, False, True),
        "drawableMsgInMedia": (1, False, False),
        "drawableMsgInMediaSelected": (1, False, True),
        "drawableMsgOut": (0, True, False),
        "drawableMsgOutSelected": (0, True, True),
        "drawableMsgOutMedia": (1, True, False),
        "drawableMsgOutMediaSelected": (1, True, True),
    }
    if specs != expected:
        raise AssertionError("Factory must cover exactly the eight native text/media bubble variants")

    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    hook = classes.get("_MessageBubbleFactoryHook")
    if hook is None:
        raise AssertionError("Message bubble factory hook is missing")
    hook_methods = {node.name: node for node in hook.body if isinstance(node, ast.FunctionDef)}
    after = ast.get_source_segment(source, hook_methods.get("after_hooked_method")) or ""
    if "param.getResult()" not in after or "param.setResult(replacement)" not in after:
        raise AssertionError("Factory hook must replace the lookup result after the host resolves it")

    plugin = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "ChatLiveWallpapersNextPlugin"
    )
    methods = {node.name: node for node in plugin.body if isinstance(node, ast.FunctionDef)}
    install = ast.get_source_segment(source, methods.get("_install_message_bubble_factory_hook")) or ""
    factory = ast.get_source_segment(source, methods.get("_factory_message_bubble_drawable")) or ""
    init = ast.get_source_segment(source, methods.get("__init__")) or ""
    load = ast.get_source_segment(source, methods.get("on_plugin_load")) or ""
    unload = ast.get_source_segment(source, methods.get("on_plugin_unload")) or ""
    if ("org.telegram.ui.Cells.ChatMessageCell" not in install
            or "getThemedDrawable" not in install
            or "java.lang.String" not in install
            or "android.graphics.drawable.Drawable" not in install):
        raise AssertionError("Factory hook must target ChatMessageCell.getThemedDrawable(String):Drawable")
    for token in ("Theme.getThemeDrawable(key)", "original.equals(default_drawable)",
                  "java.util.HashMap", "java.util.IdentityHashMap", "MessageDrawable"):
        if token not in factory:
            raise AssertionError("Factory isolation/cache contract is missing: " + token)
    if "WeakHashMap" not in init:
        raise AssertionError("Per-cell drawable cache must use weak ChatMessageCell keys")
    if "ResourcesProvider supplied this drawable" not in factory:
        raise AssertionError("Custom ResourcesProvider drawables must remain untouched")
    if ("_install_message_bubble_factory_hook()" not in load
            or "_install_message_drawable_hooks()" not in load):
        raise AssertionError("Factory probe must coexist with the current draw-hook fallback")
    if "_bubble_drawable_cache.clear()" not in unload:
        raise AssertionError("Per-cell drawable cache must be cleared on Consumer unload")
    print("PASS: native bubble factory is isolated per ChatMessageCell; custom provider drawables remain untouched.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    source = args.source.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(args.source))
    if "sid=source_id" in source:
        raise SystemExit("Settings callbacks must not use keyword-only source-id lambda capture")

    if "hook_private(" in source:
        raise SystemExit("Consumer must use BasePlugin.hook_method, not hook_private")

    missing = [item for item in REQUIRED_SOURCE if item not in source]
    forbidden = [item for item in FORBIDDEN_SOURCE if item in source]
    if missing:
        raise SystemExit("Missing Consumer lifecycle contract: " + repr(missing))
    if forbidden:
        raise SystemExit("Consumer must not embed Engine or own EGL/GLES/Surface rendering: " + repr(forbidden))

    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    runtime = classes.get("EngineRuntime")
    if runtime is None:
        raise SystemExit("EngineRuntime is missing")
    runtime_methods = {node.name for node in runtime.body if isinstance(node, ast.FunctionDef)}
    if not {"resolve", "close"}.issubset(runtime_methods):
        raise SystemExit("Typed Runtime API discovery/lease cleanup methods are incomplete")
    runtime_source = ast.get_source_segment(source, runtime) or ""
    if ("getter(cls.CONSUMER_ID)" not in runtime_source
            or "renderer.consumer_leases" not in runtime_source
            or "renderer.atomic_scene" not in runtime_source
            or "_validate_map" in runtime_source or "native_api" in runtime_source):
        raise SystemExit("Consumer must acquire and validate the lease-scoped typed Runtime facade")

    plugin = classes.get("ChatLiveWallpapersNextPlugin")
    if plugin is None:
        raise SystemExit("ChatLiveWallpapersNextPlugin is missing")
    plugin_methods = {node.name for node in plugin.body if isinstance(node, ast.FunctionDef)}
    test_settings_action_callbacks(plugin)
    test_bubble_native_geometry_contract(source)
    test_bubble_drawable_factory_contract(source)
    if not {
        "on_plugin_load", "_install_chat_hooks", "_on_chat_lifecycle",
        "_seed_current_chat", "_register_chat_menu_item", "open_chat_menu",
        "_show_action_menu", "create_settings", "on_plugin_unload",
        "_load_bubble_preferences", "_install_message_drawable_hooks",
        "_install_message_bubble_factory_hook", "_factory_message_bubble_drawable",
        "_begin_message_bubble_draw", "_end_message_bubble_draw",
    }.issubset(plugin_methods):
        raise SystemExit("Plugin lifecycle integration is incomplete")

    if "render_scene" not in source or "asset_preload" not in source:
        raise SystemExit("Typed Runtime scene and Asset Cache methods are missing")
    if any(token in source for token in ("runtime.native_api", "runtime.asset_api", ".invoke(None")):
        raise SystemExit("Consumer still contains deprecated raw Reflection Runtime calls")

    normalize_mime, extension_for_mime = load_media_mime_helpers(source)
    test_media_mime_helpers(normalize_mime, extension_for_mime)
    is_mp4_header, output_size = load_media_video_helpers(source)
    test_media_video_helpers(is_mp4_header, output_size)
    print("PASS: MP4 ISO-BMFF header validation and rotation-aware 2048px output sizing.")
    print("PASS: SAF provider MIME is advisory; detected media content controls validation and extension.")
    test_surface_host_contract(source)
    test_video_transition_probe(*load_video_probe_helpers(source))
    print("PASS: high-frequency diagnostic windows bracket both source-internal transitions and the MediaPlayer loop edge.")
    test_video_position_observation(load_video_position_observation(source))
    test_video_engine_regression_observation(
        load_video_engine_regression_observation(source)
    )
    print("PASS: MediaPlayer duration/position telemetry detects loop-boundary candidates without changing playback.")
    print("PASS: Engine PTS regression snapshots are logged once even when first observed in the initial sample.")
    test_video_surface_host_contract(source)
    print("PASS: TextureView host delegates GPU work to Engine Runtime API and covers Surface lifecycle.")
    test_photo_viewer_fullscreen_contract(source)
    print("PASS: Telegram PhotoViewer fullscreen-video visibility is observed without Surface teardown.")
    test_round_video_hierarchy_diagnostics_contract(source)
    test_round_video_layer_order_contract(source)
    test_native_presentation_client(load_native_presentation_client(source))
    client_class = load_video_session_client(source)
    test_video_session_client(client_class)
    test_media_codec_video_session_client(client_class)
    test_engine_video_capability(load_engine_runtime(source))
    print("PASS: typed Engine Runtime attach/upload/atomic COVER scene/detach lifecycle.")
    print("PASS: Engine VideoEngine lease ownership, async source creation, muted session setup and cleanup adapter.")
    print("PASS: MP4 playback is gated by the typed Runtime video.texture_bridge capability.")
    test_java_int_coercer(load_java_int_coercer(source))
    print("PASS: Java boxed Long values normalize safely at the Consumer import/assignment boundary.")
    test_registry(load_registry(source))
    test_picker_result_deduplication(load_picker_result_deduplicator(source))
    print("PASS: duplicate SAF callbacks are ignored; same URI can be imported again after the dedupe window.")
    test_assignment_store(load_assignment_store(source))
    test_media_source_catalog(load_media_source_catalog(source))
    test_sample_size(load_sample_size(source))
    if ("open_media_picker(\"global\", \"video\")" not in source
            or 'open_media_picker(d, "video")' not in source
            or "intent.setType(\"image/*\" if media_kind == \"image\" else \"video/mp4\")" not in source):
        raise SystemExit("MP4 import must support explicit global/per-chat SAF assignment without changing image picker behavior")
    if ("Imported MP4 assigned globally" not in source
            or "Imported MP4 assigned to chat" not in source
            or "runtime.require_video_bridge()" not in source):
        raise SystemExit("MP4 assignment and Engine Video Texture Bridge activation must be connected")
    if 'source_id == selected_id and source.get("kind") == "video"' not in source:
        raise SystemExit("Selected MP4 catalog entry must survive stale unreferenced-source cleanup")
    print("PASS: persistent private image/MP4 source catalog; legacy schema-1 image records remain compatible.")
    print("PASS: bounded Bitmap sample sizing respects 4096px and 16 MiB decode limits.")
    asset_client_source = source[source.index("class EngineAssetCacheClient(object):"):source.index("class EngineNativeRendererClient(object):")]
    if "_Integer" in asset_client_source or "integer_type" in asset_client_source:
        raise SystemExit("Consumer must not box Java Integer before calling the typed Engine facade")
    test_asset_cache_client(load_asset_cache_client(source))
    print("PASS: namespaced Engine Asset Cache assignments, generation tokens, priorities and exact lease cleanup.")
    print("PASS: versioned global/per-chat assignments, explicit OFF, fallback and persistence round-trip.")
    log_node = next(
        item for item in tree.body
        if isinstance(item, ast.ClassDef) and item.name == "DiagnosticLogBuffer"
    )
    log_module = ast.Module(body=[log_node], type_ignores=[])
    log_namespace = {"datetime": __import__("datetime"), "threading": __import__("threading")}
    exec(compile(ast.fix_missing_locations(log_module), "<DiagnosticLogBuffer>", "exec"), log_namespace)
    test_log_buffer(log_namespace["DiagnosticLogBuffer"])
    print("PASS: bounded, thread-safe log buffer, compact export and clear are checked.")
    print("PASS: stable dialog_id validation and isolated BasePlugin settings namespace are present.")
    print("PASS: lease-scoped typed Runtime API v1 revision 2 and atomic render_scene contract are checked.")
    print("PASS: ChatActivity create/resume/pause/destroy hooks are present.")
    print("PASS: stale pause/destroy events cannot clear a different active chat.")
    print("PASS: unload clears Consumer state; no Engine, EGL/GLES or Surface rendering is embedded.")
    print("PASS: exact bubble Path geometry probe is bounded to eight attempts.")


if __name__ == "__main__":
    main()
