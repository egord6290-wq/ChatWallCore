# -*- coding: utf-8 -*-
"""New Chat Live Wallpapers Consumer; graphics and media engines stay in ChatWallEngine."""
import sys
import traceback

from base_plugin import BasePlugin
from org.telegram.messenger import ApplicationLoader
from ui.settings import Divider, Header, Text


__id__ = "chat_live_wallpapers_next"
__name__ = "Chat Live Wallpapers"
__description__ = "Новый потребитель ChatWallEngine для глобальных и персональных живых обоев"
__author__ = "@DeathSpank17"
__version__ = "0.1.0-foundation-build1"
__build_marker__ = "20261212-live-wallpapers-foundation-001"
__min_version__ = "13.2.2"
__category__ = "libraries"
__icon__ = "ChatWallCorePlugins/1"


class RuntimeContractError(RuntimeError):
    """Raised when the installed Engine does not satisfy Runtime API v1."""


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

    def log(self, message):
        try:
            super().log("[LiveWallpapersNext] " + str(message))
        except Exception:
            pass

    def log_exception(self, label, error):
        self.log("ERROR: " + str(label) + ": " + str(error))
        details = traceback.format_exc()
        if details and details.strip() != "NoneType: None":
            for line in details.rstrip().splitlines():
                self.log("TRACE: " + line)

    def on_plugin_load(self):
        self.ctx = ApplicationLoader.applicationContext
        self.refresh_engine_runtime()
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

    def create_settings(self):
        return [
            Header(text="Chat Live Wallpapers"),
            Text(
                text="Проверить подключение к ChatWallEngine",
                subtext=self.engine_status,
                on_click=lambda *args: self.refresh_engine_runtime(),
            ),
            Divider(),
            Text(text="Consumer " + __version__ + " · " + __build_marker__),
            Text(
                text="Этап 1: архитектурная основа",
                subtext=(
                    "Пока нет назначения обоев и перехвата чатов. "
                    "Следующий этап — безопасная интеграция жизненного цикла чата."
                ),
            ),
        ]

    def on_plugin_unload(self):
        # This stage owns no renderer, Surface, media player, cache lease or Engine handle.
        # Never shut down the process-shared Engine from a Consumer unload callback.
        self.engine_runtime = None
        self.ctx = None
        self.log("Unloaded; no Engine-owned resources were touched.")


__all__ = ["ChatLiveWallpapersNextPlugin"]
