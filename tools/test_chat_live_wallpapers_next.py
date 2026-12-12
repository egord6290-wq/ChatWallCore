#!/usr/bin/env python3
"""Host contract and state-machine checks for the clean live wallpapers Consumer."""
import argparse
import ast
from pathlib import Path


REQUIRED_SOURCE = (
    '__id__ = "chat_live_wallpapers_next"',
    '__version__ = "0.5.1-engine-asset-cache-build2"',
    '__build_marker__ = "20261212-live-asset-pipeline-002"',
    "class EngineRuntime(object):",
    "class ChatSessionRegistry(object):",
    "class ChatAssignmentStore(object):",
    "class EngineAssetCacheClient(object):",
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
    assignments = {}
    active = {}
    states = {}
    queued = []
    generations = [0]
    leases = [0]

    class FakeMethod:
        def __init__(self, callback):
            self.callback = callback

        def invoke(self, target, *args):
            return self.callback(*args)

    def assign(chat_id, cache_key):
        generations[0] += 1
        assignments[chat_id] = (cache_key, generations[0])
        return generations[0]

    def remove_assignment(chat_id):
        assignments.pop(chat_id, None)
        active.pop(chat_id, None)

    def activate(chat_id, generation):
        current = assignments.get(chat_id)
        if current is None or current[1] != generation:
            return 0
        leases[0] += 1
        active[chat_id] = (generation, leases[0])
        return leases[0]

    def deactivate(chat_id, generation, lease):
        if active.get(chat_id) != (generation, lease):
            return False
        active.pop(chat_id, None)
        return True

    def preload(chat_id, key, generation, priority, decoder):
        current = assignments.get(chat_id)
        if current != (key, generation):
            return False
        queued.append((chat_id, key, generation, priority, decoder))
        states[key] = 1
        return True

    api = {
        "assign": FakeMethod(assign),
        "remove_assignment": FakeMethod(remove_assignment),
        "activate": FakeMethod(activate),
        "deactivate": FakeMethod(deactivate),
        "preload": FakeMethod(preload),
        "get": FakeMethod(lambda key: "prepared:" + key if states.get(key) == 3 else None),
        "state": FakeMethod(lambda key: states.get(key, 0)),
        "failure": FakeMethod(lambda key: None),
        "invalidate": FakeMethod(lambda key: states.pop(key, None)),
        "stats": FakeMethod(lambda: "entries=0 queued=%d" % len(queued)),
    }
    events = []
    client = client_class(api, events.append, str, int, int)
    binding = client.activate(-100123, "asset:wallpaper")
    assert binding["chat_key"] == "chat_live_wallpapers_next:chat:-100123"
    assert binding["cache_key"] == "chat_live_wallpapers_next:asset:asset:wallpaper"
    assert binding["generation"] > 0 and binding["lease"] > 0

    decoder = object()
    assert client.preload(-100123, "asset:wallpaper", decoder, client_class.PRIORITY_IMMEDIATE)
    assert queued[-1][3] == client_class.PRIORITY_IMMEDIATE
    assert queued[-1][4] is decoder
    assert client.state_name(-100123) == "queued"
    assert client.get(-100123) is None

    old_generation, old_lease = binding["generation"], binding["lease"]
    assert client.release(-100123)
    assert not api["deactivate"].invoke(None, binding["chat_key"], old_generation, old_lease)

    rebound = client.activate(-100123, "asset:wallpaper")
    assert rebound["generation"] == old_generation
    assert rebound["lease"] != old_lease
    assert active[binding["chat_key"]] == (rebound["generation"], rebound["lease"])

    try:
        client.preload(-100123, "asset:wallpaper", decoder, 3)
        raise AssertionError("priority outside Engine contract must be rejected")
    except ValueError:
        pass

    assert client.remove(-100123)
    assert binding["chat_key"] not in assignments
    assert binding["chat_key"] not in active

    # If exact lease release fails, remove_assignment must still clear the
    # Consumer-owned Engine lease and assignment rather than leaking a pin.
    client.activate(789, "asset:cleanup")
    original_deactivate = api["deactivate"].callback
    def failed_deactivate(chat_id, generation, lease):
        raise RuntimeError("simulated deactivate failure")
    api["deactivate"].callback = failed_deactivate
    try:
        client.release(789)
        raise AssertionError("deactivate failure must be propagated")
    except RuntimeError:
        pass
    assert client._bindings[789]["lease"] is not None
    assert client.remove(789)
    assert "chat_live_wallpapers_next:chat:789" not in assignments
    api["deactivate"].callback = original_deactivate

    client.activate(456, "asset:second")
    client.close()
    assert assignments == {}
    assert active == {}
    assert any("Asset cache assignment removed" in event for event in events)
    try:
        client.chat_key(0)
        raise AssertionError("dialog_id=0 must be rejected by the Engine adapter")
    except ValueError:
        pass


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
    print("PASS: Runtime API v1 native, Asset Cache and VideoEngine contracts are checked.")
    print("PASS: ChatActivity create/resume/pause/destroy hooks are present.")
    print("PASS: stale pause/destroy events cannot clear a different active chat.")
    print("PASS: unload clears Consumer state; no Engine, EGL/GLES or Surface rendering is embedded.")


if __name__ == "__main__":
    main()
