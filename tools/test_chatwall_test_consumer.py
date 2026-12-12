#!/usr/bin/env python3
"""Host-side contract checks for the standalone ChatWall Test Consumer."""
import argparse
import ast
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    source = args.source.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(args.source))

    required = (
        '__id__ = "chatwall_test_consumer"',
        '__version__ = "0.1.0-multi-consumer-build1"',
        '__build_marker__ = "20261212-test-consumer-multisession-001"',
        "get_runtime_api",
        "create_renderer",
        "attach_surface",
        "session_state",
        "create_texture",
        "upload_bitmap",
        "draw_fit",
        "delete_texture",
        "frame_begin",
        "frame_end",
        "detach_surface",
        "destroy_renderer",
        "External consumer continuity: MANUAL",
    )
    missing = [marker for marker in required if marker not in source]
    if missing:
        raise SystemExit("Missing consumer contract markers: " + repr(missing))

    forbidden = (
        "CHATWALL DEX BEGIN", "CHATWALL NATIVE BEGIN",
        "base64.b64decode", "lzma.decompress", "DexClassLoader",
        "android.opengl", "EGL14", "GLES20", "System.load",
    )
    found = [marker for marker in forbidden if marker in source]
    if found:
        raise SystemExit("Forbidden Engine/native ownership duplication: " + repr(found))

    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    session = classes.get("ConsumerSession")
    if session is None:
        raise SystemExit("ConsumerSession class is missing")
    methods = {node.name for node in session.body if isinstance(node, ast.FunctionDef)}
    expected_methods = {
        "_invoke", "_future", "_attach_surface_worker", "_create_texture_worker",
        "_delete_texture_worker", "_render_frame", "_run_isolation_test", "_detach_surface_worker", "_shutdown_worker",
        "on_surface_destroyed", "close",
    }
    if not expected_methods.issubset(methods):
        raise SystemExit("Consumer lifecycle methods are missing: " +
                         repr(sorted(expected_methods - methods)))

    plugin = classes.get("ChatWallTestConsumerPlugin")
    if plugin is None:
        raise SystemExit("ChatWallTestConsumerPlugin class is missing")
    plugin_methods = {node.name for node in plugin.body if isinstance(node, ast.FunctionDef)}
    if not {"_runtime_api", "open_test_consumer", "on_plugin_unload"}.issubset(plugin_methods):
        raise SystemExit("Plugin connection/open/unload methods are incomplete")

    print("PASS: standalone consumer uses Runtime API v1 and owns only its renderer/session.")
    print("PASS: no embedded Engine DEX/native payload or direct EGL/GLES calls.")


if __name__ == "__main__":
    main()
