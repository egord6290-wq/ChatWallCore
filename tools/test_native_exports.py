#!/usr/bin/env python3
"""Audit the Android shared-library export surface produced by llvm-nm."""
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: test_native_exports.py <llvm-nm-exports.txt>")
    exports_path = Path(sys.argv[1])
    if not exports_path.is_file():
        raise SystemExit("missing native export listing: " + str(exports_path))
    symbols = set()
    records = []
    for line in exports_path.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if len(fields) >= 2:
            symbol_type, symbol = fields[-2], fields[-1]
            symbols.add(symbol)
            records.append((symbol_type, symbol))

    # Dynamic RTTI/vtable data from the C++ ABI is not an exported callable
    # implementation entrypoint. Audit exported C++ text/weak functions.
    mangled_functions = sorted(symbol for symbol_type, symbol in records
                               if symbol_type in ("T", "W") and re.match(r"^_Z", symbol))
    demangler = shutil.which("c++filt") or shutil.which("llvm-cxxfilt")
    assert not mangled_functions or demangler, "C++ export audit requires c++filt or llvm-cxxfilt"
    unexpected_cpp = []
    for symbol in mangled_functions:
        result = subprocess.run([demangler, symbol], check=True, capture_output=True, text=True)
        name = result.stdout.strip()
        if not name.startswith(("std::", "__gnu_cxx::", "__cxxabiv1::", "operator new(", "operator delete(")):
            unexpected_cpp.append(symbol + " => " + name)
    assert not unexpected_cpp, (
        "non-standard C++ implementation symbols leaked from libwlc_graphics.so: "
        + "; ".join(unexpected_cpp[:12]))

    internal = sorted(symbol for symbol in symbols if symbol.startswith("wlc_graphics_internal_"))
    assert not internal, "internal graphics symbols leaked: " + ", ".join(internal[:12])

    graphics = (ROOT / "src/main/java/com/chatwallcore/NativeGraphics.java").read_text(encoding="utf-8")
    declared_native = set(re.findall(
        r"private\s+static\s+native\s+[\w\[\]]+\s+(native\w+)\s*\(",
        graphics))
    exported_jni = {symbol.split("NativeGraphics_", 1)[1]
                    for symbol in symbols
                    if symbol.startswith("Java_com_chatwallcore_NativeGraphics_")}
    assert exported_jni == declared_native, (
        "JNI export mismatch; missing=" + repr(sorted(declared_native - exported_jni))
        + "; unexpected=" + repr(sorted(exported_jni - declared_native)))

    assert any(symbol.startswith("wlc_graphics_") for symbol in symbols), (
        "public C graphics API exports are missing")
    print("Native export audit: PASS; JNI=" + str(len(exported_jni))
          + "; public C graphics symbols="
          + str(sum(1 for symbol in symbols if symbol.startswith("wlc_graphics_"))))


if __name__ == "__main__":
    main()
