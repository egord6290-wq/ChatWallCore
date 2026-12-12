#!/usr/bin/env python3
"""Package the minimal ChatWall Test Consumer without Engine payloads."""
import argparse
import ast
from pathlib import Path


REQUIRED = (
    '__id__ = "chatwall_test_consumer"',
    '__version__ = "0.1.0-multi-consumer-build1"',
    '__build_marker__ = "20261212-test-consumer-multisession-001"',
    'get_runtime_api',
    '"api_version", 0',
    '"create_renderer"',
    '"attach_surface"',
    '"session_state"',
    '"create_texture"',
    '"upload_bitmap"',
    '"draw_fit"',
    '"delete_texture"',
    '"frame_begin"',
    '"frame_end"',
    '"detach_surface"',
    '"destroy_renderer"',
    "class ConsumerSession(object):",
    "def _create_texture_worker(self):",
    "def _delete_texture_worker(self):",
    "def _run_isolation_test(self):",
    "def _shutdown_worker(self):",
    "External consumer continuity: MANUAL",
    "CLEANUP PASS: Surface detach confirmed; destroy_renderer queued",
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
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    source = args.source.read_text(encoding="utf-8")
    missing = [token for token in REQUIRED if token not in source]
    forbidden = [token for token in FORBIDDEN if token in source]
    if missing:
        raise SystemExit("Test Consumer is missing required Runtime API/lifecycle markers: " +
                         repr(missing))
    if forbidden:
        raise SystemExit("Test Consumer must not embed Engine/native payload or call graphics APIs: " +
                         repr(forbidden))
    ast.parse(source, filename=str(args.source))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(source, encoding="utf-8", newline="\n")
    compile(source, str(args.output), "exec")
    print("Created %s (%d bytes)" % (args.output, args.output.stat().st_size))


if __name__ == "__main__":
    main()
