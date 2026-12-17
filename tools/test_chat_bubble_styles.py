#!/usr/bin/env python3
"""Host-side contract checks for Chat Bubble Styles."""
import argparse
import ast
from pathlib import Path

REQUIRED = (
    '__id__ = "chat_bubble_styles"',
    '__version__ = "0.2.0-editor-presets-build1"',
    '__build_marker__ = "20261217-bubble-styles-editor-002"',
    "class ChatBubbleStylesPlugin(BasePlugin):",
    "MESSAGE_BUBBLE_FACTORY_SPECS",
    "drawableMsgIn", "drawableMsgOut", "drawableMsgInMedia", "drawableMsgOutMedia",
    "WeakHashMap", "IdentityHashMap",
    "class _MessageBubbleFactoryHook(MethodHook):",
    "class _MessageDrawableBubbleHook(MethodHook):",
    "MessageDrawable.drawCached", "getThemedDrawable",
    'self._setting_key(direction, "opacity")', 'self._setting_key(direction, "style")', "setSeparatorsCount(8)",
    'builder.setPositiveButton("Готово", None)',
    "positive_button.setOnClickListener(callback)",
    "class _BubbleStyleDialogClick", "builder.setItems(",
    "def _show_editor(self):", "def _render_editor(self):",
    "def _commit_editor(self, dialog):", "def _apply_style(self, drawable, direction):",
    "setRoundRadius", "pathDrawCacheParams", "Сохранить", "Отмена",
    "tab:background", "tab:shape", "tab:text", "tab:effects", "tab:stickers", "tab:presets",
    "native radius adapter active",
    "Стиль входящих сообщений", "Стиль исходящих сообщений",
    "Прозрачность входящих:", "Прозрачность исходящих:",
    "def copy_full_logs(self):", "def copy_diagnostics(self):",
    "def show_logs(self):", "def on_plugin_unload(self):",
)
FORBIDDEN = (
    "chatwall_engine", "ChatWallEngine", "EngineRuntime", "nativeGraphicsLoadFromPath",
    "DexClassLoader", "android.opengl", "EGL14", "GLES20", "System.load",
    "CHATWALL DEX BEGIN", "CHATWALL NATIVE BEGIN",
)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    source = args.source.read_text(encoding="utf-8")
    missing = [item for item in REQUIRED if item not in source]
    forbidden = [item for item in FORBIDDEN if item in source]
    if missing:
        raise SystemExit("Missing source contract: " + repr(missing))
    if forbidden:
        raise SystemExit("Forbidden Engine dependency: " + repr(forbidden))
    tree = ast.parse(source, filename=str(args.source))
    compile(tree, str(args.source), "exec")
    # Verify both directions have isolated settings and the native hook targets stay exact.
    assert 'self._setting_key(direction, "opacity")' in source
    assert 'self._setting_key(direction, "style")' in source
    assert '("android.graphics.Canvas",' in source
    assert '"org.telegram.ui.ActionBar.MessageDrawable$PathDrawParams", "boolean")' in source
    assert len([line for line in source.splitlines() if '"drawableMsg' in line]) == 8
    print("PASS: Chat Bubble Styles host contract and Python syntax")

if __name__ == "__main__":
    main()
