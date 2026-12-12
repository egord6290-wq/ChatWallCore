# -*- coding: utf-8 -*-
"""New Chat Live Wallpapers Consumer; graphics and media engines stay in ChatWallEngine."""
import datetime
import sys
import threading
import traceback

from java import jclass
from base_plugin import BasePlugin, MethodHook
from client_utils import get_last_fragment
from org.telegram.messenger import ApplicationLoader
from ui.settings import Divider, Header, Text
from android_utils import run_on_ui_thread


__id__ = "chat_live_wallpapers_next"
__name__ = "Chat Live Wallpapers"
__description__ = "Новый потребитель ChatWallEngine для глобальных и персональных живых обоев"
__author__ = "@DeathSpank17"
__version__ = "0.3.0-diagnostics-build1"
__build_marker__ = "20261212-live-chat-diagnostics-001"
__min_version__ = "13.2.2"
__category__ = "libraries"
__icon__ = "ChatWallCorePlugins/1"


class RuntimeContractError(RuntimeError):
    """Raised when the installed Engine does not satisfy Runtime API v1."""


class DiagnosticLogBuffer(object):
    """Thread-safe bounded in-memory diagnostics with full and compact exports."""

    def __init__(self, limit=500):
        self.limit = max(1, int(limit))
        self._entries = []
        self._lock = threading.RLock()

    def append(self, message):
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = "[" + timestamp + "] " + str(message)
        with self._lock:
            self._entries.append(line)
            if len(self._entries) > self.limit:
                del self._entries[:len(self._entries) - self.limit]
        return line

    def snapshot(self):
        with self._lock:
            return list(self._entries)

    def clear(self):
        with self._lock:
            self._entries[:] = []

    def compact(self, max_chars=14000):
        lines = self.snapshot()
        if not lines:
            return "Логи пока пусты."
        selected = []
        for line in lines:
            if len(line) > 700:
                line = line[:697] + "..."
            selected.append(line)
        result = "\n".join(selected)
        if len(result) > max_chars:
            omitted = len(result) - max_chars
            result = "[Начало журнала сокращено примерно на %d символов]\n" % omitted + result[-max_chars:]
        return result


class ChatSessionRegistry(object):
    """Small, graphics-free state model for active Telegram chat fragments."""

    def __init__(self):
        self.fragments = {}
        self.active_fragment = None
        self.active_dialog = None
        self.generation = 0

    def on_create(self, fragment_key, dialog_id):
        self.fragments[int(fragment_key)] = int(dialog_id)

    def on_resume(self, fragment_key, dialog_id):
        fragment_key, dialog_id = int(fragment_key), int(dialog_id)
        self.fragments[fragment_key] = dialog_id
        if self.active_fragment != fragment_key or self.active_dialog != dialog_id:
            self.generation += 1
        self.active_fragment = fragment_key
        self.active_dialog = dialog_id
        return self.snapshot()

    def on_pause(self, fragment_key):
        fragment_key = int(fragment_key)
        if self.active_fragment == fragment_key:
            self.active_fragment = None
            self.active_dialog = None
            self.generation += 1
        return self.snapshot()

    def on_destroy(self, fragment_key):
        fragment_key = int(fragment_key)
        self.fragments.pop(fragment_key, None)
        if self.active_fragment == fragment_key:
            self.active_fragment = None
            self.active_dialog = None
            self.generation += 1
        return self.snapshot()

    def clear(self):
        self.fragments.clear()
        if self.active_fragment is not None:
            self.active_fragment = None
            self.active_dialog = None
            self.generation += 1

    def snapshot(self):
        return {
            "active_fragment": self.active_fragment,
            "active_dialog": self.active_dialog,
            "generation": self.generation,
            "known_fragments": len(self.fragments),
        }


class _ChatLifecycleHook(MethodHook):
    """Dispatches a single lifecycle callback without changing Telegram behavior."""

    def __init__(self, plugin, event, phase):
        super().__init__()
        self.plugin = plugin
        self.event = event
        self.phase = phase

    def before_hooked_method(self, param):
        if self.phase == "before":
            self._dispatch(param)

    def after_hooked_method(self, param):
        if self.phase == "after":
            self._dispatch(param)

    def _dispatch(self, param):
        try:
            self.plugin._on_chat_lifecycle(self.event, param)
        except Exception as error:
            self.plugin.log_exception("chat lifecycle " + self.event, error)


class EngineRuntime(object):
    """Validated, non-owning view of the already-loaded ChatWallEngine API."""

    NATIVE_METHODS = (
        "create_renderer",
        "attach_surface",
        "session_state",
        "create_texture",
        "upload_bitmap",
        "draw_fit",
        "delete_texture",
        "frame_begin",
        "frame_end",
        "detach_surface",
        "destroy_renderer",
    )
    ASSET_METHODS = (
        "assign",
        "remove_assignment",
        "activate",
        "deactivate",
        "preload",
        "get",
        "state",
        "failure",
        "invalidate",
        "stats",
    )
    VIDEO_METHODS = (
        "create",
        "createSession",
        "start",
        "onPrepared",
        "markError",
        "release",
        "pause",
        "resume",
        "destroy",
    )

    def __init__(self, module, runtime):
        self.module = module
        self.runtime = runtime
        self.engine_version = str(getattr(module, "__version__", "unknown"))
        self.native_core_version = str(runtime.get("version", "unknown"))
        self.native_api = runtime.get("native_api")
        self.asset_api = runtime.get("asset_api")
        self.video_api = runtime.get("video_api")

    @classmethod
    def resolve(cls):
        module = sys.modules.get("chatwall_engine")
        engine = getattr(module, "_ACTIVE_INSTANCE", None) if module is not None else None
        getter = getattr(engine, "get_runtime_api", None) if engine is not None else None
        runtime = getter() if callable(getter) else None
        if not isinstance(runtime, dict):
            raise RuntimeContractError(
                "ChatWallEngine не загружен. Сначала включи отдельный Engine."
            )
        if int(runtime.get("api_version", 0)) != 1:
            raise RuntimeContractError("Требуется ChatWallEngine Runtime API v1.")

        result = cls(module, runtime)
        result._validate_map("native_api", result.native_api, cls.NATIVE_METHODS)
        result._validate_map("asset_api", result.asset_api, cls.ASSET_METHODS)
        result._validate_map("video_api", result.video_api, cls.VIDEO_METHODS)
        if result.engine_version == "unknown" or result.native_core_version == "unknown":
            raise RuntimeContractError("Engine или Native Core не сообщил свою версию.")
        return result

    @staticmethod
    def _validate_map(label, methods, required):
        if not isinstance(methods, dict):
            raise RuntimeContractError("ChatWallEngine " + label + " недоступен.")
        missing = [name for name in required if methods.get(name) is None]
        if missing:
            raise RuntimeContractError(
                "В " + label + " отсутствуют методы: " + ", ".join(missing)
            )


class ChatLiveWallpapersNextPlugin(BasePlugin):
    """Consumer foundation. It never loads, shuts down or owns the Engine."""

    def __init__(self):
        super().__init__()
        self.ctx = None
        self.engine_runtime = None
        self.engine_status = "Engine ещё не проверен"
        self.log_buffer = DiagnosticLogBuffer(500)
        self.chat_registry = ChatSessionRegistry()
        self._hooks = []
        self._hook_status = {}
        self._unloading = False

    def log(self, message):
        line = self.log_buffer.append(message)
        try:
            super().log("[LiveWallpapersNext] " + line)
        except Exception:
            pass

    def _clipboard_text(self, text, label, success_message):
        try:
            clip_data = jclass("android.content.ClipData")
            manager = self.ctx.getSystemService("clipboard")
            if manager is None:
                raise RuntimeError("Буфер обмена недоступен")
            manager.setPrimaryClip(clip_data.newPlainText(label, text))
            jclass("android.widget.Toast").makeText(self.ctx, success_message, 0).show()
            return True
        except Exception as error:
            self.log_exception("clipboard export failed", error)
            try:
                jclass("android.widget.Toast").makeText(self.ctx, "Не удалось скопировать логи", 0).show()
            except Exception:
                pass
            return False

    def copy_logs_to_clipboard(self):
        entries = self.log_buffer.snapshot()
        text = "\n".join(entries) if entries else "Логи пока пусты."
        self._clipboard_text(
            text, "ChatLiveWallpapersNext Full Logs",
            "Полные логи скопированы (%d строк)" % len(entries)
        )

    def copy_compact_logs_to_clipboard(self):
        state = self.chat_registry.snapshot()
        hooks = ", ".join(
            name + "=" + ("OK" if ready else "FAIL")
            for name, ready in sorted(self._hook_status.items())
        ) or "not-installed"
        header = (
            "Consumer: " + __version__ + "\n"
            "Build: " + __build_marker__ + "\n"
            "Engine: " + str(self.engine_status) + "\n"
            "Active dialog: " + str(state["active_dialog"]) + "\n"
            "Generation: " + str(state["generation"]) + "\n"
            "Tracked fragments: " + str(state["known_fragments"]) + "\n"
            "Hooks: " + hooks + "\n---- LOG ----\n"
        )
        self._clipboard_text(
            header + self.log_buffer.compact(12000),
            "ChatLiveWallpapersNext Compact Diagnostics",
            "Краткий диагностический отчёт скопирован"
        )

    def show_logs_dialog(self):
        def show():
            try:
                activity = None
                try:
                    fragment = get_last_fragment()
                    if fragment is not None:
                        activity = fragment.getParentActivity()
                except Exception:
                    activity = None
                if activity is None:
                    activity = self.ctx
                entries = self.log_buffer.snapshot()
                message = "\n".join(entries) if entries else "Логи пока пусты."
                builder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")(activity)
                builder.setTitle("Логи Consumer (%d/%d)" % (len(entries), self.log_buffer.limit))
                builder.setMessage(message)
                builder.setPositiveButton("Закрыть", None)
                builder.show()
            except Exception as error:
                self.log_exception("show logs dialog failed", error)
        run_on_ui_thread(show)

    def clear_logs(self):
        self.log_buffer.clear()
        try:
            jclass("android.widget.Toast").makeText(self.ctx, "Логи очищены", 0).show()
        except Exception:
            pass

    def log_exception(self, label, error):
        self.log("ERROR: " + str(label) + ": " + str(error))
        details = traceback.format_exc()
        if details and details.strip() != "NoneType: None":
            for line in details.rstrip().splitlines():
                self.log("TRACE: " + line)

    def on_plugin_load(self):
        self._unloading = False
        self.ctx = ApplicationLoader.applicationContext
        self.refresh_engine_runtime()
        self._install_chat_hooks()
        self._seed_current_chat()
        self.log("Loaded; legacy ChatLiveWallpapers and Engine source are not modified.")

    def refresh_engine_runtime(self):
        try:
            runtime = EngineRuntime.resolve()
            self.engine_runtime = runtime
            self.engine_status = (
                "Runtime API v1 · Engine " + runtime.engine_version
                + " · Native Core " + runtime.native_core_version
            )
            self.log("Runtime API v1 validated; " + self.engine_status)
            return True
        except Exception as error:
            self.engine_runtime = None
            self.engine_status = str(error)
            self.log_exception("Engine Runtime API validation failed", error)
            return False

    @staticmethod
    def _find_chat_method(chat_class, method_name, parameter_types):
        """Find lifecycle methods declared on ChatActivity or its Telegram superclasses."""
        current = chat_class
        while current is not None:
            try:
                return current.getDeclaredMethod(method_name, *parameter_types)
            except Exception:
                current = current.getSuperclass()
        raise AttributeError("No matching lifecycle method: " + method_name)

    def _install_chat_hooks(self):
        """Install only lifecycle observers; never modify a ChatActivity or its views."""
        try:
            loader = self.ctx.getClassLoader()
            chat_class = loader.loadClass("org.telegram.ui.ChatActivity")
            context_class = jclass("android.content.Context")
            specs = (
                ("createView", [context_class], "create", "after"),
                ("onResume", [], "resume", "after"),
                ("onPause", [], "pause", "before"),
                ("onFragmentDestroy", [], "destroy", "before"),
            )
            for method_name, parameter_types, event, phase in specs:
                try:
                    method = self._find_chat_method(chat_class, method_name, parameter_types)
                    callback = _ChatLifecycleHook(self, event, phase)
                    self.hook_method(method, callback)
                    self._hooks.append(callback)
                    self._hook_status[method_name] = True
                    self.log("Chat hook installed: %s.%s" % (
                        str(method.getDeclaringClass().getSimpleName()), method_name
                    ))
                except Exception as error:
                    self._hook_status[method_name] = False
                    self.log("Chat hook unavailable: ChatActivity.%s: %s" % (method_name, error))
            required_ok = bool(
                self._hook_status.get("createView") and self._hook_status.get("onResume")
            )
            self.log("Chat lifecycle observers %s; pause/destroy availability=%s/%s" % (
                "ready" if required_ok else "partial",
                self._hook_status.get("onPause"), self._hook_status.get("onFragmentDestroy")
            ))
            return required_ok
        except Exception as error:
            self.log_exception("Chat lifecycle hook installation failed", error)
            return False

    @staticmethod
    def _fragment_key(fragment):
        return int(jclass("java.lang.System").identityHashCode(fragment))

    @staticmethod
    def _dialog_id(fragment):
        return int(fragment.getDialogId())

    def _on_chat_lifecycle(self, event, param):
        if self._unloading:
            return
        fragment = param.thisObject
        if str(fragment.getClass().getSimpleName()) != "ChatActivity":
            return
        fragment_key = self._fragment_key(fragment)
        dialog_id = self._dialog_id(fragment)

        if event == "create":
            self.chat_registry.on_create(fragment_key, dialog_id)
        elif event == "resume":
            self.chat_registry.on_resume(fragment_key, dialog_id)
        elif event == "pause":
            self.chat_registry.on_pause(fragment_key)
        elif event == "destroy":
            self.chat_registry.on_destroy(fragment_key)
        else:
            return

        state = self.chat_registry.snapshot()
        self.log(
            "Chat lifecycle: event=%s fragment=%d active=%s generation=%d tracked=%d" % (
                event,
                fragment_key,
                str(state["active_fragment"]),
                state["generation"],
                state["known_fragments"],
            )
        )

    def _seed_current_chat(self):
        """Cover the case where the plugin is enabled while a chat is already open."""
        try:
            fragment = get_last_fragment()
            if fragment is None or str(fragment.getClass().getSimpleName()) != "ChatActivity":
                return
            self._on_chat_lifecycle("create", type("HookParam", (), {"thisObject": fragment})())
            self._on_chat_lifecycle("resume", type("HookParam", (), {"thisObject": fragment})())
        except Exception as error:
            self.log_exception("initial active chat detection", error)

    def create_settings(self):
        state = self.chat_registry.snapshot()
        active = "нет"
        if state["active_dialog"] is not None:
            active = "да · fragment " + str(state["active_fragment"])
        hook_summary = " · ".join(
            name + "=" + ("OK" if ready else "нет")
            for name, ready in sorted(self._hook_status.items())
        ) or "хуки ещё не установлены"
        return [
            Header(text="Chat Live Wallpapers"),
            Text(
                text="Проверить подключение к ChatWallEngine",
                subtext=self.engine_status,
                on_click=lambda *args: self.refresh_engine_runtime(),
            ),
            Divider(),
            Header(text="Жизненный цикл чатов"),
            Text(
                text="Активный чат: " + active,
                subtext=(
                    "Поколение: %d · Отслеживается фрагментов: %d · %s"
                    % (state["generation"], state["known_fragments"], hook_summary)
                ),
            ),
            Divider(),
            Header(text="Диагностика и логи"),
            Text(
                text="Показать журнал",
                subtext="Последние %d событий" % len(self.log_buffer.snapshot()),
                on_click=lambda *args: self.show_logs_dialog(),
            ),
            Text(text="Скопировать полные логи",
                 on_click=lambda *args: self.copy_logs_to_clipboard()),
            Text(
                text="Скопировать краткий отчёт",
                subtext="Версии, состояние чатов, хуки и последние события",
                on_click=lambda *args: self.copy_compact_logs_to_clipboard(),
            ),
            Text(text="Очистить журнал",
                 on_click=lambda *args: self.clear_logs()),
            Divider(),
            Text(text="Consumer " + __version__ + " · " + __build_marker__),
            Text(
                text="Этап 2: наблюдение за жизненным циклом",
                subtext=(
                    "Назначение обоев, декодирование и графические слои пока не включены. "
                    "Consumer только отслеживает создание, открытие, паузу и уничтожение чатов."
                ),
            ),
        ]

    def on_plugin_unload(self):
        self._unloading = True
        self.chat_registry.clear()
        self.engine_runtime = None
        self.ctx = None
        self.log("Unloaded; lifecycle callbacks are inert and no Engine-owned resources were touched.")


__all__ = ["ChatLiveWallpapersNextPlugin"]
