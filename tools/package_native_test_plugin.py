#!/usr/bin/env python3
"""Build a self-contained ExteraGram diagnostic plugin from DEX and ABI ZIP."""
import argparse
import base64
import lzma
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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
    parser.add_argument("--dex", required=True, type=Path)
    parser.add_argument("--native-zip", required=True, type=Path)
    parser.add_argument("--template", default=ROOT / "tools/native_test_plugin_template.py", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    dex = args.dex.read_bytes()
    native_zip = args.native_zip.read_bytes()
    source = args.template.read_text(encoding="utf-8")
    source += encoded_block("DEX", dex)
    source += encoded_block("NATIVE", native_zip)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(source, encoding="utf-8", newline="\n")
    print(f"Created {args.output} ({args.output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
