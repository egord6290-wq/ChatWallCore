#!/usr/bin/env python3
"""Package the standalone Shader Lab consumer without Engine payloads."""
import argparse
import ast
from pathlib import Path


REQUIRED = (
    '__id__ = "chatwall_shader_lab"',
    '__version__ = "0.2.1-color-adjust-build1"',
    'get_runtime_api',
    '"draw_channels"',
    '"draw_texture_tint"',
    '"blur_texture"',
    '"execute_effects"',
    '"create_render_target"',
    '"Normal → Tint → Blur"',
    '"color_adjust"',
    '"Color Adjust"',
    "def _prepare_color_adjust(self):",
    "Array.setInt(pass_types, 0, 3)",
    '"brightness"',
    '"contrast"',
    '"saturation"',
    '"Gaussian Blur"',
    '"gaussian_blur"',
    "pattern=calibration-8x8-v2",
    '"Alpha Preview"',
    "Integer(4)",
    'onSurfaceTextureDestroyed',
    'native_api',
    "draw_error = self._read_last_error()",
    "def _read_last_error(self):",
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
    snapshot = source.find("draw_error = self._read_last_error()")
    frame_end = source.find('presented = bool(self._future("frame_end", renderer))')
    if snapshot < 0 or frame_end < 0 or snapshot > frame_end:
        raise SystemExit("Shader Lab must snapshot native draw errors before frame_end clears them")
    ast.parse(source, filename=str(args.source))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(source, encoding="utf-8", newline="\n")
    compile(source, str(args.output), "exec")
    print(f"Created {args.output} ({args.output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
