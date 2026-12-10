#!/usr/bin/env python3
"""Package ChatLiveWallpapers as a consumer of the separately installed ChatWallEngine plugin."""
import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--host-module", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    source = args.source.read_text(encoding="utf-8")
    host_module = args.host_module.read_text(encoding="utf-8")
    source += "\n\n" + host_module + "\n"
    if "# === CHATWALL DEX BEGIN ===\n#" in source or "# === CHATWALL NATIVE BEGIN ===\n#" in source:
        raise SystemExit("Wallpaper consumer must not embed ChatWallEngine payloads")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(source, encoding="utf-8", newline="\n")
    print(f"Created {args.output} ({args.output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
