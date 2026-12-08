# -*- coding: utf-8 -*-
"""ChatWallEngine — отдельный графический движок для плагинов ExteraGram/AyuGram."""
import base64
import io
import hashlib
import lzma
import os
import sys
import zipfile

from base_plugin import BasePlugin
from java import jclass
from android.widget import TextView
from org.telegram.messenger import ApplicationLoader, AndroidUtilities
from ui.settings import Custom, Divider, Header, Text

__id__ = "chatwall_engine"
__name__ = "ChatWallEngine"
__description__ = "Общее нативное графическое ядро GLES для других плагинов"
__author__ = "@DeathSpank17"
__version__ = "0.27.0-build1-separate-engine-plugin"
__min_version__ = "13.1.1"
__category__ = "libraries"

DEX_BEGIN = "# === CHATWALL DEX BEGIN ==="
DEX_END = "# === CHATWALL DEX END ==="
NATIVE_BEGIN = "# === CHATWALL NATIVE BEGIN ==="
NATIVE_END = "# === CHATWALL NATIVE END ==="

_JC = {}
_ACTIVE_INSTANCE = None


def _J(name):
    value = _JC.get(name)
    if value is None:
        value = jclass(name)
        _JC[name] = value
    return value


def _read_payload(begin_marker, end_marker):
    source_path = globals().get("__file__")
    if not source_path:
        return None
    try:
        collecting = False
        completed = False
        encoded = bytearray()
        with open(source_path, "r", encoding="utf-8") as source_file:
            for line in source_file:
                stripped = line.strip()
                if not collecting:
                    collecting = stripped == begin_marker
                    continue
                if stripped == end_marker:
                    completed = True
                    break
                if stripped.startswith("#"):
                    encoded.extend(base64.b64decode(stripped[1:].strip()))
        if not completed or not encoded:
            return None
        return lzma.decompress(bytes(encoded))
    except Exception:
        return None


class ChatWallEnginePlugin(BasePlugin):
    def __init__(self):
        super().__init__()
        self.ctx = None
        self._chatwall_core_loader = None
        self._chatwall_core_class = None
        self._chatwall_video_class = None
        self._chatwall_core_ready = False
        self._native_core_ready = False
        self._native_core_version = None
        self._native_status = "Нативное ядро не загружено"
        self._native_api = {}

    def log(self, message):
        try:
            super().log(str(message))
        except Exception:
            pass

    def _native_extract_library(self, archive_data):
        supported = [str(abi) for abi in jclass("android.os.Build").SUPPORTED_ABIS]
        with zipfile.ZipFile(io.BytesIO(archive_data), "r") as archive:
            names = set(archive.namelist())
            selected = next(("lib/" + abi + "/libwlc_graphics.so" for abi in supported
                             if "lib/" + abi + "/libwlc_graphics.so" in names), None)
            if selected is None:
                raise RuntimeError("No native library for supported ABIs: " + repr(supported))
            binary = archive.read(selected)
        directory = os.path.join(str(self.ctx.getFilesDir().getAbsolutePath()), "chatwall_engine_native")
        os.makedirs(directory, exist_ok=True)
        target = os.path.join(directory, "libwlc_graphics.so")
        tmp = target + ".tmp"
        with open(tmp, "wb") as f:
            f.write(binary)
        os.replace(tmp, target)
        if os.path.getsize(target) != len(binary):
            raise RuntimeError("Native library extraction size mismatch")
        self.log("ChatWallEngine native library extracted: " + target + " (" + str(len(binary)) + " bytes; ABI=" + selected.split("/")[1] + ")")
        return target

    def _chatwall_core_load(self):
        """Load the current ChatWallCore DEX and GLES backend; retain VideoEngine compatibility."""
        self._native_status = "Загружаю нативное ядро…"
        self._native_core_version = None
        try:
            raw = _read_payload(DEX_BEGIN, DEX_END)
            if not raw or len(raw) < 100 or raw[:8] != b"dex\n035\0":
                raise RuntimeError("Embedded ChatWallCore DEX is missing or invalid")
            dex_dir = self.ctx.getDir("chatwall_engine_dex", 0).getAbsolutePath()
            opt_dir = self.ctx.getDir("chatwall_engine_opt", 0).getAbsolutePath()
            os.makedirs(dex_dir, exist_ok=True)
            dex_path = os.path.join(dex_dir, "ChatWallCore.dex")
            dex_matches = False
            if os.path.isfile(dex_path) and os.path.getsize(dex_path) == len(raw):
                with open(dex_path, "rb") as existing_dex:
                    dex_matches = hashlib.sha256(existing_dex.read()).digest() == hashlib.sha256(raw).digest()
            if not dex_matches:
                tmp = dex_path + ".tmp"
                with open(tmp, "wb") as f:
                    f.write(raw)
                os.replace(tmp, dex_path)
            try:
                os.chmod(dex_path, 0o444)
            except Exception:
                pass
            loader = _J("dalvik.system.DexClassLoader")(dex_path, opt_dir, None, self.ctx.getClassLoader())
            core = loader.loadClass("com.chatwallcore.ChatWallCore")
            Object = _J("java.lang.Object")
            String = _J("java.lang.String")
            Integer = _J("java.lang.Integer")
            Long = _J("java.lang.Long")
            Float = _J("java.lang.Float")
            Double = _J("java.lang.Double")
            init = core.getDeclaredMethod("initialize")
            init.setAccessible(True)
            init.invoke(None)

            video_api = {
                "create": core.getDeclaredMethod("createVideoEngine"),
                "createSession": core.getDeclaredMethod("videoCreateSession", Integer.TYPE, String, Object, Object, Object, Object, Double.TYPE),
                "start": core.getDeclaredMethod("videoStart", Integer.TYPE),
                "onPrepared": core.getDeclaredMethod("videoOnPrepared", Integer.TYPE, Integer.TYPE, Integer.TYPE),
                "markError": core.getDeclaredMethod("videoMarkError", Integer.TYPE),
                "release": core.getDeclaredMethod("videoRelease", Integer.TYPE),
                "pause": core.getDeclaredMethod("videoPause", Integer.TYPE),
                "resume": core.getDeclaredMethod("videoResume", Integer.TYPE),
                "destroy": core.getDeclaredMethod("videoDestroy", Integer.TYPE),
            }
            for method in video_api.values():
                method.setAccessible(True)
            self._chatwall_core_loader = loader
            self._chatwall_core_class = core
            self._chatwall_video_class = video_api

            native_api = {
                "create_renderer": core.getDeclaredMethod("createNativeRenderer"),
                "available": core.getDeclaredMethod("nativeGraphicsAvailable"),
                "load_library": core.getDeclaredMethod("nativeGraphicsLoadFromPath", String),
                "version": core.getDeclaredMethod("nativeGraphicsVersion"),
                "last_error": core.getDeclaredMethod("nativeGraphicsLastError"),
                "attach_surface": core.getDeclaredMethod("nativeAttachSurface", Integer.TYPE, Object),
                "create_texture": core.getDeclaredMethod("nativeCreateTexture", Integer.TYPE),
                "upload_bitmap": core.getDeclaredMethod("nativeUploadBitmapTexture", Integer.TYPE, Long.TYPE, Object),
                "upload_texture": core.getDeclaredMethod("nativeUploadTexture", Integer.TYPE, Long.TYPE, _J("java.nio.ByteBuffer"), Integer.TYPE, Integer.TYPE),
                "blur_texture": core.getDeclaredMethod("nativeBlurTexture", Integer.TYPE, Long.TYPE, Integer.TYPE),
                "frame_begin": core.getDeclaredMethod("nativeFrameBegin", Integer.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE),
                "draw_fit": core.getDeclaredMethod("nativeDrawTextureRegionFit", Integer.TYPE, Long.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Integer.TYPE),
                "frame_end": core.getDeclaredMethod("nativeFrameEnd", Integer.TYPE),
                "detach_surface": core.getDeclaredMethod("nativeDetachSurface", Integer.TYPE),
                "destroy_renderer": core.getDeclaredMethod("nativeDestroyRenderer", Integer.TYPE),
            }
            for method in native_api.values():
                method.setAccessible(True)
            if not bool(native_api["available"].invoke(None)):
                archive_data = _read_payload(NATIVE_BEGIN, NATIVE_END)
                if not archive_data:
                    raise RuntimeError("Embedded native ABI bundle is missing")
                library_path = self._native_extract_library(archive_data)
                loaded = bool(native_api["load_library"].invoke(None, String(library_path)))
                if not loaded:
                    raise RuntimeError("System.load failed: " + str(native_api["last_error"].invoke(None)))
            version = str(native_api["version"].invoke(None))
            self._native_api = native_api
            self._native_core_ready = True
            self._chatwall_core_ready = True
            self._native_core_version = version
            self._native_status = "Нативное ядро загружено"
            self.log("Нативное ядро загружено: ChatWallCore GLES " + version + "; DEX и VideoEngine bridge доступны")
        except Exception as e:
            self._chatwall_core_ready = False
            self._native_core_ready = False
            self._native_core_version = None
            self._native_status = "Нативное ядро недоступно"
            self._native_api = {}
            self.log("Не удалось загрузить графическое ядро ChatWallEngine: " + str(e))

    def get_runtime_api(self):
        if not self._native_core_ready:
            return None
        return {
            "api_version": 1,
            "version": self._native_core_version,
            "native_api": self._native_api,
            "video_api": self._chatwall_video_class,
            "core_class": self._chatwall_core_class,
            "class_loader": self._chatwall_core_loader,
        }

    def on_plugin_load(self):
        global _ACTIVE_INSTANCE
        self.ctx = ApplicationLoader.applicationContext
        _ACTIVE_INSTANCE = self
        module = sys.modules.get("chatwall_engine")
        if module is not None:
            module._ACTIVE_INSTANCE = self
        self._chatwall_core_load()

    def on_plugin_unload(self):
        global _ACTIVE_INSTANCE
        if _ACTIVE_INSTANCE is self:
            _ACTIVE_INSTANCE = None
        module = sys.modules.get("chatwall_engine")
        if module is not None and getattr(module, "_ACTIVE_INSTANCE", None) is self:
            module._ACTIVE_INSTANCE = None
        self._native_status = "Нативное ядро отключено"
        self._native_core_ready = False
        self._chatwall_core_ready = False

    def _create_usage_note(self):
        # A plain, non-clickable Android TextView keeps the explanation visually
        # secondary instead of rendering it as an inactive settings row.
        note = TextView(self.ctx)
        note.setText(
            "ChatWallEngine — отдельный графический движок. Другие плагины "
            "подключаются к нему через общий API; например, ChatLiveWallpapers "
            "использует его для аппаратной отрисовки PNG/JPEG и GPU-эффектов. "
            "Устанавливай и включай ядро отдельно, а обновляй независимо от "
            "плагинов-потребителей. Не отключай ядро, пока работают плагины, "
            "которые от него зависят."
        )
        note.setTextSize(12)
        note.setTextColor(0xFF888888)
        note.setPadding(
            AndroidUtilities.dp(16), AndroidUtilities.dp(6),
            AndroidUtilities.dp(16), AndroidUtilities.dp(10)
        )
        note.setGravity(3)
        note.setSingleLine(False)
        note.setLayoutParams(
            jclass("android.widget.LinearLayout$LayoutParams")(-1, -2)
        )
        return Custom(view=note)

    def create_settings(self):
        return [
            Header(text="Состояние ядра"),
            Text(
                text=self._native_status,
                subtext=("ChatWallCore GLES " + self._native_core_version)
                if self._native_core_version else
                "Нативный модуль не загружен. Проверь ABI устройства и журнал плагина."
            ),
            Divider(),
            Header(text="О плагине"),
            self._create_usage_note(),
        ]
