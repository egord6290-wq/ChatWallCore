#!/usr/bin/env python3
"""Package ChatLiveWallpapers with the matching ChatWallCore DEX and native ABI bundle."""
import argparse
import base64
import lzma
from pathlib import Path


def encoded_block(label: str, data: bytes) -> str:
    packed = lzma.compress(data, preset=9)
    encoded = base64.b64encode(packed).decode("ascii")
    lines = [encoded[i:i + 76] for i in range(0, len(encoded), 76)]
    return (
        f"\n# === CHATWALL {label} BEGIN ===\n"
        + "".join("# " + line + "\n" for line in lines)
        + f"# === CHATWALL {label} END ===\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--host-module", required=True, type=Path)
    parser.add_argument("--dex", required=True, type=Path)
    parser.add_argument("--native-zip", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    source = args.source.read_text(encoding="utf-8")
    host_module = args.host_module.read_text(encoding="utf-8")
    source += "\n\n" + host_module + "\n"
    if any(line.strip() in ("# === CHATWALL DEX BEGIN ===", "# === CHATWALL NATIVE BEGIN ===") for line in source.splitlines()):
        raise SystemExit("Source already contains embedded payload blocks")
    dex = args.dex.read_bytes()
    if not dex.startswith(b"dex\n035\0"):
        raise SystemExit("ChatWallCore DEX has an unexpected header")
    native_zip = args.native_zip.read_bytes()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    source += encoded_block("DEX", dex)
    source += encoded_block("NATIVE", native_zip)
    args.output.write_text(source, encoding="utf-8", newline="\n")
    print(f"Created {args.output} ({args.output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
