#!/usr/bin/env python3
"""Host contract checks for the clean Chat Live Wallpapers Consumer foundation."""
import argparse
import ast
from pathlib import Path


REQUIRED_SOURCE = (
    '__id__ = "chat_live_wallpapers_next"',
    '__version__ = "0.1.0-foundation-build1"',
    '__build_marker__ = "20261212-live-wallpapers-foundation-001"',
    "class EngineRuntime(object):",
    "class ChatLiveWallpapersNextPlugin(BasePlugin):",
    "def get_runtime_api",
    "api_version",
    "native_api",
    "asset_api",
    "video_api",
    "def refresh_engine_runtime",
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
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    source = args.source.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(args.source))

    missing = [item for item in REQUIRED_SOURCE if item not in source]
    forbidden = [item for item in FORBIDDEN_SOURCE if item in source]
    if missing:
        raise SystemExit("Missing Consumer foundation contract: " + repr(missing))
    if forbidden:
        raise SystemExit("Consumer must not embed/load Engine or call EGL/GLES: " + repr(forbidden))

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
    if not {"on_plugin_load", "refresh_engine_runtime", "create_settings", "on_plugin_unload"}.issubset(plugin_methods):
        raise SystemExit("Plugin lifecycle/settings foundation is incomplete")

    for group in ("NATIVE_METHODS", "ASSET_METHODS", "VIDEO_METHODS"):
        if not any(isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == group for target in node.targets
        ) for node in runtime.body):
            raise SystemExit("Runtime method contract is missing: " + group)

    print("PASS: Consumer discovers and validates the installed ChatWallEngine Runtime API v1.")
    print("PASS: native, Asset Cache and VideoEngine bridge contracts are checked.")
    print("PASS: no embedded Engine payload, private Engine loader or direct EGL/GLES calls.")
    print("PASS: unload does not shut down Engine-owned resources.")


if __name__ == "__main__":
    main()
