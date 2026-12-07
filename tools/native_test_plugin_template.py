# -*- coding: utf-8 -*-
import base64
import io
import lzma
import os
import threading
import traceback
import zipfile

from android.content import ClipData
from android.graphics import Bitmap
from android.os import Build
from android.util import Log
from android.view import SurfaceHolder, SurfaceView, View
from android.widget import Button, LinearLayout, ScrollView, TextView
from base_plugin import BasePlugin
from client_utils import get_last_fragment
from dalvik.system import InMemoryDexClassLoader
from java import dynamic_proxy
from java.lang import Class, Float, Integer, String
from java.nio import ByteBuffer
from org.telegram.messenger import ApplicationLoader
from org.telegram.ui.ActionBar import AlertDialog
from ui.settings import Header, Text

__id__ = "chatwall_native_test"
__name__ = "ChatWall Native Test"
__description__ = "ChatWall Native 0.6.0: Bitmap texture reuse/update diagnostic"
__author__ = "@DeathSpank17"
__version__ = "0.6.0"
__min_version__ = "13.2.2"

LOG_TAG = __id__
DEX_BEGIN = "# === CHATWALL DEX BEGIN ==="
DEX_END = "# === CHATWALL DEX END ==="
NATIVE_BEGIN = "# === CHATWALL NATIVE BEGIN ==="
NATIVE_END = "# === CHATWALL NATIVE END ==="

OBJECT_CLASS = Class.forName(String("java.lang.Object"))
STRING_CLASS = String.getClass()
INT_CLASS = Integer.TYPE
FLOAT_CLASS = Float.TYPE


def _read_payload(begin_marker, end_marker):
    source_path = globals().get("__file__")
    if not source_path:
        return None
    try:
        with open(source_path, "r", encoding="utf-8") as source_file:
            lines = source_file.readlines()
        collecting = False
        completed = False
        encoded = bytearray()
        for line in lines:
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


class ChatWallNativeTestPlugin(BasePlugin):
    def __init__(self):
        super().__init__()
        self._lock = threading.RLock()
        self._status = "Загружаю native core…"
        self._core_loaded = False
        self._core_class = None
        self._dex_loader = None
        self._supported_abis = []
        self._selected_abi = "unknown"
        self._renderer_id = 0
        self._surface_generation = 0
        self._cleanup_thread = None
        self._surface_view = None
        self._surface_callback = None
        self._dialog = None
        self._unloading = False
        self._log_lines = []
        self._log_view = None
        self._log_scroll = None

    def log(self, message):
        text = str(message)
        try:
            super().log(text)
        except Exception:
            pass
        try:
            Log.i(String(LOG_TAG), String(text))
        except Exception:
            pass
        try:
            with self._lock:
                self._log_lines.append(text)
                if len(self._log_lines) > 160:
                    self._log_lines = self._log_lines[-160:]
            self._refresh_log_view()
        except Exception:
            pass

    def _refresh_log_view(self):
        log_view = self._log_view
        if log_view is None:
            return
        content = "\n".join(self._log_lines)

        def update():
            try:
                if self._log_view is not None:
                    self._log_view.setText(String(content))
                    if self._log_scroll is not None:
                        self._log_scroll.post(lambda: self._log_scroll.fullScroll(130))
            except Exception:
                pass

        try:
            from android_utils import run_on_ui_thread
            run_on_ui_thread(update)
        except Exception:
            pass

    def log_exception(self, message, exception):
        self.log(message + ": " + str(exception))
        self.log(traceback.format_exc())

    def _call(self, name, args=(), types=()):
        if self._core_class is None:
            raise RuntimeError("ChatWallCore DEX is not loaded")
        method = self._core_class.getDeclaredMethod(String(name), *types)
        return method.invoke(None, *args)

    def _load_engine(self):
        try:
            self.log("Plugin build: 0.6.0-build1 | texture-reuse-update | Bitmap colors: cyan/navy → amber/purple")
            dex_data = _read_payload(DEX_BEGIN, DEX_END)
            if not dex_data:
                raise RuntimeError("Embedded ChatWallCore DEX is missing")
            context = ApplicationLoader.applicationContext
            self._dex_loader = InMemoryDexClassLoader(
                ByteBuffer.wrap(dex_data), context.getClassLoader()
            )
            self._core_class = self._dex_loader.loadClass(
                String("com.chatwallcore.ChatWallCore")
            )

            available = bool(self._call("nativeGraphicsAvailable"))
            if not available:
                native_data = _read_payload(NATIVE_BEGIN, NATIVE_END)
                if not native_data:
                    raise RuntimeError("Embedded native ABI bundle is missing")
                library_path = self._extract_native_library(native_data, context)
                loaded = bool(self._call(
                    "nativeGraphicsLoadFromPath",
                    (String(library_path),),
                    (STRING_CLASS,),
                ))
                if not loaded:
                    linker_error = str(self._call("nativeGraphicsLoadError"))
                    raise RuntimeError(
                        "System.load() rejected libwlc_graphics.so: " + linker_error
                        + " | path=" + library_path
                        + " | selected_abi=" + self._selected_abi
                        + " | supported_abis=" + repr(self._supported_abis)
                    )

            version = str(self._call("nativeGraphicsVersion"))
            self._core_loaded = True
            self._status = "Native core " + version + " загружен. Можно запускать EGL-тест."
            self.log(self._status)
        except Exception as exception:
            self._core_loaded = False
            self._status = "Ошибка загрузки native core: " + str(exception)
            self.log_exception("Native bootstrap failed", exception)

    def _extract_native_library(self, archive_data, context):
        supported = []
        try:
            supported = [str(abi) for abi in Build.SUPPORTED_ABIS]
        except Exception:
            pass
        if not supported:
            machine = os.uname().machine.lower()
            if "aarch64" in machine or "arm64" in machine:
                supported = ["arm64-v8a"]
            elif "arm" in machine:
                supported = ["armeabi-v7a"]
            elif "x86_64" in machine or "amd64" in machine:
                supported = ["x86_64"]

        self._supported_abis = list(supported)
        with zipfile.ZipFile(io.BytesIO(archive_data), "r") as archive:
            selected = None
            for abi in supported:
                candidate = "lib/" + abi + "/libwlc_graphics.so"
                if candidate in archive.namelist():
                    selected = candidate
                    break
            if selected is None:
                raise RuntimeError("No native library for device ABIs: " + repr(supported))
            binary = archive.read(selected)
        self._selected_abi = selected.split("/")[1]

        directory = os.path.join(
            str(context.getFilesDir().getAbsolutePath()), "chatwall_native_test"
        )
        if not os.path.isdir(directory):
            os.makedirs(directory)
        target = os.path.join(directory, "libwlc_graphics.so")
        with open(target, "wb") as library_file:
            library_file.write(binary)
        if not os.path.isfile(target) or os.path.getsize(target) != len(binary):
            raise RuntimeError(
                "Native library extraction verification failed: expected "
                + str(len(binary)) + " bytes"
            )
        self.log(
            "Native library extracted: " + target
            + " (" + str(len(binary)) + " bytes; ABI=" + selected.split("/")[1] + ")"
        )
        return target

    def create_settings(self):
        return [
            Header(text="ChatWall native diagnostics"),
            Text(
                text=self._status,
                icon="msg_info",
                on_click=lambda _: self._refresh_status(),
            ),
            Text(
                text="Запустить EGL Surface test",
                icon="msg_settings",
                on_click=lambda _: self._open_surface_test(),
            ),
            Text(
                text="Скопировать диагностические логи",
                icon="msg_copy",
                on_click=lambda _: self._copy_logs(ApplicationLoader.applicationContext),
            ),
        ]

    def _refresh_status(self):
        self.log(self._status)
        try:
            from ui.bulletin import BulletinHelper
            if self._core_loaded:
                BulletinHelper.show_success(self._status)
            else:
                BulletinHelper.show_error(self._status)
        except Exception:
            pass

    def _open_surface_test(self):
        self.log("UI: нажата кнопка запуска EGL Surface test.")
        if not self._core_loaded or self._core_class is None:
            self.log("UI: запуск отменён — native core ещё не загружен или загрузка завершилась ошибкой.")
            self._refresh_status()
            return

        def show_dialog():
            try:
                fragment = get_last_fragment()
                if fragment is None:
                    raise RuntimeError("No active fragment to host SurfaceView")
                context = fragment.getContext()
                view = SurfaceView(context)
                height = int(220 * context.getResources().getDisplayMetrics().density)
                view.setLayoutParams(LinearLayout.LayoutParams(-1, height))
                plugin = self
                root = LinearLayout(context)
                root.setOrientation(1)
                root.setPadding(0, 0, 0, 0)
                root.addView(view)

                log_scroll = ScrollView(context)
                log_height = int(180 * context.getResources().getDisplayMetrics().density)
                log_scroll.setLayoutParams(LinearLayout.LayoutParams(-1, log_height))
                log_text = TextView(context)
                log_text.setTextSize(12)
                log_text.setTextIsSelectable(True)
                log_text.setPadding(
                    int(12 * context.getResources().getDisplayMetrics().density),
                    int(8 * context.getResources().getDisplayMetrics().density),
                    int(12 * context.getResources().getDisplayMetrics().density),
                    int(8 * context.getResources().getDisplayMetrics().density),
                )
                log_scroll.addView(log_text)
                root.addView(log_scroll)

                copy_button = Button(context)
                copy_button.setText(String("Скопировать логи"))
                copy_button.setAllCaps(False)
                copy_button.setLayoutParams(LinearLayout.LayoutParams(-1, -2))

                class CopyLogsClickListener(dynamic_proxy(View.OnClickListener)):
                    def onClick(self, clicked_view):
                        plugin._copy_logs(context)

                copy_listener = CopyLogsClickListener()
                copy_button.setOnClickListener(copy_listener)
                root.addView(copy_button)
                self._copy_logs_listener = copy_listener

                self._log_view = log_text
                self._log_scroll = log_scroll
                self._log_view.setText(String("Ожидание событий Surface…"))

                class HolderCallback(dynamic_proxy(SurfaceHolder.Callback)):
                    def surfaceCreated(self, holder):
                        plugin._surface_created(holder.getSurface())

                    def surfaceChanged(self, holder, fmt, width, height):
                        plugin.log(
                            "Surface: surfaceChanged "
                            + str(width) + "x" + str(height)
                            + " format=" + str(fmt)
                        )

                    def surfaceDestroyed(self, holder):
                        plugin._surface_destroyed()

                callback = HolderCallback()
                view.getHolder().addCallback(callback)
                dialog = (
                    AlertDialog.Builder(context)
                    .setTitle(String("ChatWall EGL test"))
                    .setView(root)
                    .setPositiveButton(String("Закрыть"), None)
                    .create()
                )
                self._surface_view = view
                self._surface_callback = callback
                self._dialog = dialog
                self.log("Диагностическое окно открыто; лог ниже обновляется в реальном времени.")
                self._refresh_log_view()
                dialog.show()
            except Exception as exception:
                self._status = "Не удалось открыть SurfaceView: " + str(exception)
                self.log_exception("Surface test UI failed", exception)

        from android_utils import run_on_ui_thread
        run_on_ui_thread(show_dialog)

    def _copy_logs(self, context):
        try:
            with self._lock:
                content = "\n".join(self._log_lines)
            if not content:
                content = "ChatWall Native Test: лог пуст."
            clipboard = context.getSystemService(String("clipboard"))
            clipboard.setPrimaryClip(
                ClipData.newPlainText(
                    String("ChatWall Native Test logs"),
                    String(content),
                )
            )
            self.log("Логи скопированы в буфер обмена (" + str(len(content)) + " символов).")
            try:
                from ui.bulletin import BulletinHelper
                BulletinHelper.show_success("Логи скопированы")
            except Exception:
                pass
        except Exception as exception:
            self.log_exception("Не удалось скопировать логи", exception)

    def _surface_created(self, surface):
        self.log("Surface: surfaceCreated")
        with self._lock:
            if self._unloading:
                self.log("Surface: создание пропущено — плагин выгружается.")
                return
            self._surface_generation += 1
            generation = self._surface_generation

        def attach_and_render():
            renderer_id = 0
            try:
                # Snapshot cleanup under the same lock used by Surface teardown.
                # This prevents a new Surface callback from missing a just-created cleanup worker.
                with self._lock:
                    previous_cleanup = self._cleanup_thread
                if previous_cleanup is not None and previous_cleanup.is_alive():
                    self.log("Lifecycle: жду завершения предыдущего EGL cleanup.")
                    previous_cleanup.join()

                with self._lock:
                    if self._unloading or generation != self._surface_generation:
                        self.log("Lifecycle: устаревший Surface callback пропущен.")
                        return
                    renderer_id = int(self._call("createNativeRenderer"))
                    if renderer_id <= 0:
                        raise RuntimeError("ChatWallCore не создал renderer")
                    self._renderer_id = renderer_id

                future = self._call(
                    "nativeAttachSurface",
                    (Integer(renderer_id), surface),
                    (INT_CLASS, OBJECT_CLASS),
                )
                self.log("Renderer создан; отправляю Surface в EGL.")
                session_id = int(future.get())
                self.log("EGL attach вернул session id: " + str(session_id))
                if session_id <= 0:
                    native_error = str(self._call("nativeGraphicsLastError"))
                    raise RuntimeError("EGL Surface attach failed: " + native_error)

                with self._lock:
                    if (self._renderer_id != renderer_id or self._unloading
                            or generation != self._surface_generation):
                        self.log("Lifecycle: Surface сменился во время attach; кадр не отправляю.")
                        return
                    frame = self._call(
                        "nativeRenderTestBuffer",
                        (Integer(renderer_id),),
                        (INT_CLASS,),
                    )
                self.log("Java direct ByteBuffer с RGBA8 отправлен через JNI в OpenGL ES; проверяю upload, shader и quad.")
                if not bool(frame.get()):
                    native_error = str(self._call("nativeGraphicsLastError"))
                    raise RuntimeError("OpenGL ES ByteBuffer frame failed: " + native_error)
                self.log("Успех: Java ByteBuffer -> JNI -> OpenGL ES.")

                bitmap = Bitmap.createBitmap(256, 256, Bitmap.Config.ARGB_8888)
                try:
                    self._call(
                        "nativePrepareTestBitmap",
                        (bitmap, Integer(0)),
                        (OBJECT_CLASS, INT_CLASS),
                    )
                    bitmap_future = self._call(
                        "nativeRenderBitmap",
                        (Integer(renderer_id), bitmap),
                        (INT_CLASS, OBJECT_CLASS),
                    )
                    self.log("Bitmap upload 1: ARGB_8888 → RGBA8; создаю GPU texture 256x256.")
                    if not bool(bitmap_future.get()):
                        native_error = str(self._call("nativeGraphicsLastError"))
                        raise RuntimeError("Android Bitmap allocation upload failed: " + native_error)
                    self.log("Успех: Bitmap upload 1; texture storage allocated.")

                    self._call(
                        "nativePrepareTestBitmap",
                        (bitmap, Integer(1)),
                        (OBJECT_CLASS, INT_CLASS),
                    )
                    update_future = self._call(
                        "nativeRenderBitmap",
                        (Integer(renderer_id), bitmap),
                        (INT_CLASS, OBJECT_CLASS),
                    )
                    self.log("Bitmap upload 2: те же 256x256, новые пиксели; проверяю обновление существующей GPU texture.")
                    if not bool(update_future.get()):
                        native_error = str(self._call("nativeGraphicsLastError"))
                        raise RuntimeError("Android Bitmap texture update failed: " + native_error)

                    stats_future = self._call(
                        "nativeTextureStats",
                        (Integer(renderer_id),),
                        (INT_CLASS,),
                    )
                    stats = str(stats_future.get())
                    self.log("GPU texture stats: " + stats)
                    if "allocations=2" not in stats or "updates=1" not in stats or "size=256x256" not in stats:
                        raise RuntimeError("Texture reuse counters mismatch; expected allocations=2 updates=1 size=256x256, got: " + stats)
                    self._status = (
                        "Успех: Bitmap upload + повторное использование GPU texture; "
                        "allocations=2, updates=1."
                    )
                    self.log(self._status)
                finally:
                    bitmap.recycle()
            except Exception as exception:
                self._status = "EGL test failed: " + str(exception)
                self.log_exception("Surface attach/render failed", exception)
                self._destroy_renderer_async(renderer_id)

        threading.Thread(
            target=attach_and_render,
            name="chatwall-native-surface-test",
            daemon=True,
        ).start()

    def _surface_destroyed(self):
        self.log("Surface: surfaceDestroyed; освобождаю EGL.")
        with self._lock:
            self._surface_generation += 1
        self._destroy_renderer_async()

    def _destroy_renderer_async(self, expected_renderer_id=None):
        with self._lock:
            renderer_id = self._renderer_id
            if expected_renderer_id is not None and renderer_id != expected_renderer_id:
                return
            self._renderer_id = 0
        if not renderer_id or self._core_class is None:
            return
        self.log("Renderer cleanup запрошен: " + str(renderer_id))

        def detach():
            try:
                future = self._call(
                    "nativeDetachSurface",
                    (Integer(renderer_id),),
                    (INT_CLASS,),
                )
                detached = bool(future.get())
                if detached:
                    self.log("Renderer cleanup: EGL detach подтверждён native API.")
                else:
                    native_error = str(self._call("nativeGraphicsLastError"))
                    self.log(
                        "Renderer cleanup WARNING: EGL detach вернул false: "
                        + native_error
                    )
            except Exception as exception:
                self.log_exception("Surface detach failed", exception)
            try:
                self._call(
                    "nativeDestroyRenderer",
                    (Integer(renderer_id),),
                    (INT_CLASS,),
                )
                self.log("Renderer cleanup: renderer закрыт; проверяю число EGL-сессий.")
                remaining = -1
                for attempt in range(10):
                    remaining = int(self._call("nativeGraphicsActiveSessionCount"))
                    if remaining == 0:
                        self.log("Native diagnostics: активных EGL-сессий: 0 — утечек не обнаружено.")
                        break
                    threading.Event().wait(0.05)
                if remaining > 0:
                    self.log(
                        "Native diagnostics WARNING: после cleanup осталось EGL-сессий: "
                        + str(remaining)
                    )
                elif remaining < 0:
                    self.log("Native diagnostics WARNING: не удалось получить число EGL-сессий.")
            except Exception as exception:
                self.log_exception("Renderer destroy failed", exception)

        cleanup = threading.Thread(
            target=detach,
            name="chatwall-native-surface-cleanup",
            daemon=True,
        )
        with self._lock:
            self._cleanup_thread = cleanup
        cleanup.start()

    def on_plugin_load(self):
        self._unloading = False
        thread = threading.Thread(
            target=self._load_engine,
            name="chatwall-native-bootstrap",
            daemon=True,
        )
        thread.start()
        return thread

    def on_plugin_unload(self):
        self._unloading = True
        self._core_loaded = False
        self._destroy_renderer_async()
        dialog = self._dialog
        self._dialog = None
        if dialog is not None:
            try:
                dialog.dismiss()
            except Exception:
                pass
