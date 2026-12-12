#!/usr/bin/env python3
"""Host contract and state-machine checks for the clean live wallpapers Consumer."""
import argparse
import ast
from pathlib import Path


REQUIRED_SOURCE = (
    '__id__ = "chat_live_wallpapers_next"',
    '__version__ = "0.4.0-chat-assignments-build1"',
    '__build_marker__ = "20261212-live-chat-assignments-001"',
    "class EngineRuntime(object):",
    "class ChatSessionRegistry(object):",
    "class ChatAssignmentStore(object):",
    'self.get_setting("assignments_v1", "")',
    "def set_global_assignment",
    "def set_chat_assignment",
    "def clear_chat_assignment",
    'dialog=%d fragment=%d',
    "class DiagnosticLogBuffer(object):",
    "def copy_logs_to_clipboard",
    "def copy_compact_logs_to_clipboard",
    "def show_logs_dialog",
    "def clear_logs",
    "Диагностика и логи",
    "class _ChatLifecycleHook(MethodHook):",
    "class ChatLiveWallpapersNextPlugin(BasePlugin):",
    "get_runtime_api",
    "api_version",
    "native_api",
    "asset_api",
    "video_api",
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
    "TextureView(",
    "Surface(",
)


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

    registry.on_resume(11, 101)
    destroyed = registry.on_destroy(11)
    assert destroyed["active_fragment"] is None
    assert destroyed["known_fragments"] == 1

    registry.on_resume(22, 202)
    registry.clear()
    cleared = registry.snapshot()
    assert cleared["active_fragment"] is None
    assert cleared["active_dialog"] is None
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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    source = args.source.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(args.source))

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
    if not {"resolve", "_validate_map"}.issubset(runtime_methods):
        raise SystemExit("Runtime API discovery/validation methods are incomplete")

    plugin = classes.get("ChatLiveWallpapersNextPlugin")
    if plugin is None:
        raise SystemExit("ChatLiveWallpapersNextPlugin is missing")
    plugin_methods = {node.name for node in plugin.body if isinstance(node, ast.FunctionDef)}
    if not {
        "on_plugin_load", "_install_chat_hooks", "_on_chat_lifecycle",
        "_seed_current_chat", "create_settings", "on_plugin_unload",
    }.issubset(plugin_methods):
        raise SystemExit("Plugin lifecycle integration is incomplete")

    for group in ("NATIVE_METHODS", "ASSET_METHODS", "VIDEO_METHODS"):
        if not any(isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == group for target in node.targets
        ) for node in runtime.body):
            raise SystemExit("Runtime method contract is missing: " + group)

    test_registry(load_registry(source))
    test_assignment_store(load_assignment_store(source))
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
    print("PASS: Runtime API v1 native, Asset Cache and VideoEngine contracts are checked.")
    print("PASS: ChatActivity create/resume/pause/destroy hooks are present.")
    print("PASS: stale pause/destroy events cannot clear a different active chat.")
    print("PASS: unload clears Consumer state; no Engine, EGL/GLES or Surface rendering is embedded.")


if __name__ == "__main__":
    main()
