#!/usr/bin/env python3
"""Package the standalone Shader Lab consumer without Engine payloads."""
import argparse
import ast
from pathlib import Path


REQUIRED = (
    '__id__ = "chatwall_shader_lab"',
    '__version__ = "0.1.7-shader-lab-build8"',
    'get_runtime_api',
    '"draw_channels"',
    '"draw_texture_tint"',
    "pattern=calibration-8x8-v2",
    '"Alpha Preview"',
    "Integer(4)",
    'onSurfaceTextureDestroyed',
    'native_api',
)
FORBIDDEN = (
    "CHATWALL DEX BEGIN",
    "CHATWALL NATIVE BEGIN",
    "base64.b64decode",
    "lzma.decompress",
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
        raise SystemExit("Shader Lab source is missing required API/lifecycle markers: " + repr(missing))
    if forbidden:
        raise SystemExit("Shader Lab must not embed Engine payloads: " + repr(forbidden))
    ast.parse(source, filename=str(args.source))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(source, encoding="utf-8", newline="\n")
    compile(source, str(args.output), "exec")
    print(f"Created {args.output} ({args.output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
