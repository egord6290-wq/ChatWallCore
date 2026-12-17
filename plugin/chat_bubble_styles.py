# -*- coding: utf-8 -*-
"""Standalone ExteraGram message-bubble appearance plugin."""
import datetime
import traceback

from java import jclass, jarray, dynamic_proxy
from base_plugin import BasePlugin, MethodHook
from client_utils import get_last_fragment
from ui.settings import Divider, Header, Text
from android_utils import run_on_ui_thread


MESSAGE_BUBBLE_FACTORY_SPECS = {
    "drawableMsgIn": (0, False, False),
    "drawableMsgInSelected": (0, False, True),
    "drawableMsgInMedia": (1, False, False),
    "drawableMsgInMediaSelected": (1, False, True),
    "drawableMsgOut": (0, True, False),
    "drawableMsgOutSelected": (0, True, True),
    "drawableMsgOutMedia": (1, True, False),
    "drawableMsgOutMediaSelected": (1, True, True),
}

# Radius is in dp; zero delegates to ExteraGram's native bubble-radius setting.
STYLE_PRESETS = (
    ("default", "Обычный", 0),
    ("soft", "Мягкий", 12),
    ("round", "Округлый", 20),
    ("pill", "Капсула", 30),
)


__id__ = "chat_bubble_styles"
__name__ = "Chat Bubble Styles"
__description__ = "Настройка оформления и прозрачности пузырьков сообщений"
__author__ = "@DeathSpank17"
__version__ = "0.2.0-editor-presets-build1"
__build_marker__ = "20261217-bubble-styles-editor-002"
__min_version__ = "13.2.2"
__category__ = "appearance"
__icon__ = "ChatWallCorePlugins/1"


class DiagnosticLogBuffer(object):
    def __init__(self, limit=400):
        self.limit = max(1, int(limit))
        self.entries = []

    def append(self, message):
        line = "[%s] %s" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), str(message))
        self.entries.append(line)
        if len(self.entries) > self.limit:
            del self.entries[:len(self.entries) - self.limit]
        return line

    def snapshot(self):
        return list(self.entries)

    def clear(self):
        self.entries[:] = []

    def compact(self, max_chars=12000):
        if not self.entries:
            return "Логи пока пусты."
        value = "\n".join(self.entries)
        return value[-max_chars:]


class _MessageBubbleFactoryHook(MethodHook):
    def __init__(self, plugin):
        super().__init__()
        self.plugin = plugin

    def after_hooked_method(self, param):
        if self.plugin._unloading or not self.plugin._factory_hook_status:
            return
        try:
            if param.hasThrowable():
                return
            replacement = self.plugin._factory_message_bubble_drawable(
                param.thisObject, param.args[0], param.getResult()
            )
            if replacement is not None:
                param.setResult(replacement)
        except Exception as error:
            self.plugin._factory_errors += 1
            self.plugin._factory_hook_status = False
            self.plugin.log_exception("bubble factory hook disabled", error)


class _MessageDrawableBubbleHook(MethodHook):
    def __init__(self, plugin):
        super().__init__()
        self.plugin = plugin
        self.states = {}

    @staticmethod
    def _key(param):
        return int(jclass("java.lang.System").identityHashCode(param))

    def before_hooked_method(self, param):
        if self.plugin._unloading or not self.plugin._draw_hook_status:
            return
        self.plugin._draw_calls += 1
        try:
            state = self.plugin._begin_bubble_draw(param.thisObject)
            if state is not None:
                self.states[self._key(param)] = state
                self.plugin._draw_applied += 1
            else:
                self.plugin._draw_skipped += 1
            self.plugin._log_draw_stats()
        except Exception as error:
            self.plugin._draw_errors += 1
            self.plugin._draw_hook_status = False
            self.plugin.log_exception("bubble draw hook disabled before draw", error)

    def after_hooked_method(self, param):
        state = self.states.pop(self._key(param), None)
        if state is None:
            return
        try:
            self.plugin._end_bubble_draw(param.thisObject, state)
        except Exception as error:
            self.plugin._draw_errors += 1
            self.plugin._draw_hook_status = False
            self.plugin.log_exception("bubble draw hook disabled after restore", error)


class _BubbleOpacitySeekBarDelegate(dynamic_proxy(jclass("org.telegram.ui.Components.SeekBarView$SeekBarViewDelegate"))):
    def __init__(self, plugin, direction, value_view, initial_value):
        super().__init__()
        self.plugin = plugin
        self.direction = direction
        self.value_view = value_view
        self.pending_value = int(initial_value)

    def onSeekBarDrag(self, stop, progress):
        value = max(20, min(100, 20 + int(round(float(progress) * 8.0)) * 10))
        self.pending_value = value
        self.value_view.setText("%d%%" % value)

    def getStepsCount(self):
        return 8

    def needVisuallyDivideSteps(self):
        return True


class _BubbleOpacityDialogButtonClick(dynamic_proxy(jclass("android.view.View$OnClickListener"))):
    def __init__(self, plugin, delegate, dialog):
        super().__init__()
        self.plugin = plugin
        self.delegate = delegate
        self.dialog = dialog

    def onClick(self, view):
        try:
            self.plugin._set_opacity(self.delegate.direction, self.delegate.pending_value)
            self.dialog.dismiss()
        except Exception as error:
            self.plugin.log_exception("opacity dialog commit failed", error)


class _BubbleStyleDialogClick(dynamic_proxy(jclass("android.content.DialogInterface$OnClickListener"))):
    def __init__(self, plugin, direction):
        super().__init__()
        self.plugin = plugin
        self.direction = direction

    def onClick(self, dialog, which):
        try:
            index = int(which)
            if index < 0 or index >= len(STYLE_PRESETS):
                return
            key, label = STYLE_PRESETS[index]
            self.plugin._set_style(self.direction, key, label)
            dialog.dismiss()
        except Exception as error:
            self.plugin.log_exception("style dialog selection failed", error)


class _BubbleEditorClick(dynamic_proxy(jclass("android.view.View$OnClickListener"))):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def onClick(self, view):
        try:
            self.callback(view)
        except Exception:
            pass


class _BubbleEditorOpacityDelegate(dynamic_proxy(jclass("org.telegram.ui.Components.SeekBarView$SeekBarViewDelegate"))):
    def __init__(self, state, direction, value_view, on_change):
        super().__init__()
        self.state = state
        self.direction = direction
        self.value_view = value_view
        self.on_change = on_change

    def onSeekBarDrag(self, stop, progress):
        value = max(20, min(100, 20 + int(round(float(progress) * 8.0)) * 10))
        self.state["opacity"][self.direction] = value
        self.value_view.setText("%d%%" % value)
        if stop:
            self.on_change()

    def getStepsCount(self):
        return 8

    def needVisuallyDivideSteps(self):
        return True


class ChatBubbleStylesPlugin(BasePlugin):
    def __init__(self):
        super().__init__()
        self.ctx = None
        self.log_buffer = DiagnosticLogBuffer()
        self._unloading = False
        self._hooks = []
        self._factory_hooks = []
        self._draw_hooks = []
        self._factory_hook_status = False
        self._draw_hook_status = False
        self._factory_calls = 0
        self._factory_created = 0
        self._factory_cache_hits = 0
        self._factory_skipped = 0
        self._factory_errors = 0
        self._draw_calls = 0
        self._draw_applied = 0
        self._draw_skipped = 0
        self._draw_errors = 0
        self._drawable_cache = jclass("java.util.WeakHashMap")()
        self._reflection_fields = {}
        self._opacity = {"in": 100, "out": 100}
        self._styles = {"in": "default", "out": "default"}
        self._opacity_dialog_callback = None
        self._style_dialog_callback = None
        self._style_applied = jclass("java.util.WeakHashMap")()
        self._editor_dialog = None
        self._editor_state = None
        self._editor_views = None
        self._editor_callbacks = []
        self._editor_history = []
        self._editor_future = []
        self._settings_calls = 0
        self._settings_rows = 0
        self._settings_bubble_rows = 0

    def log(self, message):
        line = self.log_buffer.append(message)
        try:
            super().log("[ChatBubbleStyles] " + line)
        except Exception:
            pass

    def log_exception(self, label, error):
        self.log("ERROR: %s: %s" % (label, error))
        details = traceback.format_exc()
        if details and details.strip() != "NoneType: None":
            for line in details.rstrip().splitlines():
                self.log("TRACE: " + line)

    def _activity(self):
        try:
            fragment = get_last_fragment()
            if fragment is not None:
                activity = fragment.getParentActivity()
                if activity is not None:
                    return activity
        except Exception:
            pass
        return self.ctx

    def _setting_key(self, direction, suffix):
        return "bubble_%s_%s_v1" % (direction, suffix)

    def _load_preferences(self):
        for direction in ("in", "out"):
            try:
                value = int(self.get_setting(self._setting_key(direction, "opacity"), 100))
            except Exception:
                value = 100
            self._opacity[direction] = max(20, min(100, value))
            style = str(self.get_setting(self._setting_key(direction, "style"), "default"))
            valid = [item[0] for item in STYLE_PRESETS]
            self._styles[direction] = style if style in valid else "default"
        self.log("Preferences loaded: incoming=%d%%/%s outgoing=%d%%/%s" % (
            self._opacity["in"], self._styles["in"],
            self._opacity["out"], self._styles["out"]))

    def _set_opacity(self, direction, value):
        value = max(20, min(100, int(value)))
        self._opacity[direction] = value
        self.set_setting(self._setting_key(direction, "opacity"), value)
        self.log("Opacity changed: %s=%d%%" % (direction, value))
        self._toast("Прозрачность сохранена: %d%%" % value)

    def _set_style(self, direction, key, label):
        self._styles[direction] = key
        self.set_setting(self._setting_key(direction, "style"), key)
        self.log("Style preset selected: %s=%s (%s); native radius adapter active" % (
            direction, key, label))
        self._toast("Выбран стиль: " + label)

    def _apply_style(self, drawable, direction):
        key = self._styles.get(direction, "default")
        try:
            if str(self._style_applied.get(drawable)) == key:
                return
            radius = 0
            for preset_key, _label, preset_radius in STYLE_PRESETS:
                if preset_key == key:
                    radius = preset_radius
                    break
            AndroidUtilities = jclass("org.telegram.messenger.AndroidUtilities")
            drawable.setRoundRadius(int(AndroidUtilities.dp(radius)))
            drawable.setRoundingRadius(0.0)
            # Drop the cached PathDrawParams so a changed radius is used on the next draw.
            try:
                field = drawable.getClass().getDeclaredField("pathDrawCacheParams")
                field.setAccessible(True)
                field.set(drawable, None)
            except Exception:
                pass
            self._style_applied.put(drawable, key)
        except Exception as error:
            self.log_exception("native bubble style application failed", error)

    def _toast(self, message):
        try:
            jclass("android.widget.Toast").makeText(self.ctx, message, 0).show()
        except Exception:
            pass

    def _show_style_dialog(self, direction):
        if direction not in ("in", "out"):
            raise ValueError("Unknown bubble direction: " + str(direction))

        def show():
            try:
                labels = []
                for key, label in STYLE_PRESETS:
                    active = "✓ " if self._styles[direction] == key else ""
                    labels.append(active + label)
                callback = _BubbleStyleDialogClick(self, direction)
                self._style_dialog_callback = callback
                builder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")(self._activity())
                builder.setTitle("Стиль входящих сообщений" if direction == "in" else "Стиль исходящих сообщений")
                builder.setItems(jarray(jclass("java.lang.CharSequence"))(labels), callback)
                builder.setNegativeButton("Закрыть", None)
                builder.show()
            except Exception as error:
                self.log_exception("show style selector failed", error)
        run_on_ui_thread(show)

    def _show_opacity_dialog(self, direction):
        if direction not in ("in", "out"):
            raise ValueError("Unknown bubble direction: " + str(direction))

        def show():
            try:
                activity = self._activity()
                value = self._opacity[direction]
                LinearLayout = jclass("android.widget.LinearLayout")
                TextView = jclass("android.widget.TextView")
                SeekBarView = jclass("org.telegram.ui.Components.SeekBarView")
                AndroidUtilities = jclass("org.telegram.messenger.AndroidUtilities")
                layout = LinearLayout(activity)
                layout.setOrientation(LinearLayout.VERTICAL)
                padding = AndroidUtilities.dp(20)
                layout.setPadding(padding, padding, padding, AndroidUtilities.dp(8))
                title = TextView(activity)
                title.setText("Прозрачность входящих" if direction == "in" else "Прозрачность исходящих")
                title.setTextSize(16)
                layout.addView(title, LinearLayout.LayoutParams(-1, -2))
                value_view = TextView(activity)
                value_view.setText("%d%%" % value)
                value_view.setTextSize(14)
                layout.addView(value_view, LinearLayout.LayoutParams(-1, -2))
                slider = SeekBarView(activity, False, None)
                slider.setSeparatorsCount(8)
                delegate = _BubbleOpacitySeekBarDelegate(self, direction, value_view, value)
                slider.setDelegate(delegate)
                slider.setProgress(float(value - 20) / 80.0)
                layout.addView(slider, LinearLayout.LayoutParams(-1, AndroidUtilities.dp(48)))
                builder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")(activity)
                builder.setTitle("Прозрачность пузырьков")
                builder.setView(layout)
                builder.setPositiveButton("Готово", None)
                builder.setNegativeButton("Отмена", None)
                dialog = builder.show()
                positive_button = dialog.getButton(-1)
                if positive_button is None:
                    raise RuntimeError("Dialog positive button is unavailable")
                callback = _BubbleOpacityDialogButtonClick(self, delegate, dialog)
                self._opacity_dialog_callback = callback
                positive_button.setOnClickListener(callback)
            except Exception as error:
                self.log_exception("show opacity dialog failed", error)
        run_on_ui_thread(show)

    def _factory_message_bubble_drawable(self, cell, key, original):
        key = str(key)
        spec = MESSAGE_BUBBLE_FACTORY_SPECS.get(key)
        if spec is None or self._unloading:
            return None
        self._factory_calls += 1
        if original is None:
            self._factory_skipped += 1
            return None
        default_drawable = jclass("org.telegram.ui.ActionBar.Theme").getThemeDrawable(key)
        if default_drawable is None or not bool(original.equals(default_drawable)):
            self._factory_skipped += 1
            return None
        if str(original.getClass().getName()) != "org.telegram.ui.ActionBar.MessageDrawable":
            self._factory_skipped += 1
            return None
        cell_cache = self._drawable_cache.get(cell)
        if cell_cache is None:
            cell_cache = jclass("java.util.HashMap")()
            self._drawable_cache.put(cell, cell_cache)
        source_cache = cell_cache.get(key)
        if source_cache is None:
            source_cache = jclass("java.util.IdentityHashMap")()
            cell_cache.put(key, source_cache)
        cached = source_cache.get(default_drawable)
        if cached is not None:
            self._factory_cache_hits += 1
            return cached
        drawable = jclass("org.telegram.ui.ActionBar.MessageDrawable")(
            int(spec[0]), bool(spec[1]), bool(spec[2]))
        source_cache.put(default_drawable, drawable)
        self._factory_created += 1
        return drawable

    def _reflection_fields_for(self, drawable):
        name = str(drawable.getClass().getName())
        fields = self._reflection_fields.get(name)
        if fields is None:
            cls = drawable.getClass()
            fields = {}
            for field_name in ("currentType", "isOut"):
                field = cls.getDeclaredField(field_name)
                field.setAccessible(True)
                fields[field_name] = field
            self._reflection_fields[name] = fields
        return fields

    def _begin_bubble_draw(self, drawable):
        if drawable is None:
            return None
        fields = self._reflection_fields_for(drawable)
        if int(fields["currentType"].getInt(drawable)) not in (0, 1):
            return None
        direction = "out" if bool(fields["isOut"].getBoolean(drawable)) else "in"
        self._apply_style(drawable, direction)
        opacity = self._opacity[direction]
        if opacity >= 100:
            return None
        old_alpha = int(drawable.paint.getAlpha())
        try:
            drawable.setAlpha(max(0, min(255, int(old_alpha * opacity / 100.0))))
            return {"alpha": old_alpha}
        except Exception:
            try:
                drawable.setAlpha(old_alpha)
            except Exception:
                pass
            raise

    @staticmethod
    def _end_bubble_draw(drawable, state):
        drawable.setAlpha(state["alpha"])

    def _log_draw_stats(self):
        if self._draw_calls == 1 or self._draw_calls % 100 == 0:
            self.log("Draw hook: calls=%d applied=%d skipped=%d errors=%d incoming=%d%% outgoing=%d%%" % (
                self._draw_calls, self._draw_applied, self._draw_skipped, self._draw_errors,
                self._opacity["in"], self._opacity["out"]))

    def _install_factory_hook(self):
        try:
            cell_class = self.ctx.getClassLoader().loadClass("org.telegram.ui.Cells.ChatMessageCell")
            installed = 0
            for method in cell_class.getDeclaredMethods():
                params = method.getParameterTypes()
                if (str(method.getName()) == "getThemedDrawable" and len(params) == 1
                        and str(params[0].getName()) == "java.lang.String"
                        and str(method.getReturnType().getName()) == "android.graphics.drawable.Drawable"):
                    callback = _MessageBubbleFactoryHook(self)
                    self.hook_method(method, callback)
                    self._factory_hooks.append(callback)
                    self._hooks.append(callback)
                    installed += 1
            self._factory_hook_status = installed == 1
            self.log("ChatMessageCell.getThemedDrawable(String): %s (matches=%d)" % (
                "installed" if self._factory_hook_status else "unavailable", installed))
        except Exception as error:
            self._factory_hook_status = False
            self.log_exception("factory hook installation failed", error)
        return self._factory_hook_status

    def _install_draw_hook(self):
        try:
            drawable_class = self.ctx.getClassLoader().loadClass("org.telegram.ui.ActionBar.MessageDrawable")
            expected = ("android.graphics.Canvas",
                        "org.telegram.ui.ActionBar.MessageDrawable$PathDrawParams", "boolean")
            installed = 0
            for method in drawable_class.getDeclaredMethods():
                params = method.getParameterTypes()
                if str(method.getName()) != "drawCached" or len(params) != 3:
                    continue
                names = tuple(str(params[index].getName()) for index in range(3))
                if names == expected:
                    callback = _MessageDrawableBubbleHook(self)
                    self.hook_method(method, callback)
                    self._draw_hooks.append(callback)
                    self._hooks.append(callback)
                    installed += 1
            self._draw_hook_status = installed == 1
            self.log("MessageDrawable.drawCached(Canvas, PathDrawParams, boolean): %s (matches=%d)" % (
                "installed" if self._draw_hook_status else "unavailable", installed))
        except Exception as error:
            self._draw_hook_status = False
            self.log_exception("draw hook installation failed", error)
        return self._draw_hook_status

    def _diagnostic_text(self):
        return (
            "Plugin: %s\nBuild: %s\nFactory: installed=%s calls=%d created=%d cache_hits=%d skipped=%d errors=%d\n"
            "Draw hook: installed=%s calls=%d applied=%d skipped=%d errors=%d\n"
            "Opacity: incoming=%d%% outgoing=%d%%\nStyles: incoming=%s outgoing=%s\n"
            "Settings: calls=%d rows=%d bubble_rows=%d\n---- LOG ----\n%s"
        ) % (
            __version__, __build_marker__, self._factory_hook_status, self._factory_calls,
            self._factory_created, self._factory_cache_hits, self._factory_skipped, self._factory_errors,
            self._draw_hook_status, self._draw_calls, self._draw_applied, self._draw_skipped, self._draw_errors,
            self._opacity["in"], self._opacity["out"], self._styles["in"], self._styles["out"],
            self._settings_calls, self._settings_rows, self._settings_bubble_rows,
            self.log_buffer.compact(10000))

    def _copy_text(self, value, label, message):
        try:
            manager = self.ctx.getSystemService("clipboard")
            manager.setPrimaryClip(jclass("android.content.ClipData").newPlainText(label, value))
            self._toast(message)
        except Exception as error:
            self.log_exception("clipboard export failed", error)
            self._toast("Не удалось скопировать")

    def copy_full_logs(self):
        self._copy_text("\n".join(self.log_buffer.snapshot()) or "Логи пока пусты.",
                        "Chat Bubble Styles Logs", "Полные логи скопированы")

    def copy_diagnostics(self):
        self._copy_text(self._diagnostic_text(), "Chat Bubble Styles Diagnostics",
                        "Краткий отчёт скопирован")

    def show_logs(self):
        def show():
            try:
                entries = self.log_buffer.snapshot()
                builder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")(self._activity())
                builder.setTitle("Логи Chat Bubble Styles (%d/%d)" % (len(entries), self.log_buffer.limit))
                builder.setMessage("\n".join(entries) if entries else "Логи пока пусты.")
                builder.setPositiveButton("Закрыть", None)
                builder.show()
            except Exception as error:
                self.log_exception("show logs failed", error)
        run_on_ui_thread(show)

    def create_settings(self):
        self._settings_calls += 1
        self.log("create_settings entered: call=%d" % self._settings_calls)
        rows = [
            Header(text="Панели сообщений"),
            Text(text="Оформление пузырьков",
                 subtext="Входящие и исходящие · фон, форма, прозрачность и пресеты",
                 on_click=lambda *args: self._show_editor()),
            Divider(),
            Header(text="Диагностика и логи"),
            Text(text="Состояние перехватов",
                 subtext="Factory: %s · Draw: %s" % (
                     "установлен" if self._factory_hook_status else "недоступен",
                     "установлен" if self._draw_hook_status else "недоступен")),
            Text(text="Показать логи плагина",
                 subtext="%d записей" % len(self.log_buffer.snapshot()),
                 on_click=lambda *args: self.show_logs()),
            Text(text="Скопировать полные логи",
                 on_click=lambda *args: self.copy_full_logs()),
            Text(text="Скопировать краткий отчёт",
                 on_click=lambda *args: self.copy_diagnostics()),
            Text(text="Очистить логи",
                 on_click=lambda *args: self.log_buffer.clear()),
            Divider(),
            Text(text="Chat Bubble Styles " + __version__ + " · " + __build_marker__),
        ]
        self._settings_rows = len(rows)
        self._settings_bubble_rows = 1
        self.log("create_settings returned: rows=%d editor_rows=1" % self._settings_rows)
        return rows

    @staticmethod
    def _style_label(key):
        for item_key, label, _radius in STYLE_PRESETS:
            if item_key == key:
                return label
        return "Обычный"

    def on_plugin_load(self):
        self._unloading = False
        from org.telegram.messenger import ApplicationLoader
        self.ctx = ApplicationLoader.applicationContext
        self._load_preferences()
        factory = self._install_factory_hook()
        draw = self._install_draw_hook()
        self.log("Loaded standalone; no graphics runtime or wallpaper consumer dependency. factory=%s draw=%s" % (
            factory, draw))

    def on_plugin_unload(self):
        self._unloading = True
        self._factory_hook_status = False
        self._draw_hook_status = False
        self._drawable_cache.clear()
        self._reflection_fields.clear()
        self._style_applied.clear()
        self._editor_dialog = None
        self._editor_state = None
        self._editor_views = None
        self._editor_callbacks[:] = []
        self._factory_hooks[:] = []
        self._draw_hooks[:] = []
        self._opacity_dialog_callback = None
        self._style_dialog_callback = None
        self.log("Unloaded; drawable cache and callbacks released.")


__all__ = ["ChatBubbleStylesPlugin"]
