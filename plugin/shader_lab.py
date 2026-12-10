# -*- coding: utf-8 -*-
"""Shader Lab — isolated visual consumer of the installed ChatWallEngine runtime API."""
import datetime
import queue
import sys
import threading
import traceback

from android_utils import run_on_ui_thread
from base_plugin import BasePlugin
from android.content import ClipData
from java import dynamic_proxy, jclass
from java.lang import Float, Integer, Long, String
from org.telegram.messenger import ApplicationLoader
from ui.settings import Divider, Header, Text


__id__ = "chatwall_shader_lab"
__name__ = "ChatWall Shader Lab"
__description__ = "Изолированная GPU-песочница для проверки шейдерного пайплайна ChatWallEngine"
__author__ = "@DeathSpank17"
__version__ = "0.2.2-color-adjust-sliders-build1"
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
_SeekBarListener = _J("android.widget.SeekBar$OnSeekBarChangeListener")


class _TextureCallbacks(dynamic_proxy(_TextureListener)):
    def __init__(self, session):
        super().__init__()
        self.session = session

    def onSurfaceTextureAvailable(self, surface_texture, width, height):
        self.session.on_surface_available(surface_texture, width, height)

    def onSurfaceTextureSizeChanged(self, surface_texture, width, height):
        self.session.on_surface_size_changed(width, height)

    def onSurfaceTextureDestroyed(self, surface_texture):
        return self.session.on_surface_destroyed()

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


class _SeekBarChange(dynamic_proxy(_SeekBarListener)):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def onProgressChanged(self, seek_bar, progress, from_user):
        if from_user:
            self.callback(int(progress))

    def onStartTrackingTouch(self, seek_bar):
        pass

    def onStopTrackingTouch(self, seek_bar):
        pass


class ShaderLabSession(object):
    """Owns only its UI, render worker, renderer handle, and test texture."""

    EFFECTS = ("normal", "tint", "grayscale", "red_alpha", "alpha_preview", "gaussian_blur", "effects_chain", "color_adjust")

    def __init__(self, plugin, runtime_api, dialog):
        self.plugin = plugin
        self.api = runtime_api["native_api"]
        self.dialog = dialog
        self.context = plugin.ctx
        self.renderer_id = int(self.api["create_renderer"].invoke(None))
        if self.renderer_id <= 0:
            raise RuntimeError("ChatWallEngine could not create a renderer")
        self.session_id = 0
        self.texture_id = 0
        self.blur_texture_id = 0
        self.blur_ready = False
        self.effects_output_target_id = 0
        self.color_adjust_target_id = 0
        self.color_adjust_preset = "neutral"
        self.color_adjust_values = {
            "brightness": 0.0,
            "contrast": 1.0,
            "saturation": 1.0,
        }
        self.color_adjust_revision = 0
        self.color_adjust_render_pending = False
        self.color_adjust_seekbars = {}
        self.color_adjust_value_labels = {}
        self.surface = None
        self.bitmap = None
        self.texture_view = None
        self.status_view = None
        self.effect = "normal"
        self.closed = False
        self.lock = threading.RLock()
        self.ops = queue.Queue()
        self.worker = threading.Thread(target=self._worker_loop, name="ShaderLabRender", daemon=True)
        self.worker.start()
        self.texture_callbacks = _TextureCallbacks(self)
        self.dismiss_callback = _DialogDismiss(self)
        self.click_callbacks = []
        self.seek_callbacks = []
        self.log("Session created; renderer_id=" + str(self.renderer_id))

    def log(self, message):
        self.plugin.log("[ShaderLab] " + str(message))

    def set_status(self, message):
        text = str(message)
        def update():
            try:
                if self.status_view is not None:
                    self.status_view.setText(String(text))
            except Exception:
                pass
        try:
            run_on_ui_thread(update)
        except Exception:
            pass

    def enqueue(self, function, *args):
        with self.lock:
            if not self.closed:
                self.ops.put((function, args))

    def _worker_loop(self):
        while True:
            item = self.ops.get()
            if item is None:
                return
            function, args = item
            try:
                function(*args)
            except Exception as error:
                self.log("ERROR: worker operation failed: " + str(error))
                self.plugin.log_exception("Worker traceback", error)
                self.set_status("Ошибка: " + str(error))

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

    def _make_test_bitmap(self):
        Bitmap = _J("android.graphics.Bitmap")
        Config = _J("android.graphics.Bitmap$Config")
        Canvas = _J("android.graphics.Canvas")
        Paint = _J("android.graphics.Paint")
        bitmap = Bitmap.createBitmap(256, 256, Config.ARGB_8888)
        canvas = Canvas(bitmap)
        paint = Paint()

        # Fixed asymmetric calibration pattern: every tile has its own color,
        # with dark separators and orientation markers. Generated once per
        # session and reused for every effect switch.
        for y in range(8):
            for x in range(8):
                red = 32 + ((x * 29 + y * 11) % 192)
                green = 32 + ((x * 13 + y * 37) % 192)
                blue = 32 + ((x * 47 + y * 7) % 192)
                paint.setARGB(255, red, green, blue)
                canvas.drawRect(float(x * 32), float(y * 32),
                                float((x + 1) * 32), float((y + 1) * 32), paint)

        paint.setARGB(255, 18, 18, 18)
        for edge in range(9):
            pos = float(edge * 32)
            canvas.drawRect(pos - 1.0, 0.0, pos + 1.0, 256.0, paint)
            canvas.drawRect(0.0, pos - 1.0, 256.0, pos + 1.0, paint)

        # Orientation markers: white at top-left, black at bottom-right.
        paint.setARGB(255, 255, 255, 255)
        canvas.drawRect(5.0, 5.0, 17.0, 17.0, paint)
        paint.setARGB(255, 0, 0, 0)
        canvas.drawRect(239.0, 239.0, 251.0, 251.0, paint)
        return bitmap

    def on_surface_available(self, surface_texture, width, height):
        self.log("Surface available: %dx%d" % (int(width), int(height)))
        self.enqueue(self._attach_and_render, surface_texture, int(width), int(height))

    def on_surface_size_changed(self, width, height):
        self.log("Surface size changed: %dx%d" % (int(width), int(height)))
        self.enqueue(self._render)

    def on_surface_destroyed(self):
        self.log("Surface destroyed callback")
        completed = threading.Event()
        with self.lock:
            already_closing = self.closed
            if not already_closing:
                self.ops.put((self._detach_surface_worker, (completed,)))
        # TextureView may release its SurfaceTexture after this callback returns.
        if already_closing:
            self.worker.join(5.0)
        else:
            completed.wait(5.0)
        return True

    def _attach_and_render(self, surface_texture, width, height):
        if self.closed:
            return
        self.log("Attaching renderer to Surface")
        if self.session_id > 0 or self.surface is not None:
            self._detach_surface_worker()
        Surface = _J("android.view.Surface")
        surface = Surface(surface_texture)
        try:
            attached = int(self._future("attach_surface", Integer(self.renderer_id), surface))
            if attached <= 0:
                raise RuntimeError("EGL Surface attach failed")
            self.surface = surface
            self.session_id = attached
            self.log("Surface attached; session_id=" + str(self.session_id))
            self.texture_id = int(self._future("create_texture", Integer(self.renderer_id)))
            if self.texture_id <= 0:
                raise RuntimeError("GPU texture allocation failed")
            if self.bitmap is None:
                self.bitmap = self._make_test_bitmap()
            uploaded = bool(self._future("upload_bitmap", Integer(self.renderer_id),
                                         Long(self.texture_id), self.bitmap))
            if not uploaded:
                raise RuntimeError("Test texture upload failed")
            self.log("Test texture uploaded: texture_id=%d size=256x256 pattern=calibration-8x8-v2" % self.texture_id)
            self.set_status("GLES готов. Активный эффект: " + self.effect)
            self._render()
        except Exception:
            try:
                self._detach_surface_worker()
            except Exception as cleanup_error:
                self.log("attach rollback warning: " + str(cleanup_error))
            if self.surface is None:
                try:
                    surface.release()
                except Exception:
                    pass
            raise

    def _prepare_blur_effect(self):
        if self.blur_texture_id <= 0:
            self.blur_texture_id = int(self._future(
                "create_texture", Integer(self.renderer_id)))
            if self.blur_texture_id <= 0:
                raise RuntimeError("Gaussian blur test texture allocation failed")
            self.log("Gaussian blur texture allocated: texture_id=" + str(self.blur_texture_id))
        # Restore the original pixels before each first attempt. If a previous
        # blur operation failed part-way through, a retry must not blur its output.
        uploaded = bool(self._future("upload_bitmap", Integer(self.renderer_id),
                                     Long(self.blur_texture_id), self.bitmap))
        if not uploaded:
            raise RuntimeError("Gaussian blur source upload failed: " + self._read_last_error())
        blurred = bool(self._future("blur_texture", Integer(self.renderer_id),
                                    Long(self.blur_texture_id), Integer(16)))
        if not blurred:
            raise RuntimeError("Gaussian blur failed: " + self._read_last_error())
        self.blur_ready = True
        self.log("Gaussian blur completed: texture_id=%d radius=16 (two separable iterations)" %
                 self.blur_texture_id)

    def _prepare_effects_chain(self):
        if self.effects_output_target_id <= 0:
            self.effects_output_target_id = int(self._future(
                "create_render_target", Integer(self.renderer_id), Integer(256), Integer(256)))
            if self.effects_output_target_id <= 0:
                raise RuntimeError("Effects output Render Target allocation failed")
            self.log("Effects output target allocated: texture_id=" + str(
                self.effects_output_target_id))
        Array = _J("java.lang.reflect.Array")
        pass_types = Array.newInstance(Integer.TYPE, 3)
        pass_parameters = Array.newInstance(Float.TYPE, 12)
        types = (0, 1, 2)
        parameters = (0.0, 0.0, 0.0, 0.0,
                      0.62, 0.84, 1.0, 1.0,
                      16.0, 0.0, 0.0, 0.0)
        for index, value in enumerate(types):
            Array.setInt(pass_types, index, int(value))
        for index, value in enumerate(parameters):
            Array.setFloat(pass_parameters, index, float(value))
        executed = bool(self._future(
            "execute_effects", Integer(self.renderer_id), Long(self.texture_id),
            Long(self.effects_output_target_id), pass_types, pass_parameters))
        if not executed:
            raise RuntimeError("Effects chain failed: " + self._read_last_error())
        self.log("Effects chain completed: normal -> tint -> gaussian_blur; "
                 "source_texture_id=%d output_texture_id=%d radius=16" %
                 (self.texture_id, self.effects_output_target_id))

    def _prepare_color_adjust(self):
        if self.color_adjust_target_id <= 0:
            self.color_adjust_target_id = int(self._future(
                "create_render_target", Integer(self.renderer_id), Integer(256), Integer(256)))
            if self.color_adjust_target_id <= 0:
                raise RuntimeError("Color Adjust output Render Target allocation failed")
            self.log("Color Adjust output target allocated: texture_id=" + str(
                self.color_adjust_target_id))
        with self.lock:
            values = (
                float(self.color_adjust_values["brightness"]),
                float(self.color_adjust_values["contrast"]),
                float(self.color_adjust_values["saturation"]),
            )
            preset = self.color_adjust_preset
        Array = _J("java.lang.reflect.Array")
        pass_types = Array.newInstance(Integer.TYPE, 1)
        pass_parameters = Array.newInstance(Float.TYPE, 4)
        Array.setInt(pass_types, 0, 3)
        for index, value in enumerate((values[0], values[1], values[2], 0.0)):
            Array.setFloat(pass_parameters, index, float(value))
        executed = bool(self._future(
            "execute_effects", Integer(self.renderer_id), Long(self.texture_id),
            Long(self.color_adjust_target_id), pass_types, pass_parameters))
        if not executed:
            raise RuntimeError("Color Adjust failed: " + self._read_last_error())
        self.log("Color Adjust completed: preset=%s brightness=%.2f contrast=%.2f saturation=%.2f source=%d output=%d" %
                 (preset, values[0], values[1], values[2],
                  self.texture_id, self.color_adjust_target_id))

    def _draw_effect(self):
        renderer = Integer(self.renderer_id)
        if self.effect == "gaussian_blur":
            active_texture = self.blur_texture_id
        elif self.effect == "effects_chain":
            active_texture = self.effects_output_target_id
        elif self.effect == "color_adjust":
            active_texture = self.color_adjust_target_id
        else:
            active_texture = self.texture_id
        texture = Long(active_texture)
        zero = Float(0.0)
        one = Float(1.0)
        if self.effect == "gaussian_blur":
            return bool(self._future(
                "draw_texture_tint", renderer, texture,
                zero, zero, one, one, zero, one,
                one, one, one, one))
        if self.effect == "tint":
            return bool(self._future(
                "draw_texture_tint", renderer, texture,
                zero, zero, one, one, zero, one,
                Float(0.62), Float(0.84), Float(1.0), one))
        if self.effect == "grayscale":
            return bool(self._future(
                "draw_channels", renderer, texture, Long(0), Integer(1), Integer(0),
                zero, zero, one, one, zero, one,
                zero, zero, one, one))
        if self.effect == "red_alpha":
            return bool(self._future(
                "draw_channels", renderer, texture, Long(0), Integer(2), Integer(0),
                zero, zero, one, one, zero, one,
                zero, zero, one, one))
        if self.effect == "alpha_preview":
            return bool(self._future(
                "draw_channels", renderer, texture, Long(0), Integer(4), Integer(0),
                zero, zero, one, one, zero, one,
                zero, zero, one, one))
        # Use the same region-quad geometry as Tint and channel modes.
        # White multipliers preserve the source pixels unchanged.
        return bool(self._future(
            "draw_texture_tint", renderer, texture,
            zero, zero, one, one, zero, one,
            one, one, one, one))

    def _read_last_error(self):
        try:
            message = str(self._invoke("last_error"))
        except Exception as error:
            return "Unable to read native last_error: " + str(error)
        return message if message else "<native last_error empty>"

    def _render(self):
        if self.closed or self.session_id <= 0 or self.texture_id <= 0:
            self.log("Render skipped: session/texture is not ready")
            return
        self.log("Render begin; effect=%s; texture_id=%d; pattern=calibration-8x8-v2" % (
            self.effect, self.texture_id))
        renderer = Integer(self.renderer_id)
        if self.effect == "gaussian_blur" and not self.blur_ready:
            self._prepare_blur_effect()
        if self.effect == "effects_chain":
            self._prepare_effects_chain()
        if self.effect == "color_adjust":
            self._prepare_color_adjust()
        begun = bool(self._future("frame_begin", renderer,
                                  Float(0.035), Float(0.045), Float(0.065), Float(1.0)))
        if not begun:
            raise RuntimeError("Frame begin failed: " + self._read_last_error())
        drawn = False
        draw_error = None
        try:
            drawn = self._draw_effect()
            if not drawn:
                # frame_end clears the native last-error slot, so snapshot the
                # draw failure before presenting/closing the frame.
                draw_error = self._read_last_error()
        finally:
            presented = bool(self._future("frame_end", renderer))
        if not drawn:
            raise RuntimeError("Shader draw failed: " + str(draw_error))
        if not presented:
            raise RuntimeError("Frame presentation failed: " + self._read_last_error())
        if self.effect == "gaussian_blur":
            active_texture = self.blur_texture_id
        elif self.effect == "effects_chain":
            active_texture = self.effects_output_target_id
        elif self.effect == "color_adjust":
            active_texture = self.color_adjust_target_id
        else:
            active_texture = self.texture_id
        self.log("Frame presented; effect=%s; texture_id=%d" % (
            self.effect, active_texture))
        self.set_status("GLES · " + self.effect + " · frame presented")

    def _schedule_color_adjust_render_locked(self):
        self.color_adjust_revision += 1
        if not self.color_adjust_render_pending:
            self.color_adjust_render_pending = True
            self.ops.put((self._render_color_adjust_latest, ()))

    def _render_color_adjust_latest(self):
        # Coalesce rapid SeekBar callbacks: at most one queued Color Adjust
        # render exists, and the worker catches up to the latest parameter set.
        while True:
            with self.lock:
                if self.closed or self.effect != "color_adjust":
                    self.color_adjust_render_pending = False
                    return
                revision = self.color_adjust_revision
            try:
                self._render()
            except Exception:
                with self.lock:
                    self.color_adjust_render_pending = False
                raise
            with self.lock:
                if self.closed or self.effect != "color_adjust" or revision == self.color_adjust_revision:
                    self.color_adjust_render_pending = False
                    return

    def set_color_adjust_parameter(self, name, value):
        limits = {
            "brightness": (-1.0, 1.0),
            "contrast": (0.0, 2.0),
            "saturation": (0.0, 2.0),
        }
        bounds = limits.get(name)
        if bounds is None:
            return
        value = max(bounds[0], min(bounds[1], float(value)))
        with self.lock:
            if self.closed:
                return
            self.color_adjust_values[name] = value
            self.color_adjust_preset = "custom"
            self.effect = "color_adjust"
            self._schedule_color_adjust_render_locked()
        self.set_status(
            "Color Adjust · яркость %.2f · контраст %.2f · насыщенность %.2f" % (
                self.color_adjust_values["brightness"],
                self.color_adjust_values["contrast"],
                self.color_adjust_values["saturation"]))

    def select_color_adjust_preset(self, preset):
        presets = {
            "neutral": (0.0, 1.0, 1.0),
            "brightness": (0.18, 1.0, 1.0),
            "contrast": (0.0, 1.55, 1.0),
            "saturation": (0.0, 1.0, 1.65),
        }
        values = presets.get(preset)
        if values is None:
            return
        with self.lock:
            if self.closed:
                return
            self.color_adjust_preset = preset
            self.color_adjust_values = {
                "brightness": values[0],
                "contrast": values[1],
                "saturation": values[2],
            }
            self.effect = "color_adjust"
            self._schedule_color_adjust_render_locked()

        progress_values = {
            "brightness": int(round(values[0] * 100.0 + 100.0)),
            "contrast": int(round(values[1] * 100.0)),
            "saturation": int(round(values[2] * 100.0)),
        }
        def update_controls():
            for name, progress in progress_values.items():
                seek_bar = self.color_adjust_seekbars.get(name)
                if seek_bar is not None:
                    seek_bar.setProgress(progress)
                label = self.color_adjust_value_labels.get(name)
                if label is not None:
                    shown = values[0] if name == "brightness" else values[1] if name == "contrast" else values[2]
                    label.setText(String(("%+.2f" if name == "brightness" else "%.2f") % shown))
        try:
            run_on_ui_thread(update_controls)
        except Exception:
            pass
        self.log("Color Adjust preset selected: " + preset)
        self.set_status("Color Adjust · " + preset)

    def select_effect(self, effect):
        if effect not in self.EFFECTS:
            return
        with self.lock:
            if self.closed:
                return
            self.effect = effect
        self.log("Effect selected: " + effect)
        self.set_status("Переключение эффекта: " + effect)
        self.enqueue(self._render)

    def _delete_texture_worker(self):
        for label, texture_id in (("source", self.texture_id),
                                  ("blur", self.blur_texture_id),
                                  ("effects_output", self.effects_output_target_id),
                                  ("color_adjust_output", self.color_adjust_target_id)):
            if self.session_id > 0 and texture_id > 0:
                try:
                    self._future("delete_texture", Integer(self.renderer_id), Long(texture_id))
                except Exception as error:
                    self.log(label + " texture release warning: " + str(error))
        self.texture_id = 0
        self.blur_texture_id = 0
        self.blur_ready = False
        self.effects_output_target_id = 0
        self.color_adjust_target_id = 0

    def _detach_surface_worker(self, completed=None):
        try:
            self._delete_texture_worker()
            if self.session_id > 0:
                try:
                    self._future("detach_surface", Integer(self.renderer_id))
                finally:
                    self.session_id = 0
            if self.surface is not None:
                try:
                    self.surface.release()
                except Exception:
                    pass
                self.surface = None
        finally:
            if completed is not None:
                completed.set()

    def _shutdown_worker(self):
        self._detach_surface_worker()
        if self.renderer_id > 0:
            try:
                self._invoke("destroy_renderer", Integer(self.renderer_id))
            except Exception as error:
                self.log("renderer destroy warning: " + str(error))
            self.renderer_id = 0
        if self.bitmap is not None:
            try:
                self.bitmap.recycle()
            except Exception:
                pass
            self.bitmap = None

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.log("Session close requested")
            self.closed = True
            self.ops.put((self._shutdown_worker, ()))
            self.ops.put(None)


class ChatWallShaderLabPlugin(BasePlugin):
    def __init__(self):
        super().__init__()
        self.ctx = None
        self.session = None
        self._log_lock = threading.RLock()
        self._log_lines = []
        self._log_view = None
        self._log_scroll = None
        self._logs_dialog = None
        self._logs_close_listener = None

    def log(self, message):
        line = datetime.datetime.now().strftime("%H:%M:%S") + " " + str(message)
        try:
            super().log(line)
        except Exception:
            pass
        try:
            with self._log_lock:
                self._log_lines.append(line)
                if len(self._log_lines) > 500:
                    self._log_lines = self._log_lines[-500:]
            self._refresh_log_view()
        except Exception:
            pass

    def log_exception(self, message, error):
        self.log("ERROR: " + str(message) + ": " + str(error))
        details = traceback.format_exc()
        if details and details.strip() != "NoneType: None":
            for line in details.rstrip().splitlines():
                self.log("TRACE: " + line)

    def _refresh_log_view(self):
        if self._log_view is None:
            return
        with self._log_lock:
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
            run_on_ui_thread(update)
        except Exception:
            pass

    def _show_logs_dialog(self, context):
        try:
            if self._logs_dialog is not None and self._logs_dialog.isShowing():
                return
        except Exception:
            pass
        Dialog = _J("android.app.Dialog")
        LinearLayout = _J("android.widget.LinearLayout")
        Button = _J("android.widget.Button")
        ScrollView = _J("android.widget.ScrollView")
        TextView = _J("android.widget.TextView")
        LayoutParams = _J("android.widget.LinearLayout$LayoutParams")
        dialog = Dialog(context)
        dialog.setTitle(String("ChatWall Shader Lab — логи"))
        root = LinearLayout(context)
        root.setOrientation(LinearLayout.VERTICAL)
        heading = TextView(context)
        heading.setText(String("Диагностические логи Shader Lab"))
        heading.setTextSize(18)
        heading.setPadding(24, 20, 16, 16)
        root.addView(heading, LayoutParams(-1, -2))
        scroll = ScrollView(context)
        text_view = TextView(context)
        text_view.setTextSize(12)
        text_view.setTextIsSelectable(True)
        text_view.setPadding(24, 12, 24, 12)
        scroll.addView(text_view)
        root.addView(scroll, LayoutParams(-1, 0, 1.0))
        buttons = LinearLayout(context)
        buttons.setOrientation(LinearLayout.HORIZONTAL)
        copy_button = Button(context)
        copy_button.setText(String("Копировать"))
        copy_button.setAllCaps(False)
        close_button = Button(context)
        close_button.setText(String("Закрыть"))
        close_button.setAllCaps(False)
        buttons.addView(copy_button, LayoutParams(0, -2, 1.0))
        buttons.addView(close_button, LayoutParams(0, -2, 1.0))
        root.addView(buttons, LayoutParams(-1, -2))

        plugin = self
        class CopyLogsClickListener(dynamic_proxy(_ClickListener)):
            def onClick(self, clicked_view):
                plugin._copy_logs(context)

        class CloseLogsClickListener(dynamic_proxy(_ClickListener)):
            def onClick(self, clicked_view):
                try:
                    dialog.dismiss()
                except Exception:
                    pass
                if plugin._logs_dialog is dialog:
                    plugin._logs_dialog = None
                    plugin._log_view = None
                    plugin._log_scroll = None

        copy_listener = CopyLogsClickListener()
        close_listener = CloseLogsClickListener()
        copy_button.setOnClickListener(copy_listener)
        close_button.setOnClickListener(close_listener)
        dialog.setContentView(root)
        dialog.show()
        window = dialog.getWindow()
        if window is not None:
            window.setLayout(-1, -1)
        self._logs_dialog = dialog
        self._logs_close_listener = close_listener
        self._logs_copy_listener = copy_listener
        self._log_view = text_view
        self._log_scroll = scroll
        self._refresh_log_view()
        self.log("Открыт просмотр логов.")

    def _copy_logs(self, context):
        try:
            with self._log_lock:
                content = "\n".join(self._log_lines)
            if not content:
                content = "ChatWall Shader Lab: лог пуст."
            clipboard = context.getSystemService(String("clipboard"))
            clipboard.setPrimaryClip(ClipData.newPlainText(
                String("ChatWall Shader Lab logs"), String(content)))
            self.log("Логи скопированы в буфер обмена (" + str(len(content)) + " символов).")
        except Exception as error:
            self.log_exception("Не удалось скопировать логи", error)

    def _activity(self):
        """Return a live Activity; applicationContext cannot own Dialog windows."""
        from client_utils import get_last_fragment
        fragment = get_last_fragment()
        activity = fragment.getParentActivity() if fragment is not None else None
        source = "active fragment"
        if activity is None:
            activity = _J("org.telegram.ui.LaunchActivity").instance
            source = "LaunchActivity.instance"
        if activity is None:
            raise RuntimeError("Нет активной Activity ExteraGram для показа окна")
        if activity.isFinishing():
            raise RuntimeError("Activity ExteraGram уже завершает работу")
        try:
            if activity.isDestroyed():
                raise RuntimeError("Activity ExteraGram уже уничтожена")
        except AttributeError:
            pass
        self.log("Resolved UI Activity from " + source)
        return activity

    def _open_logs_from_settings(self):
        try:
            activity = self._activity()
            self._show_logs_dialog(activity)
        except Exception as error:
            self.log_exception("Не удалось открыть просмотр логов", error)

    def on_plugin_load(self):
        self.ctx = ApplicationLoader.applicationContext
        self.log("Shader Lab plugin loaded; version " + str(__version__))

    def on_plugin_unload(self):
        session = self.session
        self.session = None
        if session is not None:
            self.log("Plugin unload: closing active Shader Lab session")
            try:
                run_on_ui_thread(session.dialog.dismiss)
            except Exception:
                pass
            session.close()
        self.log("Shader Lab plugin unloaded")

    def _runtime_api(self):
        module = sys.modules.get("chatwall_engine")
        engine = getattr(module, "_ACTIVE_INSTANCE", None) if module is not None else None
        getter = getattr(engine, "get_runtime_api", None) if engine is not None else None
        runtime = getter() if callable(getter) else None
        if not isinstance(runtime, dict):
            raise RuntimeError("Сначала включи отдельный плагин ChatWallEngine")
        if int(runtime.get("api_version", 0)) != 1:
            raise RuntimeError("Неподдерживаемая версия Engine API")
        api = runtime.get("native_api")
        required = ("create_renderer", "attach_surface", "create_texture", "create_render_target",
                    "upload_bitmap", "frame_begin", "draw_fit", "draw_texture_tint", "draw_channels",
                    "blur_texture", "execute_effects", "frame_end", "delete_texture",
                    "detach_surface", "destroy_renderer")
        if not isinstance(api, dict):
            raise RuntimeError("Engine native API недоступен")
        missing = [name for name in required if name not in api]
        if missing:
            raise RuntimeError("Обнови ChatWallEngine: отсутствуют API " + ", ".join(missing))
        return runtime

    def open_lab(self):
        session = None
        if self.session is not None:
            try:
                if self.session.dialog.isShowing():
                    return
            except Exception:
                pass
            self.session.close()
            self.session = None
        activity = None
        try:
            activity = self._activity()
            runtime = self._runtime_api()
            self.log("Engine runtime API connected; version=" + str(runtime.get("version", "unknown")))
            Dialog = _J("android.app.Dialog")
            LinearLayout = _J("android.widget.LinearLayout")
            Button = _J("android.widget.Button")
            TextView = _J("android.widget.TextView")
            SeekBar = _J("android.widget.SeekBar")
            TextureView = _J("android.view.TextureView")
            LayoutParams = _J("android.widget.LinearLayout$LayoutParams")

            dialog = Dialog(activity)
            dialog.setTitle(String("ChatWall Shader Lab"))
            root = LinearLayout(activity)
            root.setOrientation(LinearLayout.VERTICAL)
            root.setPadding(16, 12, 16, 12)

            controls = LinearLayout(activity)
            controls.setOrientation(LinearLayout.VERTICAL)
            primary_controls = LinearLayout(activity)
            primary_controls.setOrientation(LinearLayout.HORIZONTAL)
            secondary_controls = LinearLayout(activity)
            secondary_controls.setOrientation(LinearLayout.HORIZONTAL)
            chain_controls = LinearLayout(activity)
            chain_controls.setOrientation(LinearLayout.HORIZONTAL)
            color_adjust_controls = LinearLayout(activity)
            color_adjust_controls.setOrientation(LinearLayout.HORIZONTAL)
            session = ShaderLabSession(self, runtime, dialog)
            session.status_view = TextView(activity)
            session.status_view.setTextSize(12)
            session.status_view.setText(String("Ожидание GLES Surface…"))

            def add_effect_button(parent, label, effect):
                button = Button(activity)
                button.setText(String(label))
                button.setAllCaps(False)
                def on_effect_click(selected=effect):
                    self.log("UI click: effect=" + selected)
                    session.select_effect(selected)
                callback = _ButtonClick(on_effect_click)
                session.click_callbacks.append(callback)
                button.setOnClickListener(callback)
                parent.addView(button, LayoutParams(0, -2, 1.0))

            add_effect_button(primary_controls, "Обычный", "normal")
            add_effect_button(primary_controls, "Тонировка", "tint")
            add_effect_button(primary_controls, "Ч/Б", "grayscale")
            add_effect_button(secondary_controls, "R → Alpha", "red_alpha")
            add_effect_button(secondary_controls, "Alpha Preview", "alpha_preview")
            add_effect_button(secondary_controls, "Gaussian Blur", "gaussian_blur")
            add_effect_button(chain_controls, "Normal → Tint → Blur", "effects_chain")
            def add_color_preset_button(label, preset):
                button = Button(activity)
                button.setText(String(label))
                button.setAllCaps(False)
                def on_preset_click(selected=preset):
                    self.log("UI click: Color Adjust preset=" + selected)
                    session.select_color_adjust_preset(selected)
                callback = _ButtonClick(on_preset_click)
                session.click_callbacks.append(callback)
                button.setOnClickListener(callback)
                color_adjust_controls.addView(button, LayoutParams(0, -2, 1.0))
            add_color_preset_button("Нейтрально", "neutral")
            add_color_preset_button("Яркость +", "brightness")
            add_color_preset_button("Контраст", "contrast")
            add_color_preset_button("Цветность", "saturation")

            color_adjust_heading = TextView(activity)
            color_adjust_heading.setText(String("Color Adjust · ручная настройка"))
            color_adjust_heading.setTextSize(13)
            color_adjust_heading.setPadding(0, 8, 0, 2)
            controls.addView(color_adjust_heading, LayoutParams(-1, -2))

            density = float(activity.getResources().getDisplayMetrics().density)
            def dp(value):
                return int(value * density + 0.5)

            def add_color_adjust_slider(name, title, initial_progress):
                row = LinearLayout(activity)
                row.setOrientation(LinearLayout.HORIZONTAL)
                row.setPadding(0, dp(1), 0, dp(1))

                title_view = TextView(activity)
                title_view.setText(String(title))
                title_view.setTextSize(12)
                title_view.setGravity(16)
                row.addView(title_view, LayoutParams(dp(92), dp(40)))

                seek_bar = SeekBar(activity)
                seek_bar.setMax(200)
                seek_bar.setProgress(initial_progress)
                row.addView(seek_bar, LayoutParams(0, dp(40), 1.0))

                value_view = TextView(activity)
                value_view.setTextSize(12)
                value_view.setGravity(17)
                initial_value = ((initial_progress - 100) / 100.0
                                 if name == "brightness" else initial_progress / 100.0)
                value_view.setText(String(("%+.2f" if name == "brightness" else "%.2f") % initial_value))
                row.addView(value_view, LayoutParams(dp(48), dp(40)))

                def on_progress(progress, selected=name, value_label=value_view):
                    value = ((progress - 100) / 100.0
                             if selected == "brightness" else progress / 100.0)
                    value_label.setText(String(("%+.2f" if selected == "brightness" else "%.2f") % value))
                    session.set_color_adjust_parameter(selected, value)

                callback = _SeekBarChange(on_progress)
                session.seek_callbacks.append(callback)
                seek_bar.setOnSeekBarChangeListener(callback)
                session.color_adjust_seekbars[name] = seek_bar
                session.color_adjust_value_labels[name] = value_view
                controls.addView(row, LayoutParams(-1, -2))

            add_color_adjust_slider("brightness", "Яркость", 100)
            add_color_adjust_slider("contrast", "Контраст", 100)
            add_color_adjust_slider("saturation", "Насыщенность", 100)

            controls.addView(primary_controls, LayoutParams(-1, -2))
            controls.addView(secondary_controls, LayoutParams(-1, -2))
            controls.addView(chain_controls, LayoutParams(-1, -2))
            controls.addView(color_adjust_controls, LayoutParams(-1, -2))

            texture_view = TextureView(activity)
            texture_view.setOpaque(True)
            texture_view.setSurfaceTextureListener(session.texture_callbacks)
            session.texture_view = texture_view

            root.addView(controls, LayoutParams(-1, -2))
            root.addView(texture_view, LayoutParams(-1, 0, 1.0))
            root.addView(session.status_view, LayoutParams(-1, -2))
            dialog.setContentView(root)
            dialog.setOnDismissListener(session.dismiss_callback)
            session.dialog = dialog
            self.session = session
            dialog.show()
            self.log("Shader Lab opened; Engine GLES " + str(runtime.get("version", "unknown")))
        except Exception as error:
            if session is not None:
                session.close()
            self.log_exception("Shader Lab open failed", error)
            try:
                from android.widget import Toast
                Toast.makeText(activity if activity is not None else self.ctx, String(str(error)), Toast.LENGTH_LONG).show()
            except Exception:
                pass

    def create_settings(self):
        return [
            Header(text="ChatWall Shader Lab"),
            Text(
                text="Открыть изолированную GPU-песочницу",
                subtext="Обычный вывод, оттенок, каналы, Gaussian Blur, Effects chain, четыре пресета и ручные слайдеры яркости, контраста и насыщенности. Требуется ChatWallEngine с Effects API Color Adjust.",
                on_click=lambda *args: run_on_ui_thread(self.open_lab),
            ),
            Divider(),
            Text(
                text="Просмотр диагностических логов",
                icon="msg_info",
                on_click=lambda _: self._open_logs_from_settings(),
            ),
            Text(
                text="Скопировать диагностические логи",
                icon="msg_copy",
                on_click=lambda _: self._copy_logs(ApplicationLoader.applicationContext),
            ),
            Divider(),
            Text(text="Плагин не изменяет ChatLiveWallpapers и не содержит копию Engine DEX/native."),
        ]
