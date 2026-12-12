# -*- coding: utf-8 -*-
"""Minimal independent ChatWallEngine Runtime API consumer for device isolation tests."""
import datetime
import queue
import sys
import threading
import time
import traceback

from android_utils import run_on_ui_thread
from base_plugin import BasePlugin
from java import dynamic_proxy, jclass
from java.lang import Float, Integer, Long, String
from org.telegram.messenger import ApplicationLoader
from ui.settings import Divider, Header, Text


__id__ = "chatwall_test_consumer"
__name__ = "ChatWall Test Consumer"
__description__ = "Изолированный тестовый потребитель публичного ChatWallEngine Runtime API"
__author__ = "@DeathSpank17"
__version__ = "0.1.0-multi-consumer-build1"
__build_marker__ = "20261212-test-consumer-multisession-001"
__min_version__ = "13.2.2"
__category__ = "libraries"
__icon__ = "ChatWallCorePlugins/0"


_JC = {}


def _J(name):
    value = _JC.get(name)
    if value is None:
        value = jclass(name)
        _JC[name] = value
    return value


_TextureListener = _J("android.view.TextureView$SurfaceTextureListener")
_ClickListener = _J("android.view.View$OnClickListener")
_DismissListener = _J("android.content.DialogInterface$OnDismissListener")


class _TextureCallbacks(dynamic_proxy(_TextureListener)):
    def __init__(self, session):
        super().__init__()
        self.session = session

    def onSurfaceTextureAvailable(self, surface_texture, width, height):
        self.session.on_surface_available(surface_texture, width, height)

    def onSurfaceTextureSizeChanged(self, surface_texture, width, height):
        self.session.on_surface_size_changed(width, height)

    def onSurfaceTextureDestroyed(self, surface_texture):
        return self.session.on_surface_destroyed(surface_texture)

    def onSurfaceTextureUpdated(self, surface_texture):
        pass


class _ButtonClick(dynamic_proxy(_ClickListener)):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def onClick(self, view):
        self.callback()


class _DialogDismiss(dynamic_proxy(_DismissListener)):
    def __init__(self, session):
        super().__init__()
        self.session = session

    def onDismiss(self, dialog):
        self.session.close()


class ConsumerSession(object):
    """Owns only this plugin's Engine renderer, Surface and test workload."""

    FRAME_COUNT = 120
    FRAME_INTERVAL_SECONDS = 0.25
    SESSION_READY = 0

    def __init__(self, plugin, runtime_api, dialog):
        self.plugin = plugin
        self.api = runtime_api["native_api"]
        self.native_core_version = str(runtime_api.get("version", "unknown"))
        self.dialog = dialog
        self.renderer_id = int(self.api["create_renderer"].invoke(None))
        if self.renderer_id <= 0:
            raise RuntimeError("ChatWallEngine did not create an independent renderer")
        self.session_id = 0
        self.texture_id = 0
        self.bitmap = None
        self.texture_delete_confirmed = True
        self.surface = None
        self.surface_texture = None
        self.texture_view = None
        self.status_view = None
        self.closed = False
        self.test_running = False
        self.cancel_test = threading.Event()
        self.lock = threading.RLock()
        self.operations = queue.Queue()
        self.shutdown_complete = threading.Event()
        self.surface_detach_confirmed = threading.Event()
        self.surface_detach_confirmed.set()
        self.worker = threading.Thread(
            target=self._worker_loop, name="ChatWallTestConsumer", daemon=True)
        self.worker.start()
        self.texture_callbacks = _TextureCallbacks(self)
        self.dismiss_callback = _DialogDismiss(self)
        self.click_callbacks = []
        self.log("Renderer created; renderer_id=%d; Native Core=%s" %
                 (self.renderer_id, self.native_core_version))

    def log(self, message):
        self.plugin.log("[TestConsumer] " + str(message))

    def log_exception(self, label, error):
        self.log("ERROR: " + str(label) + ": " + str(error))
        details = traceback.format_exc()
        if details and details.strip() != "NoneType: None":
            for line in details.rstrip().splitlines():
                self.log("TRACE: " + line)

    def set_status(self, message):
        value = str(message)

        def update():
            try:
                if self.status_view is not None:
                    self.status_view.setText(String(value))
            except Exception:
                pass

        try:
            run_on_ui_thread(update)
        except Exception:
            pass

    def enqueue(self, function, *args):
        with self.lock:
            if not self.closed:
                self.operations.put((function, args))

    def _worker_loop(self):
        while True:
            item = self.operations.get()
            if item is None:
                return
            function, args = item
            try:
                function(*args)
            except Exception as error:
                self.log_exception("worker operation failed", error)
                self.set_status("Ошибка: " + str(error))
                with self.lock:
                    self.test_running = False

    def _invoke(self, name, *args):
        method = self.api.get(name)
        if method is None:
            raise RuntimeError("ChatWallEngine API method is missing: " + name)
        return method.invoke(None, *args)

    def _future(self, name, *args):
        future = self._invoke(name, *args)
        if future is None:
            raise RuntimeError("Engine returned no Future for " + name)
        return future.get()

    def on_surface_available(self, surface_texture, width, height):
        self.log("Surface available: %dx%d" % (int(width), int(height)))
        with self.lock:
            if not self.closed:
                # Mark detach unconfirmed before the queued attach can begin. A
                # destroy callback arriving immediately must wait behind it.
                self.surface_detach_confirmed.clear()
                self.operations.put((
                    self._attach_surface_worker,
                    (surface_texture, int(width), int(height)),
                ))

    def on_surface_size_changed(self, width, height):
        self.log("Surface resized: %dx%d" % (int(width), int(height)))

    def on_surface_destroyed(self, surface_texture):
        self.log("Surface destroyed callback")
        self.cancel_test.set()
        with self.lock:
            if not self.closed:
                self.operations.put((self._detach_surface_worker, ()))
        if self.surface_detach_confirmed.wait(5.0):
            self.surface_texture = None
            return True

        self.log("Surface detach timeout; retaining SurfaceTexture until detach is confirmed.")

        def release_after_detach():
            if self.surface_detach_confirmed.wait(15.0):
                time.sleep(0.1)
                try:
                    surface_texture.release()
                    self.log("Retained SurfaceTexture released after confirmed detach.")
                except Exception as error:
                    self.log("Retained SurfaceTexture release warning: " + str(error))
            else:
                self.log("Retained SurfaceTexture kept alive because Engine detach was not confirmed.")

        threading.Thread(
            target=release_after_detach,
            name="ChatWallTestSurfaceRelease",
            daemon=True,
        ).start()
        self.surface_texture = None
        return False

    def _attach_surface_worker(self, surface_texture, width, height):
        if self.closed:
            return
        if self.session_id > 0 or self.surface is not None:
            self._detach_surface_worker()
        Surface = _J("android.view.Surface")
        surface = Surface(surface_texture)
        try:
            attached = int(self._future(
                "attach_surface", Integer(self.renderer_id), surface))
            if attached <= 0:
                raise RuntimeError("Engine Surface attach failed")
            self.surface = surface
            self.surface_texture = surface_texture
            self.session_id = attached
            self.surface_detach_confirmed.clear()
            state = int(self._future("session_state", Integer(self.renderer_id)))
            if state != self.SESSION_READY:
                raise RuntimeError("New Engine session is not READY; state=%d" % state)
            self._create_texture_worker()
            self._render_frame(0)
            self.set_status("EGL session READY · renderer=%d · session=%d" %
                            (self.renderer_id, self.session_id))
            self.log("ATTACH PASS: renderer_id=%d session_id=%d state=READY" %
                     (self.renderer_id, self.session_id))
        except Exception:
            try:
                self._detach_surface_worker()
            except Exception as cleanup_error:
                self.log("Attach rollback warning: " + str(cleanup_error))
            if self.surface is None:
                try:
                    surface.release()
                except Exception:
                    pass
            raise

    def _make_test_bitmap(self):
        Bitmap = _J("android.graphics.Bitmap")
        Config = _J("android.graphics.Bitmap$Config")
        Canvas = _J("android.graphics.Canvas")
        Paint = _J("android.graphics.Paint")
        size = 128
        bitmap = Bitmap.createBitmap(size, size, Config.ARGB_8888)
        canvas = Canvas(bitmap)
        paint = Paint()
        tile = float(size) / 8.0
        for y in range(8):
            for x in range(8):
                red = 32 + ((x * 29 + y * 11) % 192)
                green = 32 + ((x * 13 + y * 37) % 192)
                blue = 32 + ((x * 47 + y * 7) % 192)
                paint.setARGB(255, red, green, blue)
                canvas.drawRect(float(x) * tile, float(y) * tile,
                                float(x + 1) * tile, float(y + 1) * tile, paint)
        return bitmap

    def _create_texture_worker(self):
        if self.bitmap is None:
            self.bitmap = self._make_test_bitmap()
        texture = int(self._future("create_texture", Integer(self.renderer_id)))
        if texture <= 0:
            raise RuntimeError("Engine did not allocate the consumer-owned texture")
        self.texture_id = texture
        self.texture_delete_confirmed = False
        uploaded = bool(self._future(
            "upload_bitmap", Integer(self.renderer_id), Long(texture), self.bitmap))
        if not uploaded:
            raise RuntimeError("Engine rejected the consumer-owned Bitmap upload")
        self.log("TEXTURE UPLOAD PASS: renderer_id=%d texture_id=%d size=128x128" %
                 (self.renderer_id, self.texture_id))

    def _delete_texture_worker(self):
        if self.texture_id <= 0:
            self.texture_delete_confirmed = True
            return
        texture = self.texture_id
        try:
            deleted = bool(self._future(
                "delete_texture", Integer(self.renderer_id), Long(texture)))
            self.texture_delete_confirmed = deleted
            self.log("Texture delete: " + ("PASS" if deleted else "NOT_CONFIRMED") +
                     " texture_id=" + str(texture))
        except Exception as error:
            self.texture_delete_confirmed = False
            self.log("Texture delete warning: " + str(error))
        finally:
            self.texture_id = 0

    def _render_frame(self, index):
        if self.session_id <= 0 or self.texture_id <= 0:
            raise RuntimeError("No active Engine session or owned texture")
        colors = (
            (0.08, 0.22, 0.42, 1.0),
            (0.30, 0.10, 0.24, 1.0),
            (0.08, 0.34, 0.18, 1.0),
        )
        red, green, blue, alpha = colors[int(index) % len(colors)]
        begun = bool(self._future(
            "frame_begin", Integer(self.renderer_id),
            Float(red), Float(green), Float(blue), Float(alpha)))
        if not begun:
            raise RuntimeError("Engine frame_begin failed")
        try:
            drawn = bool(self._future(
                "draw_fit", Integer(self.renderer_id), Long(self.texture_id),
                Float(0.08), Float(0.08), Float(0.84), Float(0.84),
                Float(0.0), Float(1.0), Integer(0)))
        finally:
            presented = bool(self._future("frame_end", Integer(self.renderer_id)))
        if not drawn:
            raise RuntimeError("Engine draw_fit failed for the consumer-owned texture")
        if not presented:
            raise RuntimeError("Engine frame_end/presentation failed")
        return True

    def start_isolation_test(self):
        with self.lock:
            if self.closed or self.test_running:
                return
            if self.session_id <= 0:
                self.set_status("Сначала дождись подключения Surface")
                return
            self.test_running = True
            self.cancel_test.clear()
            self.operations.put((self._run_isolation_test, ()))
        self.set_status("Изоляционный прогон запущен · 120 кадров")

    def stop_isolation_test(self):
        self.cancel_test.set()
        self.set_status("Останавливаю прогон после текущего кадра…")

    def _run_isolation_test(self):
        run_id = datetime.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
        started = time.monotonic()
        completed = 0
        failure = None
        cancelled = False
        try:
            initial_state = int(self._future("session_state", Integer(self.renderer_id)))
            if initial_state != self.SESSION_READY:
                raise RuntimeError("Initial session state is not READY: %d" % initial_state)
            for index in range(self.FRAME_COUNT):
                if self.cancel_test.is_set():
                    cancelled = True
                    break
                self._render_frame(index)
                completed += 1
                if completed % 20 == 0:
                    self.set_status("Изоляционный прогон · %d/%d кадров" %
                                    (completed, self.FRAME_COUNT))
                if index + 1 < self.FRAME_COUNT:
                    time.sleep(self.FRAME_INTERVAL_SECONDS)
            final_state = int(self._future("session_state", Integer(self.renderer_id)))
            if final_state != self.SESSION_READY:
                raise RuntimeError("Final session state is not READY: %d" % final_state)
            if cancelled:
                suite = "CANCELLED"
            elif completed == self.FRAME_COUNT:
                suite = "PASS"
            else:
                suite = "FAIL"
        except Exception as error:
            failure = str(error)
            suite = "FAIL"
            final_state = -1
            self.log_exception("isolation workload failed", error)
        elapsed = time.monotonic() - started
        self.log("QUICK SUMMARY")
        self.log("Plugin: " + __version__ + " | Build: " + __build_marker__)
        self.log("Run ID: " + run_id)
        self.log("Native Core: " + self.native_core_version + " | Runtime API: 1")
        self.log("Renderer ID: " + str(self.renderer_id) +
                 " | Session ID: " + str(self.session_id) +
                 " | Texture ID: " + str(self.texture_id))
        self.log("Suite: " + suite + " | Frames: %d/%d" %
                 (completed, self.FRAME_COUNT))
        self.log("Final session state: " + str(final_state))
        self.log("External consumer continuity: MANUAL")
        self.log("Elapsed: %.2fs" % elapsed)
        if failure:
            self.log("Failure: " + failure)
        with self.lock:
            self.test_running = False
        self.set_status("Изоляционный прогон " + suite +
                        " · %d/%d кадров" % (completed, self.FRAME_COUNT))

    def _detach_surface_worker(self):
        if self.session_id > 0:
            self._delete_texture_worker()
            detached = bool(self._future(
                "detach_surface", Integer(self.renderer_id)))
            if not detached:
                raise RuntimeError("Engine did not confirm Surface detach")
            self.session_id = 0
            self.surface_detach_confirmed.set()
            self.log("Surface detach: PASS")
        else:
            self.surface_detach_confirmed.set()
        if self.surface is not None:
            try:
                self.surface.release()
            except Exception:
                pass
            self.surface = None
        self.surface_texture = None

    def _shutdown_worker(self):
        try:
            self.cancel_test.set()
            try:
                self._detach_surface_worker()
            except Exception as error:
                self.log("Surface detach warning during shutdown: " + str(error))
            if self.bitmap is not None:
                try:
                    self.bitmap.recycle()
                except Exception:
                    pass
                self.bitmap = None
            if self.renderer_id > 0:
                renderer_id = self.renderer_id
                try:
                    self._invoke("destroy_renderer", Integer(renderer_id))
                    if self.surface_detach_confirmed.is_set():
                        self.log("CLEANUP PASS: Surface detach confirmed; destroy_renderer queued; renderer_id=%d" %
                                 renderer_id)
                    else:
                        self.log("CLEANUP WARNING: destroy_renderer queued, but Surface detach is unconfirmed; renderer_id=%d" %
                                 renderer_id)
                except Exception as error:
                    self.log("Renderer destroy warning: " + str(error))
                finally:
                    self.renderer_id = 0
        finally:
            self.shutdown_complete.set()

    def close(self, dismiss_dialog=False):
        with self.lock:
            if not self.closed:
                self.closed = True
                self.cancel_test.set()
                self.operations.put((self._shutdown_worker, ()))
                self.operations.put(None)
        if dismiss_dialog:
            try:
                run_on_ui_thread(self.dialog.dismiss)
            except Exception:
                pass
        if self.plugin.session is self:
            self.plugin.session = None


class ChatWallTestConsumerPlugin(BasePlugin):
    def __init__(self):
        super().__init__()
        self.ctx = None
        self.session = None

    def log(self, message):
        try:
            super().log(str(message))
        except Exception:
            pass

    def log_exception(self, message, error):
        self.log("ERROR: " + str(message) + ": " + str(error))
        details = traceback.format_exc()
        if details and details.strip() != "NoneType: None":
            for line in details.rstrip().splitlines():
                self.log("TRACE: " + line)

    def on_plugin_load(self):
        self.ctx = ApplicationLoader.applicationContext
        self.log("Loaded; no Engine payload is bundled in this plugin.")

    def _runtime_api(self):
        module = sys.modules.get("chatwall_engine")
        engine = getattr(module, "_ACTIVE_INSTANCE", None) if module is not None else None
        getter = getattr(engine, "get_runtime_api", None) if engine is not None else None
        runtime = getter() if callable(getter) else None
        if not isinstance(runtime, dict):
            raise RuntimeError("Сначала включи отдельный ChatWallEngine")
        if int(runtime.get("api_version", 0)) != 1:
            raise RuntimeError("Unsupported ChatWallEngine Runtime API version")
        api = runtime.get("native_api")
        required = (
            "create_renderer", "attach_surface", "session_state",
            "create_texture", "upload_bitmap", "draw_fit", "delete_texture",
            "frame_begin", "frame_end", "detach_surface", "destroy_renderer",
        )
        if not isinstance(api, dict):
            raise RuntimeError("ChatWallEngine native Runtime API is unavailable")
        missing = [name for name in required if name not in api]
        if missing:
            raise RuntimeError("ChatWallEngine API is missing: " + ", ".join(missing))
        if not runtime.get("version"):
            raise RuntimeError("Native Core did not report its version")
        return runtime

    def _activity(self):
        from client_utils import get_last_fragment
        fragment = get_last_fragment()
        activity = fragment.getParentActivity() if fragment is not None else None
        if activity is None:
            activity = _J("org.telegram.ui.LaunchActivity").instance
        if activity is None or activity.isFinishing():
            raise RuntimeError("Нет активной Activity ExteraGram для показа окна")
        try:
            if activity.isDestroyed():
                raise RuntimeError("Activity ExteraGram уже уничтожена")
        except AttributeError:
            pass
        return activity

    def open_test_consumer(self):
        if self.session is not None:
            try:
                if self.session.dialog.isShowing():
                    return
            except Exception:
                self.session.close()
                self.session = None
        session = None
        dialog = None
        try:
            runtime = self._runtime_api()
            activity = self._activity()
            Dialog = _J("android.app.Dialog")
            LinearLayout = _J("android.widget.LinearLayout")
            Button = _J("android.widget.Button")
            TextView = _J("android.widget.TextView")
            TextureView = _J("android.view.TextureView")
            LayoutParams = _J("android.widget.LinearLayout$LayoutParams")

            dialog = Dialog(activity)
            dialog.setTitle(String("ChatWall Test Consumer"))
            root = LinearLayout(activity)
            root.setOrientation(LinearLayout.VERTICAL)
            root.setPadding(16, 12, 16, 12)

            heading = TextView(activity)
            heading.setText(String("Независимая Engine-сессия"))
            heading.setTextSize(16)
            root.addView(heading, LayoutParams(-1, -2))

            instructions = TextView(activity)
            instructions.setText(String(
                "Оставь Shader Lab открытым с активным preview. "
                "Затем запусти прогон ниже: этот плагин создаст собственный Renderer и Surface."))
            instructions.setTextSize(12)
            root.addView(instructions, LayoutParams(-1, -2))

            session = ConsumerSession(self, runtime, dialog)
            session.status_view = TextView(activity)
            session.status_view.setTextSize(12)
            session.status_view.setText(String("Ожидание собственного GLES Surface…"))
            root.addView(session.status_view, LayoutParams(-1, -2))

            texture_view = TextureView(activity)
            session.texture_view = texture_view
            texture_view.setSurfaceTextureListener(session.texture_callbacks)
            density = float(activity.getResources().getDisplayMetrics().density)
            preview_height = int(240 * density + 0.5)
            root.addView(texture_view, LayoutParams(-1, preview_height))

            controls = LinearLayout(activity)
            controls.setOrientation(LinearLayout.HORIZONTAL)

            start_button = Button(activity)
            start_button.setText(String("120 кадров"))
            start_button.setAllCaps(False)
            start_callback = _ButtonClick(session.start_isolation_test)
            session.click_callbacks.append(start_callback)
            start_button.setOnClickListener(start_callback)
            controls.addView(start_button, LayoutParams(0, -2, 1.0))

            stop_button = Button(activity)
            stop_button.setText(String("Стоп"))
            stop_button.setAllCaps(False)
            stop_callback = _ButtonClick(session.stop_isolation_test)
            session.click_callbacks.append(stop_callback)
            stop_button.setOnClickListener(stop_callback)
            controls.addView(stop_button, LayoutParams(0, -2, 1.0))

            close_button = Button(activity)
            close_button.setText(String("Закрыть"))
            close_button.setAllCaps(False)
            close_callback = _ButtonClick(dialog.dismiss)
            session.click_callbacks.append(close_callback)
            close_button.setOnClickListener(close_callback)
            controls.addView(close_button, LayoutParams(0, -2, 1.0))

            root.addView(controls, LayoutParams(-1, -2))
            dialog.setContentView(root)
            dialog.setOnDismissListener(session.dismiss_callback)
            self.session = session
            dialog.show()
            try:
                dialog.getWindow().setLayout(-1, -2)
            except Exception:
                pass
            self.log("Opened test consumer; Native Core=" + str(runtime.get("version")))
        except Exception as error:
            self.log_exception("Unable to open test consumer", error)
            if session is not None:
                session.close()
            elif dialog is not None:
                try:
                    dialog.dismiss()
                except Exception:
                    pass

    def create_settings(self):
        return [
            Header(text="ChatWall Test Consumer"),
            Text(
                text="Открыть независимого Engine-потребителя",
                subtext="Тестовый Renderer/Surface через публичный Runtime API; без копии Engine.",
                on_click=lambda *args: self.open_test_consumer(),
            ),
            Divider(),
            Text(text="Версия " + __version__ + " · " + __build_marker__),
        ]

    def on_plugin_unload(self):
        session = self.session
        self.session = None
        if session is not None:
            session.close(dismiss_dialog=True)
        self.log("Unload requested; asynchronous owned-resource cleanup queued.")


__all__ = ["ChatWallTestConsumerPlugin"]
