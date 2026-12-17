#!/usr/bin/env python3
"""Package Chat Bubble Styles as a standalone Consumer plugin."""
import argparse
import ast
from pathlib import Path

REQUIRED = (
    '__id__ = "chat_bubble_styles"',
    '__version__ = "0.2.0-editor-presets-build1"',
    '__build_marker__ = "20261217-bubble-styles-editor-002"',
    "class ChatBubbleStylesPlugin(BasePlugin):",
    "class _MessageBubbleFactoryHook(MethodHook):",
    "class _MessageDrawableBubbleHook(MethodHook):",
    "class _BubbleOpacitySeekBarDelegate",
    "class _BubbleStyleDialogClick",
    "def _show_editor(self):",
    "def _render_editor(self):",
    "def _commit_editor(self, dialog):",
    "def _apply_style(self, drawable, direction, path_params=None):",
    "setRoundRadius",
    "lastRect",
    "tab_rows = (", '"background"', '"shape"', '"text"', '"effects"', '"stickers"', '"presets"',
    "def _install_factory_hook(self):",
    "def _install_draw_hook(self):",
    "def create_settings(self):",
    "setSeparatorsCount(8)",
    "builder.setItems(",
    "def copy_diagnostics(self):",
    "def on_plugin_unload(self):",
)
FORBIDDEN = (
    "chatwall_engine", "ChatWallEngine", "EngineRuntime", "nativeGraphicsLoadFromPath",
    "DexClassLoader", "android.opengl", "EGL14", "GLES20", "System.load",
    "CHATWALL DEX BEGIN", "CHATWALL NATIVE BEGIN",
)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    source = args.source.read_text(encoding="utf-8")
    missing = [item for item in REQUIRED if item not in source]
    forbidden = [item for item in FORBIDDEN if item in source]
    if missing:
        raise SystemExit("Missing Chat Bubble Styles contract: " + repr(missing))
    if forbidden:
        raise SystemExit("Standalone plugin must not depend on Engine: " + repr(forbidden))
    ast.parse(source, filename=str(args.source))
    compile(source, str(args.output), "exec")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(source, encoding="utf-8")
    print("Created %s (%d bytes)" % (args.output, args.output.stat().st_size))

if __name__ == "__main__":
    main()
