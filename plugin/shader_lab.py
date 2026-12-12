# -*- coding: utf-8 -*-
"""Shader Lab — isolated visual consumer of the installed ChatWallEngine runtime API."""
import datetime
import queue
import sys
import threading
import time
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
__version__ = "0.3.0-custom-shader-build47"
__build_marker__ = "20261213-shader-lab-release-ui-001"
__min_version__ = "13.2.2"
__category__ = "libraries"
__icon__ = "ChatWallCorePlugins/0"


_CUSTOM_SHADER_ID = "custom.shader_lab.user"
_CUSTOM_GLES2_SOURCE = """precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
void main() {
    vec4 source = texture2D(uTexture, vTexCoord);
    vec3 inverted = vec3(1.0) - source.rgb;
    gl_FragColor = vec4(mix(source.rgb, inverted, clamp(uParam_amount, 0.0, 1.0)), source.a);
}
"""
_CUSTOM_GLES3_SOURCE = """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
out vec4 fragColor;
void main() {
    vec4 source = texture(uTexture, vTexCoord);
    vec3 inverted = vec3(1.0) - source.rgb;
    fragColor = vec4(mix(source.rgb, inverted, clamp(uParam_amount, 0.0, 1.0)), source.a);
}
"""


_TYPED_PARAMS_GLES2_SOURCE = """precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
uniform int uParam_mode;
uniform vec2 uParam_offset;
uniform vec4 uParam_tint;
void main() {
    vec2 uv = clamp(vTexCoord + uParam_offset, vec2(0.0), vec2(1.0));
    vec4 source = texture2D(uTexture, uv);
    float modeFactor = float(uParam_mode) / 3.0;
    vec3 adjusted = mix(source.rgb, source.rgb * uParam_tint.rgb,
                        clamp(uParam_amount * modeFactor, 0.0, 1.0));
    gl_FragColor = vec4(adjusted, source.a * uParam_tint.a);
}
"""

_TYPED_PARAMS_GLES3_SOURCE = """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
uniform int uParam_mode;
uniform vec2 uParam_offset;
uniform vec4 uParam_tint;
out vec4 fragColor;
void main() {
    vec2 uv = clamp(vTexCoord + uParam_offset, vec2(0.0), vec2(1.0));
    vec4 source = texture(uTexture, uv);
    float modeFactor = float(uParam_mode) / 3.0;
    vec3 adjusted = mix(source.rgb, source.rgb * uParam_tint.rgb,
                        clamp(uParam_amount * modeFactor, 0.0, 1.0));
    fragColor = vec4(adjusted, source.a * uParam_tint.a);
}
"""


_PROFILE_PROBE_GLES2_SOURCE = """precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
void main() {
    vec4 source = texture2D(uTexture, vTexCoord);
    vec3 marker = vec3(1.0, 0.0, 0.0);
    gl_FragColor = vec4(mix(source.rgb, marker, clamp(uParam_amount, 0.0, 1.0)), source.a);
}
"""

_PROFILE_PROBE_GLES3_SOURCE = """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
out vec4 fragColor;
void main() {
    vec4 source = texture(uTexture, vTexCoord);
    vec3 marker = vec3(0.0, 1.0, 0.0);
    fragColor = vec4(mix(source.rgb, marker, clamp(uParam_amount, 0.0, 1.0)), source.a);
}
"""

_CUSTOM_SEPIA_GLES2_SOURCE = """precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
void main() {
    vec4 source = texture2D(uTexture, vTexCoord);
    float gray = dot(source.rgb, vec3(0.299, 0.587, 0.114));
    vec3 sepia = vec3(
        gray * 1.20 + 0.08,
        gray * 1.00 + 0.04,
        gray * 0.75
    );
    float distanceFromCenter = distance(vTexCoord, vec2(0.5));
    float vignette = 1.0 - smoothstep(0.20, 0.72, distanceFromCenter);
    vec3 effected = sepia * vignette;
    vec3 result = mix(source.rgb, effected, clamp(uParam_amount, 0.0, 1.0));
    gl_FragColor = vec4(clamp(result, 0.0, 1.0), source.a);
}
"""

_CUSTOM_SEPIA_GLES3_SOURCE = """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
out vec4 fragColor;
void main() {
    vec4 source = texture(uTexture, vTexCoord);
    float gray = dot(source.rgb, vec3(0.299, 0.587, 0.114));
    vec3 sepia = vec3(
        gray * 1.20 + 0.08,
        gray * 1.00 + 0.04,
        gray * 0.75
    );
    float distanceFromCenter = distance(vTexCoord, vec2(0.5));
    float vignette = 1.0 - smoothstep(0.20, 0.72, distanceFromCenter);
    vec3 effected = sepia * vignette;
    vec3 result = mix(source.rgb, effected, clamp(uParam_amount, 0.0, 1.0));
    fragColor = vec4(clamp(result, 0.0, 1.0), source.a);
}
"""

_GLSL100_PROBE_VERTEX_SOURCE = """attribute vec2 aPosition;
void main() {
    gl_Position = vec4(aPosition, 0.0, 1.0);
}
"""

_GLSL100_PROBE_FRAGMENT_SOURCE = """precision mediump float;
void main() {
    gl_FragColor = vec4(1.0, 0.0, 0.0, 1.0);
}
"""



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
_Runnable = _J("java.lang.Runnable")
_SeekBarListener = _J("android.widget.SeekBar$OnSeekBarChangeListener")
_ActivityLifecycleCallbacks = _J("android.app.Application$ActivityLifecycleCallbacks")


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


class _PostRunnable(dynamic_proxy(_Runnable)):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def run(self):
        self.callback()


class _DialogDismiss(dynamic_proxy(_DismissListener)):
    def __init__(self, session):
        super().__init__()
        self.session = session

    def onDismiss(self, dialog):
        self.session.close()


class _ActivityLifecycleTrace(dynamic_proxy(_ActivityLifecycleCallbacks)):
    def __init__(self, activity, paused_event, resumed_event):
        super().__init__()
        self.activity_identity = int(_J("java.lang.System").identityHashCode(activity))
        self.paused_event = paused_event
        self.resumed_event = resumed_event

    def _matches(self, activity):
        try:
            return int(_J("java.lang.System").identityHashCode(activity)) == self.activity_identity
        except Exception:
            return False

    def onActivityCreated(self, activity, state):
        pass

    def onActivityStarted(self, activity):
        pass

    def onActivityResumed(self, activity):
        if self._matches(activity):
            self.resumed_event.set()

    def onActivityPaused(self, activity):
        if self._matches(activity):
            self.paused_event.set()

    def onActivityStopped(self, activity):
        pass

    def onActivitySaveInstanceState(self, activity, state):
        pass

    def onActivityDestroyed(self, activity):
        pass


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

    EFFECTS = ("normal", "tint", "grayscale", "red_alpha", "alpha_preview", "gaussian_blur", "effects_chain", "color_adjust", "custom_shader", "pipeline_preview")

    def __init__(self, plugin, runtime_api, dialog):
        self.plugin = plugin
        self.api = runtime_api["native_api"]
        self.dialog = dialog
        self.dialog_window_width = 0
        self.context = plugin.ctx
        self.renderer_id = int(self.api["create_renderer"].invoke(None))
        if self.renderer_id <= 0:
            raise RuntimeError("ChatWallEngine could not create a renderer")
        self.session_id = 0
        self.surface_detached = False
        self.renderer_destroyed = False
        self.texture_id = 0
        self.blur_texture_id = 0
        self.blur_ready = False
        self.blur_radius = 8
        self.blur_revision = 0
        self.blur_render_pending = False
        self.texture_size = 256
        self.texture_benchmark_running = False
        self.blur_seekbar = None
        self.blur_value_label = None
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
        self.custom_shader_id = 0
        self.custom_shader_revision = 0
        self.custom_shader_registered_sources = None
        self.custom_shader_gles2_source = _CUSTOM_GLES2_SOURCE
        self.custom_shader_gles3_source = _CUSTOM_GLES3_SOURCE
        self.custom_shader_target_id = 0
        self.pipeline_output_target_id = 0
        self.pipeline_last_cleanup_ok = True
        self.pipeline_injected_failure_observed = False
        self.pipeline_resize_soak_active = False
        self.surface_resize_event = threading.Event()
        self.surface_size_revision = 0
        self.surface_resize_error = None
        self.custom_shader_amount = 0.5
        self.custom_shader_parameter_revision = 0
        self.custom_shader_render_pending = False
        self.custom_shader_execution_count = 0
        self.custom_shader_last_executed_amount = None
        self.custom_shader_seekbar = None
        self.custom_shader_value_label = None
        self.custom_editor_dialog = None
        self.surface = None
        self.surface_texture = None
        self.surface_width = 0
        self.surface_height = 0
        self.bitmap = None
        self.texture_view = None
        self.status_view = None
        self.effect = "normal"
        self.closed = False
        self.surface_ready = threading.Event()
        self.surface_available_callback_count = 0
        self.surface_destroy_callback_count = 0
        self.lifecycle_race_close_on_surface_available = False
        self.lifecycle_race_close_triggered = threading.Event()
        self.shutdown_complete = threading.Event()
        self.worker_stopped = threading.Event()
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
                self.worker_stopped.set()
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

    def _make_test_bitmap(self, size):
        size = int(size)
        Bitmap = _J("android.graphics.Bitmap")
        Config = _J("android.graphics.Bitmap$Config")
        Canvas = _J("android.graphics.Canvas")
        Paint = _J("android.graphics.Paint")
        bitmap = Bitmap.createBitmap(size, size, Config.ARGB_8888)
        canvas = Canvas(bitmap)
        paint = Paint()
        tile = float(size) / 8.0

        # The same asymmetric 8x8 calibration pattern is scaled to each target
        # size, keeping the visual workload equivalent across resolutions.
        for y in range(8):
            for x in range(8):
                red = 32 + ((x * 29 + y * 11) % 192)
                green = 32 + ((x * 13 + y * 37) % 192)
                blue = 32 + ((x * 47 + y * 7) % 192)
                paint.setARGB(255, red, green, blue)
                canvas.drawRect(float(x * tile), float(y * tile),
                                float((x + 1) * tile), float((y + 1) * tile), paint)

        paint.setARGB(255, 18, 18, 18)
        line = max(1.0, float(size) / 256.0)
        for edge in range(9):
            pos = float(edge) * tile
            canvas.drawRect(pos - line, 0.0, pos + line, float(size), paint)
            canvas.drawRect(0.0, pos - line, float(size), pos + line, paint)

        marker = float(size) * (12.0 / 256.0)
        inset = float(size) * (5.0 / 256.0)
        paint.setARGB(255, 255, 255, 255)
        canvas.drawRect(inset, inset, inset + marker, inset + marker, paint)
        paint.setARGB(255, 0, 0, 0)
        canvas.drawRect(float(size) - inset - marker, float(size) - inset - marker,
                        float(size) - inset, float(size) - inset, paint)
        return bitmap

    def on_surface_available(self, surface_texture, width, height):
        with self.lock:
            self.surface_available_callback_count += 1
            race_close = bool(self.lifecycle_race_close_on_surface_available)
            if race_close:
                self.lifecycle_race_close_on_surface_available = False
                self.lifecycle_race_close_triggered.set()
        self.log("Surface available: %dx%d" % (int(width), int(height)))
        self.enqueue(self._attach_and_render, surface_texture, int(width), int(height))
        if race_close:
            self.log("LIFECYCLE RACE: replacement Surface became available; dismissing dialog while Engine attach is queued")
            run_on_ui_thread(self.dialog.dismiss)

    def on_surface_size_changed(self, width, height):
        self.log("Surface size changed: %dx%d" % (int(width), int(height)))
        with self.lock:
            self.surface_width = int(width)
            self.surface_height = int(height)
            self.surface_size_revision += 1
            resize_test_active = self.pipeline_resize_soak_active
            self.surface_resize_event.set()
        if not resize_test_active:
            self.enqueue(self._render)

    def on_surface_destroyed(self, surface_texture):
        with self.lock:
            self.surface_destroy_callback_count += 1
            already_closing = self.closed
            self.surface_ready.clear()
            if not already_closing:
                # TextureView must not release the SurfaceTexture while EGL may
                # still reference it. The render worker owns detach + release.
                self.ops.put((self._detach_surface_and_release_texture_worker,
                              (surface_texture,)))
        self.log("Surface destroyed callback: closing=%s; deferred_release=true" %
                 str(already_closing))
        # Returning False transfers SurfaceTexture release responsibility to us.
        # Avoid blocking Android's UI thread while the Engine worker detaches EGL.
        return False

    def _detach_surface_and_release_texture_worker(self, surface_texture):
        try:
            self._detach_surface_worker()
            if self.session_id != 0 or self.surface is not None or not self.surface_detached:
                raise RuntimeError(
                    "EGL detach was not confirmed; retaining SurfaceTexture for safe cleanup")
            surface_texture.release()
            self.surface_texture = None
            self.surface_width = 0
            self.surface_height = 0
            self.log("SurfaceTexture release PASS: EGL detached before manual release")
        except Exception as error:
            self.log("SurfaceTexture release FAILED: " + str(error))
            raise

    def _attach_and_render(self, surface_texture, width, height):
        if self.closed:
            return
        self.log("Attaching renderer to Surface")
        if self.session_id > 0 or self.surface is not None:
            self._detach_surface_worker()
        self.surface_texture = surface_texture
        self.surface_width = int(width)
        self.surface_height = int(height)
        Surface = _J("android.view.Surface")
        surface = Surface(surface_texture)
        try:
            attached = int(self._future("attach_surface", Integer(self.renderer_id), surface))
            if attached <= 0:
                raise RuntimeError("EGL Surface attach failed")
            self.surface = surface
            self.session_id = attached
            self.surface_detached = False
            self.log("Surface attached; session_id=" + str(self.session_id))
            self.texture_id = int(self._future("create_texture", Integer(self.renderer_id)))
            if self.texture_id <= 0:
                raise RuntimeError("GPU texture allocation failed")
            if self.bitmap is None:
                self.bitmap = self._make_test_bitmap(self.texture_size)
            uploaded = bool(self._future("upload_bitmap", Integer(self.renderer_id),
                                         Long(self.texture_id), self.bitmap))
            if not uploaded:
                raise RuntimeError("Test texture upload failed")
            self.log("Test texture uploaded: texture_id=%d size=%dx%d pattern=calibration-8x8-v3" % (self.texture_id, self.texture_size, self.texture_size))
            self.set_status("GLES готов. Активный эффект: " + self.effect)
            self._render()
            self.surface_ready.set()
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
        # Always restore the original calibration image before changing radius.
        # blur_texture operates in-place and runs the Engine's separable GPU passes;
        # uploading the source prevents cumulative blur across slider updates.
        uploaded = bool(self._future("upload_bitmap", Integer(self.renderer_id),
                                     Long(self.blur_texture_id), self.bitmap))
        if not uploaded:
            raise RuntimeError("Gaussian blur source upload failed: " + self._read_last_error())
        radius = int(self.blur_radius)
        blurred = bool(self._future("blur_texture", Integer(self.renderer_id),
                                    Long(self.blur_texture_id), Integer(radius)))
        if not blurred:
            raise RuntimeError("Gaussian blur failed: " + self._read_last_error())
        self.blur_ready = True
        self.log("Gaussian blur completed: texture_id=%d radius=%d passes=separable-engine" %
                 (self.blur_texture_id, radius))

    def _prepare_effects_chain(self):
        if self.effects_output_target_id <= 0:
            self.effects_output_target_id = int(self._future(
                "create_render_target", Integer(self.renderer_id), Integer(self.texture_size), Integer(self.texture_size)))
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
                "create_render_target", Integer(self.renderer_id), Integer(self.texture_size), Integer(self.texture_size)))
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

    def _custom_shader_metadata_arrays(self):
        Array = _J("java.lang.reflect.Array")
        names = Array.newInstance(_J("java.lang.String"), 1)
        types = Array.newInstance(Integer.TYPE, 1)
        defaults = Array.newInstance(Float.TYPE, 4)
        minimums = Array.newInstance(Float.TYPE, 4)
        maximums = Array.newInstance(Float.TYPE, 4)
        integer_defaults = Array.newInstance(Integer.TYPE, 1)
        integer_minimums = Array.newInstance(Integer.TYPE, 1)
        integer_maximums = Array.newInstance(Integer.TYPE, 1)
        flags = Array.newInstance(Integer.TYPE, 1)
        Array.set(names, 0, String("amount"))
        Array.setInt(types, 0, 0)  # Float
        Array.setFloat(defaults, 0, 0.5)
        Array.setFloat(minimums, 0, 0.0)
        Array.setFloat(maximums, 0, 1.0)
        Array.setInt(integer_defaults, 0, 0)
        Array.setInt(integer_minimums, 0, 0)
        Array.setInt(integer_maximums, 0, 0)
        Array.setInt(flags, 0, 3)  # Inclusive float minimum and maximum.
        return (names, types, defaults, minimums, maximums,
                integer_defaults, integer_minimums, integer_maximums, flags)

    def run_custom_shader_typed_parameter_test(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_typed_parameter_test)

    def _run_custom_shader_typed_parameter_test(self):
        if self.session_id <= 0 or self.texture_id <= 0 or self.surface_texture is None:
            with self.lock:
                self.texture_benchmark_running = False
            raise RuntimeError("Typed parameter test requires an attached TextureView Surface")

        shader_id = 0
        target_id = 0
        revision = 1
        completed = False
        executions = 0
        descriptor_name = "custom.shader_lab.typed_params"
        Array = _J("java.lang.reflect.Array")
        names = Array.newInstance(_J("java.lang.String"), 4)
        types = Array.newInstance(Integer.TYPE, 4)
        defaults = Array.newInstance(Float.TYPE, 16)
        minimums = Array.newInstance(Float.TYPE, 16)
        maximums = Array.newInstance(Float.TYPE, 16)
        integer_defaults = Array.newInstance(Integer.TYPE, 4)
        integer_minimums = Array.newInstance(Integer.TYPE, 4)
        integer_maximums = Array.newInstance(Integer.TYPE, 4)
        flags = Array.newInstance(Integer.TYPE, 4)

        parameter_names = ("amount", "mode", "offset", "tint")
        parameter_types = (0, 1, 2, 3)  # Float, Int, Vec2, Vec4.
        float_defaults = (0.5, 0.0, 0.0, 0.0,
                          0.0, 0.0, 0.0, 0.0,
                          0.0, 0.0, 0.0, 0.0,
                          1.0, 1.0, 1.0, 1.0)
        float_mins = (0.0, 0.0, 0.0, 0.0,
                      0.0, 0.0, 0.0, 0.0,
                      -0.25, -0.25, 0.0, 0.0,
                      0.0, 0.0, 0.0, 0.0)
        float_maxs = (1.0, 0.0, 0.0, 0.0,
                      0.0, 0.0, 0.0, 0.0,
                      0.25, 0.25, 0.0, 0.0,
                      1.0, 1.0, 1.0, 1.0)
        integer_defaults_values = (0, 1, 0, 0)
        integer_mins = (0, 0, 0, 0)
        integer_maxs = (0, 3, 0, 0)
        parameter_flags = (3, 12, 3, 3)

        for index, name in enumerate(parameter_names):
            Array.set(names, index, String(name))
            Array.setInt(types, index, parameter_types[index])
            Array.setInt(integer_defaults, index, integer_defaults_values[index])
            Array.setInt(integer_minimums, index, integer_mins[index])
            Array.setInt(integer_maximums, index, integer_maxs[index])
            Array.setInt(flags, index, parameter_flags[index])
        for index, value in enumerate(float_defaults):
            Array.setFloat(defaults, index, float(value))
            Array.setFloat(minimums, index, float(float_mins[index]))
            Array.setFloat(maximums, index, float(float_maxs[index]))

        def make_snapshot(amount, mode, offset_x, offset_y, tint):
            snapshot_types = Array.newInstance(Integer.TYPE, 4)
            snapshot_floats = Array.newInstance(Float.TYPE, 16)
            snapshot_integers = Array.newInstance(Integer.TYPE, 4)
            for index, value in enumerate(parameter_types):
                Array.setInt(snapshot_types, index, value)
            float_values = (amount, 0.0, 0.0, 0.0,
                            0.0, 0.0, 0.0, 0.0,
                            offset_x, offset_y, 0.0, 0.0,
                            tint[0], tint[1], tint[2], tint[3])
            integer_values = (0, mode, 0, 0)
            for index, value in enumerate(float_values):
                Array.setFloat(snapshot_floats, index, float(value))
            for index, value in enumerate(integer_values):
                Array.setInt(snapshot_integers, index, int(value))
            return snapshot_types, snapshot_floats, snapshot_integers

        def execute_snapshot(snapshot, label):
            nonlocal executions
            if snapshot is None:
                result = bool(self._future(
                    "execute_custom_shader", Integer(self.renderer_id), Long(self.texture_id),
                    Long(target_id), Long(shader_id), Integer(revision), None, None, None))
            else:
                result = bool(self._future(
                    "execute_custom_shader", Integer(self.renderer_id), Long(self.texture_id),
                    Long(target_id), Long(shader_id), Integer(revision),
                    snapshot[0], snapshot[1], snapshot[2]))
            if not result:
                raise RuntimeError(label + " execution rejected unexpectedly: " + self._read_last_error())
            executions += 1
            self.log("TYPED GLSL EXECUTION PASS: case=%s execution=%d" % (label, executions))

        try:
            self.log("Typed GLSL Parameters test started: types=Float,Int,Vec2,Vec4")
            target_id = int(self._future(
                "create_render_target", Integer(self.renderer_id),
                Integer(self.texture_size), Integer(self.texture_size)))
            if target_id <= 0:
                raise RuntimeError("Typed parameter output target allocation failed: " + self._read_last_error())

            shader_id = int(self._future(
                "register_custom_shader", Integer(self.renderer_id), String(descriptor_name),
                Integer(revision), String(_TYPED_PARAMS_GLES2_SOURCE),
                String(_TYPED_PARAMS_GLES3_SOURCE), names, types, defaults, minimums,
                maximums, integer_defaults, integer_minimums, integer_maximums, flags))
            if shader_id <= 0:
                raise RuntimeError("Typed descriptor registration failed: " + self._read_last_error())
            if not bool(self._future(
                    "has_custom_shader", Integer(self.renderer_id), Long(shader_id), Integer(revision))):
                raise RuntimeError("Typed descriptor lookup failed after registration")
            self.log("TYPED GLSL DESCRIPTOR REGISTERED: id=%d revision=%d parameters=4 types=Float,Int,Vec2,Vec4" %
                     (shader_id, revision))

            execute_snapshot(None, "descriptor_defaults")
            execute_snapshot(make_snapshot(0.65, 2, 0.10, -0.10, (0.8, 1.0, 0.7, 1.0)), "explicit_values")
            execute_snapshot(make_snapshot(1.0, 3, 0.25, -0.25, (0.0, 1.0, 0.5, 1.0)), "inclusive_boundaries")

            out_of_range = make_snapshot(1.25, 2, 0.0, 0.0, (1.0, 1.0, 1.0, 1.0))
            if bool(self._future(
                    "execute_custom_shader", Integer(self.renderer_id), Long(self.texture_id),
                    Long(target_id), Long(shader_id), Integer(revision),
                    out_of_range[0], out_of_range[1], out_of_range[2])):
                raise RuntimeError("Out-of-range Float snapshot was accepted")
            self.log("TYPED GLSL RANGE REJECTION PASS: case=amount_above_max rejected=true diagnostic=%s" %
                     self._read_last_error())

            wrong_type = make_snapshot(0.5, 1, 0.0, 0.0, (1.0, 1.0, 1.0, 1.0))
            Array.setInt(wrong_type[0], 1, 0)  # Float supplied where Int is declared.
            if bool(self._future(
                    "execute_custom_shader", Integer(self.renderer_id), Long(self.texture_id),
                    Long(target_id), Long(shader_id), Integer(revision),
                    wrong_type[0], wrong_type[1], wrong_type[2])):
                raise RuntimeError("Mismatched Int parameter type was accepted")
            self.log("TYPED GLSL TYPE REJECTION PASS: case=mode_expected_Int_received_Float rejected=true diagnostic=%s" %
                     self._read_last_error())

            begun = bool(self._future("frame_begin", Integer(self.renderer_id),
                                      Float(0.035), Float(0.045), Float(0.065), Float(1.0)))
            if not begun:
                raise RuntimeError("Typed parameter preview frame_begin failed: " + self._read_last_error())
            drawn = False
            draw_error = None
            try:
                drawn = bool(self._future(
                    "draw_texture_tint", Integer(self.renderer_id), Long(target_id),
                    Float(0.0), Float(0.0), Float(1.0), Float(1.0), Float(0.0), Float(1.0),
                    Float(1.0), Float(1.0), Float(1.0), Float(1.0)))
                if not drawn:
                    draw_error = self._read_last_error()
            finally:
                presented = bool(self._future("frame_end", Integer(self.renderer_id)))
            if not drawn or not presented:
                raise RuntimeError("Typed parameter preview presentation failed: draw=%s present=%s error=%s" %
                                   (str(drawn), str(presented), str(draw_error)))
            if not bool(self._future(
                    "has_custom_shader", Integer(self.renderer_id), Long(shader_id), Integer(revision))):
                raise RuntimeError("Typed descriptor disappeared before cleanup")
            completed = True
        except Exception as error:
            self.plugin.log_exception("Typed GLSL Parameters failed", error)
            self.set_status("Typed GLSL Parameters · FAIL")
        finally:
            cleanup_ok = True
            if shader_id > 0:
                try:
                    released = bool(self._future(
                        "unregister_custom_shader", Integer(self.renderer_id), Long(shader_id)))
                    absent = not bool(self._future(
                        "has_custom_shader", Integer(self.renderer_id), Long(shader_id), Integer(revision)))
                    cleanup_ok = cleanup_ok and released and absent
                    self.log("TYPED GLSL DESCRIPTOR CLEANUP: id=%d released=%s absent=%s" %
                             (shader_id, str(released), str(absent)))
                except Exception as error:
                    cleanup_ok = False
                    self.log("WARNING: typed descriptor cleanup failed: " + str(error))
            if target_id > 0:
                try:
                    released = bool(self._future(
                        "delete_texture", Integer(self.renderer_id), Long(target_id)))
                    cleanup_ok = cleanup_ok and released
                    self.log("TYPED GLSL TARGET CLEANUP: id=%d released=%s" %
                             (target_id, str(released)))
                except Exception as error:
                    cleanup_ok = False
                    self.log("WARNING: typed target cleanup failed: " + str(error))
            if self.session_id > 0 and not self.closed:
                try:
                    self._render()
                except Exception as error:
                    cleanup_ok = False
                    self.log("WARNING: preview restoration after typed parameter test failed: " + str(error))
            with self.lock:
                self.texture_benchmark_running = False
            if completed and cleanup_ok:
                self.log("TYPED GLSL PARAMETERS PASS: registered=1 parameter_types=4 defaults=PASS explicit_snapshots=2 inclusive_bounds=PASS rejected_out_of_range=true rejected_type_mismatch=true executions=%d descriptor_released=true target_released=true" %
                         executions)
                self.set_status("Typed GLSL Parameters · PASS")
            else:
                self.log("TYPED GLSL PARAMETERS INCOMPLETE: completed=%s cleanup_ok=%s" %
                         (str(completed), str(cleanup_ok)))
                self.set_status("Typed GLSL Parameters · FAIL")

    def _register_custom_shader_worker(self):
        if self.closed or self.session_id <= 0:
            return False
        sources = (str(self.custom_shader_gles2_source), str(self.custom_shader_gles3_source))
        if self.custom_shader_id > 0 and sources == self.custom_shader_registered_sources:
            if bool(self._future("has_custom_shader", Integer(self.renderer_id),
                                 Long(self.custom_shader_id), Integer(self.custom_shader_revision))):
                return True
            self.custom_shader_id = 0
            self.custom_shader_registered_sources = None

        metadata = self._custom_shader_metadata_arrays()
        revision = self.custom_shader_revision + 1
        registered_id = int(self._future(
            "register_custom_shader", Integer(self.renderer_id), String(_CUSTOM_SHADER_ID),
            Integer(revision), String(sources[0]), String(sources[1]), *metadata))
        if registered_id <= 0:
            raise RuntimeError("Custom GLSL registration failed: " + self._read_last_error())
        if not bool(self._future("has_custom_shader", Integer(self.renderer_id),
                                 Long(registered_id), Integer(revision))):
            try:
                self._future("unregister_custom_shader", Integer(self.renderer_id), Long(registered_id))
            except Exception:
                pass
            raise RuntimeError("Custom GLSL registration lookup failed: " + self._read_last_error())

        old_id = self.custom_shader_id
        self.custom_shader_id = registered_id
        self.custom_shader_revision = revision
        self.custom_shader_registered_sources = sources
        if old_id > 0 and old_id != registered_id:
            if not bool(self._future("unregister_custom_shader", Integer(self.renderer_id), Long(old_id))):
                self.log("WARNING: previous custom shader descriptor could not be released")
        self.log("Custom GLSL registered: id=%d revision=%d parameters=1 profile=GLES2+GLES3" %
                 (registered_id, revision))
        self.set_status("Custom GLSL зарегистрирован · revision " + str(revision))
        return True

    def load_sepia_vignette_preset(self):
        self.log("Custom GLSL preset selected: sepia_vignette")
        self.set_custom_shader_sources(_CUSTOM_SEPIA_GLES2_SOURCE, _CUSTOM_SEPIA_GLES3_SOURCE)
        with self.lock:
            self.custom_shader_amount = 1.0
        if self.custom_shader_seekbar is not None:
            self.custom_shader_seekbar.setProgress(100)
        if self.custom_shader_value_label is not None:
            self.custom_shader_value_label.setText(String("1.00"))
        self.set_custom_shader_amount(1.0)


    def run_custom_shader_profile_probe(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_profile_probe)

    def _run_custom_shader_profile_probe(self):
        if self.session_id <= 0 or self.texture_id <= 0 or self.surface_texture is None:
            with self.lock:
                self.texture_benchmark_running = False
            raise RuntimeError("GLES Profile Probe requires an attached TextureView Surface")

        original_sources = (self.custom_shader_gles2_source,
                            self.custom_shader_gles3_source)
        original_amount = float(self.custom_shader_amount)
        original_effect = self.effect
        original_shader_was_registered = self.custom_shader_id > 0
        completed = False
        cycles = 2
        total_executions = 0

        self.log("GLES Profile Probe started: cycles=%d GLES2_marker=red_channel GLES3_marker=green_channel" %
                 cycles)
        try:
            if self.custom_shader_id > 0:
                self._unregister_custom_shader_worker()

            self.custom_shader_gles2_source = _PROFILE_PROBE_GLES2_SOURCE
            self.custom_shader_gles3_source = _PROFILE_PROBE_GLES3_SOURCE
            self.custom_shader_amount = 1.0
            with self.lock:
                self.effect = "custom_shader"

            for cycle in range(1, cycles + 1):
                if self.custom_shader_id > 0:
                    self._unregister_custom_shader_worker()
                if not self._register_custom_shader_worker():
                    raise RuntimeError("GLES profile marker descriptor registration failed")

                shader_id = int(self.custom_shader_id)
                revision = int(self.custom_shader_revision)
                before_execution = int(self.custom_shader_execution_count)
                self._render()
                execution_delta = int(self.custom_shader_execution_count) - before_execution
                if execution_delta != 1:
                    raise RuntimeError("Profile marker execution count mismatch: expected=1 actual=%d" %
                                       execution_delta)
                if self.custom_shader_target_id <= 0:
                    raise RuntimeError("Profile marker output target was not created")
                if self.custom_shader_last_executed_amount is None or abs(
                        float(self.custom_shader_last_executed_amount) - 1.0) > 0.0001:
                    raise RuntimeError("Profile marker parameter was not applied")
                present = bool(self._future(
                    "has_custom_shader", Integer(self.renderer_id),
                    Long(shader_id), Integer(revision)))
                if not present:
                    raise RuntimeError("Profile marker descriptor disappeared before release")

                total_executions += execution_delta
                self.log("GLES PROFILE PROBE CYCLE %d/%d PASS: descriptor=%d revision=%d render_executions=%d target=%d" %
                         (cycle, cycles, shader_id, revision, execution_delta,
                          self.custom_shader_target_id))
                if cycle == cycles:
                    self.set_status("GLES Profile Probe · GLES2 red / GLES3 green")
                    time.sleep(2.0)

                self._unregister_custom_shader_worker()
                still_present = bool(self._future(
                    "has_custom_shader", Integer(self.renderer_id),
                    Long(shader_id), Integer(revision)))
                if still_present:
                    raise RuntimeError("Profile marker descriptor remained registered after release")
                self.log("GLES PROFILE PROBE RELEASE %d/%d PASS: descriptor=%d absent=true" %
                         (cycle, cycles, shader_id))

            completed = True
            self.log("GLES PROFILE PROBE PASS: cycles=%d executions=%d descriptor_releases=%d " 
                     "GLES2_marker=red_channel GLES3_marker=green_channel active_profile=visual_confirmation_required" %
                     (cycles, total_executions, cycles))
        finally:
            try:
                if self.custom_shader_id > 0:
                    self._unregister_custom_shader_worker()
                self.custom_shader_gles2_source = original_sources[0]
                self.custom_shader_gles3_source = original_sources[1]
                self.custom_shader_amount = original_amount
                with self.lock:
                    self.effect = original_effect
                if self.session_id > 0 and (
                        original_effect == "custom_shader" or original_shader_was_registered):
                    self._register_custom_shader_worker()
                if self.session_id > 0:
                    self._render()
            except Exception as cleanup_error:
                self.log("WARNING: GLES Profile Probe state restoration failed: " + str(cleanup_error))
            with self.lock:
                self.texture_benchmark_running = False
            if not completed:
                self.log("GLES PROFILE PROBE INCOMPLETE: inspect the first ERROR above")


    def run_custom_shader_profile_branch_gate(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_profile_branch_gate)

    def _run_custom_shader_profile_branch_gate(self):
        if self.session_id <= 0 or self.texture_id <= 0:
            with self.lock:
                self.texture_benchmark_running = False
            raise RuntimeError("GLES Profile Branch Gate requires an attached GLES session")

        original_sources = (self.custom_shader_gles2_source,
                            self.custom_shader_gles3_source)
        original_amount = float(self.custom_shader_amount)
        original_effect = self.effect
        original_shader_was_registered = self.custom_shader_id > 0
        selected_profiles = []
        completed = False
        self.log("GLES Profile Branch Gate started: two mutually exclusive shader-source trials")

        invalid_gles2 = """precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
void main() {
    gl_FragColor = vec4(wlc_profile_gate_undefined_symbol, 0.0, 0.0, 1.0);
}
"""
        invalid_gles3 = """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
out vec4 fragColor;
void main() {
    fragColor = vec4(wlc_profile_gate_undefined_symbol, 0.0, 0.0, 1.0);
}
"""
        trials = (
            ("GLES2", _PROFILE_PROBE_GLES2_SOURCE, invalid_gles3),
            ("GLES3", invalid_gles2, _PROFILE_PROBE_GLES3_SOURCE),
        )

        try:
            if self.custom_shader_id > 0:
                self._unregister_custom_shader_worker()
            self.custom_shader_amount = 1.0
            with self.lock:
                self.effect = "custom_shader"

            for candidate, source2, source3 in trials:
                self.custom_shader_gles2_source = source2
                self.custom_shader_gles3_source = source3
                registered_id = 0
                registered_revision = 0
                try:
                    if not self._register_custom_shader_worker():
                        raise RuntimeError("Profile branch gate descriptor registration failed")
                    registered_id = int(self.custom_shader_id)
                    registered_revision = int(self.custom_shader_revision)
                    before_execution = int(self.custom_shader_execution_count)
                    try:
                        self._render()
                    except Exception as error:
                        error_text = str(error)
                        native_error = self._read_last_error()
                        diagnostic = (error_text + " " + native_error).lower()
                        if "compil" not in diagnostic and "link" not in diagnostic:
                            raise RuntimeError(
                                "Profile branch gate encountered a non-compile failure "
                                "for %s: %s; native=%s" %
                                (candidate, error_text, native_error))
                        self.log(
                            "GLES PROFILE BRANCH GATE candidate=%s outcome=REJECTED "
                            "reason=inactive_profile_shader_compile_or_link_failure "
                            "error=%s native=%s" %
                            (candidate, error_text, native_error))
                    else:
                        execution_delta = (
                            int(self.custom_shader_execution_count) - before_execution)
                        if execution_delta != 1:
                            raise RuntimeError(
                                "Profile branch gate execution count mismatch for %s: %d" %
                                (candidate, execution_delta))
                        if (self.custom_shader_last_executed_amount is None
                                or abs(float(self.custom_shader_last_executed_amount) - 1.0) > 0.0001):
                            raise RuntimeError(
                                "Profile branch gate parameter mismatch for " + candidate)
                        if self.custom_shader_target_id <= 0:
                            raise RuntimeError(
                                "Profile branch gate output target missing for " + candidate)
                        selected_profiles.append(candidate)
                        self.log(
                            "GLES PROFILE BRANCH GATE candidate=%s outcome=SELECTED "
                            "render_executions=1 marker=%s" %
                            (candidate, "red" if candidate == "GLES2" else "green"))
                        self.set_status("GLES Profile Branch Gate · " + candidate)
                        time.sleep(1.0)
                finally:
                    if self.custom_shader_id > 0:
                        self._unregister_custom_shader_worker()
                    if registered_id > 0:
                        still_present = bool(self._future(
                            "has_custom_shader", Integer(self.renderer_id),
                            Long(registered_id), Integer(registered_revision)))
                        if still_present:
                            raise RuntimeError(
                                "Profile branch gate descriptor remained after release: " +
                                candidate)
                        self.log(
                            "GLES PROFILE BRANCH GATE RELEASE PASS: candidate=%s "
                            "descriptor=%d absent=true" % (candidate, registered_id))

            if len(selected_profiles) != 1:
                raise RuntimeError(
                    "Profile branch gate is ambiguous: selected_profiles=%s; expected exactly one" %
                    repr(selected_profiles))
            completed = True
            selected = selected_profiles[0]
            self.log(
                "GLES PROFILE BRANCH GATE PASS: selected_profile=%s "
                "exclusive_source_execution=true opposite_source_rejected=true "
                "descriptor_releases=2" % selected)
            self.set_status("GLES Profile Branch Gate PASS · " + selected)
        finally:
            try:
                if self.custom_shader_id > 0:
                    self._unregister_custom_shader_worker()
                self.custom_shader_gles2_source = original_sources[0]
                self.custom_shader_gles3_source = original_sources[1]
                self.custom_shader_amount = original_amount
                with self.lock:
                    self.effect = original_effect
                if self.session_id > 0 and (
                        original_effect == "custom_shader" or original_shader_was_registered):
                    self._register_custom_shader_worker()
                if self.session_id > 0:
                    self._render()
                self.log(
                    "GLES Profile Branch Gate restoration PASS: "
                    "original_sources_restored=true original_effect=%s" % original_effect)
            except Exception as cleanup_error:
                completed = False
                self.log(
                    "WARNING: GLES Profile Branch Gate restoration failed: " +
                    str(cleanup_error))
            with self.lock:
                self.texture_benchmark_running = False
            if not completed:
                self.log(
                    "GLES PROFILE BRANCH GATE INCOMPLETE: inspect the first ERROR above")

    def _run_isolated_glsl100_pbuffer_probe(self):
        EGL14 = _J("android.opengl.EGL14")
        GLES20 = _J("android.opengl.GLES20")
        Array = _J("java.lang.reflect.Array")
        IntegerClass = _J("java.lang.Integer")
        FloatClass = _J("java.lang.Float")
        ByteBuffer = _J("java.nio.ByteBuffer")
        ByteOrder = _J("java.nio.ByteOrder")
        egl_display = None
        egl_context = None
        egl_surface = None
        vertex_shader = 0
        fragment_shader = 0
        program = 0
        egl_current = False

        def int_array(values):
            result = Array.newInstance(IntegerClass.TYPE, len(values))
            for index, value in enumerate(values):
                Array.setInt(result, index, int(value))
            return result

        def compile_shader(shader_type, source, label):
            shader = int(GLES20.glCreateShader(shader_type))
            if shader <= 0:
                raise RuntimeError(label + " glCreateShader failed")
            GLES20.glShaderSource(shader, source)
            GLES20.glCompileShader(shader)
            status = Array.newInstance(IntegerClass.TYPE, 1)
            GLES20.glGetShaderiv(shader, GLES20.GL_COMPILE_STATUS, status, 0)
            if Array.getInt(status, 0) == 0:
                info = str(GLES20.glGetShaderInfoLog(shader))
                GLES20.glDeleteShader(shader)
                raise RuntimeError(label + " compile failed: " + info)
            return shader

        try:
            egl_display = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY)
            if egl_display is None or egl_display == EGL14.EGL_NO_DISPLAY:
                raise RuntimeError("Isolated EGL probe could not obtain the default display")
            # Engine already initialized this process display. Never eglTerminate it:
            # that would invalidate the Engine's active context.
            configs = Array.newInstance(_J("android.opengl.EGLConfig"), 1)
            config_count = Array.newInstance(IntegerClass.TYPE, 1)
            config_attributes = int_array((
                EGL14.EGL_RED_SIZE, 8, EGL14.EGL_GREEN_SIZE, 8,
                EGL14.EGL_BLUE_SIZE, 8, EGL14.EGL_ALPHA_SIZE, 8,
                EGL14.EGL_RENDERABLE_TYPE, EGL14.EGL_OPENGL_ES2_BIT,
                EGL14.EGL_SURFACE_TYPE, EGL14.EGL_PBUFFER_BIT, EGL14.EGL_NONE,
            ))
            chosen = bool(EGL14.eglChooseConfig(
                egl_display, config_attributes, 0, configs, 0, 1, config_count, 0))
            if not chosen or Array.getInt(config_count, 0) < 1:
                raise RuntimeError("Isolated EGL probe found no GLES2 pbuffer config")
            config = Array.get(configs, 0)
            context_attributes = int_array((
                EGL14.EGL_CONTEXT_CLIENT_VERSION, 2, EGL14.EGL_NONE,
            ))
            egl_context = EGL14.eglCreateContext(
                egl_display, config, EGL14.EGL_NO_CONTEXT, context_attributes, 0)
            if egl_context is None or egl_context == EGL14.EGL_NO_CONTEXT:
                raise RuntimeError("Isolated EGL client-version-2 context creation failed: 0x%x" %
                                   int(EGL14.eglGetError()))
            surface_attributes = int_array((
                EGL14.EGL_WIDTH, 4, EGL14.EGL_HEIGHT, 4, EGL14.EGL_NONE,
            ))
            egl_surface = EGL14.eglCreatePbufferSurface(
                egl_display, config, surface_attributes, 0)
            if egl_surface is None or egl_surface == EGL14.EGL_NO_SURFACE:
                raise RuntimeError("Isolated EGL pbuffer creation failed: 0x%x" %
                                   int(EGL14.eglGetError()))
            if not bool(EGL14.eglMakeCurrent(
                    egl_display, egl_surface, egl_surface, egl_context)):
                raise RuntimeError("Isolated EGL make-current failed: 0x%x" %
                                   int(EGL14.eglGetError()))
            egl_current = True

            client_version = Array.newInstance(IntegerClass.TYPE, 1)
            if not bool(EGL14.eglQueryContext(
                    egl_display, egl_context, EGL14.EGL_CONTEXT_CLIENT_VERSION,
                    client_version, 0)):
                raise RuntimeError("Isolated EGL context-version query failed: 0x%x" %
                                   int(EGL14.eglGetError()))
            actual_client_version = int(Array.getInt(client_version, 0))
            if actual_client_version != 2:
                raise RuntimeError("Isolated EGL context version mismatch: expected=2 actual=%d" %
                                   actual_client_version)

            gl_version = str(GLES20.glGetString(GLES20.GL_VERSION))
            glsl_version = str(GLES20.glGetString(GLES20.GL_SHADING_LANGUAGE_VERSION))
            vertex_shader = compile_shader(
                GLES20.GL_VERTEX_SHADER, _GLSL100_PROBE_VERTEX_SOURCE, "GLSL ES 1.00 vertex")
            fragment_shader = compile_shader(
                GLES20.GL_FRAGMENT_SHADER, _GLSL100_PROBE_FRAGMENT_SOURCE, "GLSL ES 1.00 fragment")
            program = int(GLES20.glCreateProgram())
            if program <= 0:
                raise RuntimeError("GLSL ES 1.00 program creation failed")
            GLES20.glAttachShader(program, vertex_shader)
            GLES20.glAttachShader(program, fragment_shader)
            GLES20.glBindAttribLocation(program, 0, "aPosition")
            GLES20.glLinkProgram(program)
            link_status = Array.newInstance(IntegerClass.TYPE, 1)
            GLES20.glGetProgramiv(program, GLES20.GL_LINK_STATUS, link_status, 0)
            if Array.getInt(link_status, 0) == 0:
                raise RuntimeError("GLSL ES 1.00 program link failed: " +
                                   str(GLES20.glGetProgramInfoLog(program)))

            GLES20.glViewport(0, 0, 4, 4)
            GLES20.glClearColor(0.0, 0.0, 0.0, 1.0)
            GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
            GLES20.glUseProgram(program)
            position = int(GLES20.glGetAttribLocation(program, "aPosition"))
            if position < 0:
                raise RuntimeError("GLSL ES 1.00 aPosition attribute was not linked")
            vertex_values = Array.newInstance(FloatClass.TYPE, 6)
            for index, value in enumerate((-1.0, -1.0, 3.0, -1.0, -1.0, 3.0)):
                Array.setFloat(vertex_values, index, float(value))
            vertices = ByteBuffer.allocateDirect(24).order(
                ByteOrder.nativeOrder()).asFloatBuffer()
            vertices.put(vertex_values)
            vertices.position(0)
            GLES20.glEnableVertexAttribArray(position)
            GLES20.glVertexAttribPointer(
                position, 2, GLES20.GL_FLOAT, False, 0, vertices)
            GLES20.glDrawArrays(GLES20.GL_TRIANGLES, 0, 3)
            GLES20.glFinish()

            pixel = ByteBuffer.allocateDirect(4)
            GLES20.glReadPixels(
                2, 2, 1, 1, GLES20.GL_RGBA, GLES20.GL_UNSIGNED_BYTE, pixel)
            rgba = tuple(int(pixel.get(index)) & 0xFF for index in range(4))
            gl_error = int(GLES20.glGetError())
            if gl_error != GLES20.GL_NO_ERROR:
                raise RuntimeError("GLSL ES 1.00 draw/readback GL error: 0x%x" % gl_error)
            if not (rgba[0] >= 240 and rgba[1] <= 8 and
                    rgba[2] <= 8 and rgba[3] >= 240):
                raise RuntimeError("GLSL ES 1.00 red pixel readback mismatch: rgba=%r" %
                                   (rgba,))
            self.log("GLES2 GLSL ES 1.00 PBUFFER PASS: requested_client_version=2 "
                     "actual_client_version=2 vertex_compile=PASS fragment_compile=PASS "
                     "program_link=PASS draw=PASS pixel_rgba=%d,%d,%d,%d "
                     "engine_shader_manager_not_used=true "
                     "GL_VERSION=%s GLSL_VERSION=%s gl_error=0x0" %
                     (rgba[0], rgba[1], rgba[2], rgba[3], gl_version, glsl_version))
            return True
        finally:
            if egl_current:
                try:
                    GLES20.glUseProgram(0)
                    if program > 0:
                        GLES20.glDeleteProgram(program)
                    if vertex_shader > 0:
                        GLES20.glDeleteShader(vertex_shader)
                    if fragment_shader > 0:
                        GLES20.glDeleteShader(fragment_shader)
                except Exception as cleanup_error:
                    self.log("WARNING: isolated GLSL pbuffer GL cleanup failed: " +
                             str(cleanup_error))
                try:
                    EGL14.eglMakeCurrent(
                        egl_display, EGL14.EGL_NO_SURFACE,
                        EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT)
                except Exception as cleanup_error:
                    self.log("WARNING: isolated GLSL pbuffer unbind failed: " +
                             str(cleanup_error))
            if egl_display is not None and egl_surface is not None and (
                    egl_surface != EGL14.EGL_NO_SURFACE):
                try:
                    EGL14.eglDestroySurface(egl_display, egl_surface)
                except Exception as cleanup_error:
                    self.log("WARNING: isolated GLSL pbuffer surface cleanup failed: " +
                             str(cleanup_error))
            if egl_display is not None and egl_context is not None and (
                    egl_context != EGL14.EGL_NO_CONTEXT):
                try:
                    EGL14.eglDestroyContext(egl_display, egl_context)
                except Exception as cleanup_error:
                    self.log("WARNING: isolated GLSL pbuffer context cleanup failed: " +
                             str(cleanup_error))

    def run_gles2_only_profile_probe(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_gles2_only_profile_probe)

    def _run_gles2_only_profile_probe(self):
        if self.session_id <= 0 or self.surface is None or self.surface_texture is None:
            with self.lock:
                self.texture_benchmark_running = False
            raise RuntimeError("GLES2-only Probe requires an attached TextureView Surface")

        original_sources = (self.custom_shader_gles2_source,
                            self.custom_shader_gles3_source)
        original_amount = float(self.custom_shader_amount)
        original_effect = self.effect
        original_shader_was_registered = self.custom_shader_id > 0
        if original_effect == "pipeline_preview":
            with self.lock:
                self.texture_benchmark_running = False
            raise RuntimeError(
                "GLES2-only Probe cannot preserve a generated Pipeline Preview; "
                "switch to another effect before running this diagnostic")

        completed = False
        self.log("GLES2-only Profile Probe started: forced_client_version=2 "
                 "engine_shader_manager=true inactive_GLES3_source_rejection=true")
        try:
            # Release every context-local resource before replacing the automatic
            # GLES3 session. CPU-side source/settings are restored after reattach.
            self._delete_texture_worker()
            detached = bool(self._future("detach_surface", Integer(self.renderer_id)))
            if not detached:
                raise RuntimeError("Unable to detach the automatic GLES session")
            self.session_id = 0
            self.surface_detached = True
            self.log("GLES2-only Probe: automatic EGL session detached; renderer identity retained")

            attached = int(self._future(
                "attach_surface_gles2_diagnostic", Integer(self.renderer_id), self.surface))
            if attached <= 0:
                raise RuntimeError("Forced GLES2 EGL attach failed: " + self._read_last_error())
            self.session_id = attached
            self.surface_detached = False
            self.log("GLES2-only EGL session attached: session_id=%d requested_client_version=2" %
                     attached)

            context_info = str(self._future(
                "get_gles_context_info", Integer(self.renderer_id)))
            self.log("GLES2-only Engine context: " + context_info)
            if ("GL_VERSION=unavailable" in context_info
                    or "GL_SHADING_LANGUAGE_VERSION=unavailable" in context_info):
                raise RuntimeError("Forced GLES2 Engine context diagnostics are incomplete: " +
                                   context_info)
            if "shader_profile=GLES2" not in context_info:
                raise RuntimeError(
                    "Forced EGL client version 2 did not initialize the Engine Shader Manager "
                    "with the GLES2 profile: " + context_info)
            self.log("GLES2 ENGINE PROFILE VERIFIED: shader_profile=GLES2 "
                     "manager_profile_matches_context=true")

            self.texture_id = int(self._future("create_texture", Integer(self.renderer_id)))
            if self.texture_id <= 0:
                raise RuntimeError("GLES2 diagnostic source texture allocation failed")
            uploaded = bool(self._future(
                "upload_bitmap", Integer(self.renderer_id), Long(self.texture_id), self.bitmap))
            if not uploaded:
                raise RuntimeError("GLES2 diagnostic source texture upload failed: " +
                                   self._read_last_error())
            self.log("GLES2 source texture uploaded: texture_id=%d size=%dx%d" %
                     (self.texture_id, self.texture_size, self.texture_size))

            # The GLES2 variant is valid GLSL ES 1.00 and paints the output red.
            # The paired GLES3 variant is intentionally invalid on purpose: a
            # successful Engine execution proves the Shader Manager selected the
            # active GLES2 source rather than silently compiling the other branch.
            invalid_gles3_source = """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
void main() {
    gl_FragColor = vec4(0.0, 1.0, 0.0, 1.0);
}
"""
            self.custom_shader_gles2_source = _PROFILE_PROBE_GLES2_SOURCE
            self.custom_shader_gles3_source = invalid_gles3_source
            self.custom_shader_amount = 1.0
            with self.lock:
                self.effect = "custom_shader"

            if not self._register_custom_shader_worker():
                raise RuntimeError("GLES2 Engine Shader Manager descriptor registration failed")
            shader_id = int(self.custom_shader_id)
            shader_revision = int(self.custom_shader_revision)
            if shader_id <= 0 or not bool(self._future(
                    "has_custom_shader", Integer(self.renderer_id),
                    Long(shader_id), Integer(shader_revision))):
                raise RuntimeError("GLES2 Engine Shader Manager descriptor lookup failed")

            executions_before = int(self.custom_shader_execution_count)
            self._render()
            execution_delta = int(self.custom_shader_execution_count) - executions_before
            if execution_delta != 1:
                raise RuntimeError(
                    "GLES2 Engine Shader Manager execution count mismatch: expected=1 actual=%d" %
                    execution_delta)
            if self.custom_shader_target_id <= 0:
                raise RuntimeError("GLES2 Engine Shader Manager output Render Target is missing")
            if not bool(self._future(
                    "has_custom_shader", Integer(self.renderer_id),
                    Long(shader_id), Integer(shader_revision))):
                raise RuntimeError("GLES2 Engine Shader Manager descriptor disappeared after execution")

            self.log("GLES2 SHADER MANAGER EXECUTION PASS: profile=GLES2 "
                     "active_source=GLSL_ES_1_00 inactive_GLES3_source=deliberately_invalid "
                     "wrong_profile_rejected_by_compile_contract=true executions=1 "
                     "descriptor_registered=true output_target=true frame_presented=true")
            self.set_status("GLES2 Engine Shader Manager · PASS")

            # Retain the independent low-level pbuffer probe as a separate check;
            # it validates driver GLSL ES 1.00 support, not Engine Shader Manager.
            self._run_isolated_glsl100_pbuffer_probe()
            self.log("GLES2 EGL/GLSL 1.00 PROBE PASS: Engine forced attach=PASS "
                     "Engine Shader Manager execution=PASS "
                     "isolated_pbuffer_client_version=2 vertex_compile=PASS "
                     "fragment_compile=PASS link=PASS draw=PASS red_pixel_readback=PASS")
            completed = True
        finally:
            try:
                if self.session_id > 0:
                    self._delete_texture_worker()
                    detached = bool(self._future("detach_surface", Integer(self.renderer_id)))
                    if not detached:
                        raise RuntimeError("GLES2 diagnostic EGL detach failed")
                    self.session_id = 0
                    self.surface_detached = True

                self.custom_shader_gles2_source = original_sources[0]
                self.custom_shader_gles3_source = original_sources[1]
                self.custom_shader_amount = original_amount
                with self.lock:
                    self.effect = original_effect

                if self.surface is not None and not self.closed:
                    restored = int(self._future(
                        "attach_surface", Integer(self.renderer_id), self.surface))
                    if restored <= 0:
                        raise RuntimeError("Automatic EGL session restoration failed: " +
                                           self._read_last_error())
                    self.session_id = restored
                    self.surface_detached = False
                    self.texture_id = int(self._future("create_texture", Integer(self.renderer_id)))
                    if self.texture_id <= 0:
                        raise RuntimeError("Restored source texture allocation failed")
                    uploaded = bool(self._future(
                        "upload_bitmap", Integer(self.renderer_id),
                        Long(self.texture_id), self.bitmap))
                    if not uploaded:
                        raise RuntimeError("Restored source texture upload failed")
                    if original_effect == "custom_shader" or original_shader_was_registered:
                        self._register_custom_shader_worker()
                    self._render()
                    self.log("GLES2-only Probe restoration PASS: automatic EGL session=%d "
                             "renderer_identity_preserved=true source_reuploaded=true "
                             "effect_restored=%s" % (restored, original_effect))
            except Exception as cleanup_error:
                completed = False
                self.log("WARNING: GLES2-only Probe cleanup/restoration failed: " +
                         str(cleanup_error))
            with self.lock:
                self.texture_benchmark_running = False
            if not completed:
                self.log("GLES2 ENGINE SHADER MANAGER PROBE INCOMPLETE: inspect the first ERROR above")

    def set_custom_shader_sources(self, gles2_source, gles3_source):
        source2 = str(gles2_source).strip()
        source3 = str(gles3_source).strip()
        if not source2 or not source3:
            raise ValueError("Оба GLSL-профиля должны содержать исходный код")
        if len(source2.encode("utf-8")) > 32768 or len(source3.encode("utf-8")) > 32768:
            raise ValueError("Размер каждого GLSL-профиля не должен превышать 32 KiB")
        with self.lock:
            if self.closed:
                return
            self.custom_shader_gles2_source = source2
            self.custom_shader_gles3_source = source3
            self.effect = "custom_shader"
        self.enqueue(self._register_custom_shader_worker)
        self.select_effect("custom_shader")
        self.log("Custom GLSL source updated from editor")

    def check_custom_shader(self):
        def check():
            if self.custom_shader_id <= 0:
                self.set_status("Custom GLSL ещё не зарегистрирован")
                return
            present = bool(self._future(
                "has_custom_shader", Integer(self.renderer_id),
                Long(self.custom_shader_id), Integer(self.custom_shader_revision)))
            self.log("Custom GLSL lookup: id=%d revision=%d present=%s" %
                     (self.custom_shader_id, self.custom_shader_revision, str(present)))
            self.set_status("Custom GLSL · " + ("зарегистрирован" if present else "не найден"))
        self.enqueue(check)

    def unregister_custom_shader(self):
        with self.lock:
            if self.closed:
                return
            self.effect = "normal"
        self.enqueue(self._unregister_custom_shader_worker)
        self.enqueue(self._render)

    def _unregister_custom_shader_worker(self):
        shader_id = self.custom_shader_id
        if shader_id <= 0 or self.session_id <= 0:
            self.custom_shader_id = 0
            self.custom_shader_registered_sources = None
            self.set_status("Custom GLSL не зарегистрирован")
            return
        released = bool(self._future(
            "unregister_custom_shader", Integer(self.renderer_id), Long(shader_id)))
        if not released:
            raise RuntimeError("Custom GLSL unregister failed: " + self._read_last_error())
        self.log("Custom GLSL unregistered: id=" + str(shader_id))
        self.custom_shader_id = 0
        self.custom_shader_registered_sources = None
        self.set_status("Custom GLSL регистрация снята")

    def _prepare_custom_shader(self):
        if self.custom_shader_target_id <= 0:
            self.custom_shader_target_id = int(self._future(
                "create_render_target", Integer(self.renderer_id), Integer(self.texture_size), Integer(self.texture_size)))
            if self.custom_shader_target_id <= 0:
                raise RuntimeError("Custom GLSL output Render Target allocation failed")
            self.log("Custom GLSL output target allocated: texture_id=" + str(
                self.custom_shader_target_id))
        if self.custom_shader_id <= 0:
            if not self._register_custom_shader_worker():
                raise RuntimeError("Custom GLSL registration did not complete")
        with self.lock:
            amount = float(self.custom_shader_amount)
        Array = _J("java.lang.reflect.Array")
        types = Array.newInstance(Integer.TYPE, 1)
        floats = Array.newInstance(Float.TYPE, 4)
        integers = Array.newInstance(Integer.TYPE, 1)
        Array.setInt(types, 0, 0)
        Array.setFloat(floats, 0, amount)
        Array.setFloat(floats, 1, 0.0)
        Array.setFloat(floats, 2, 0.0)
        Array.setFloat(floats, 3, 0.0)
        Array.setInt(integers, 0, 0)
        executed = bool(self._future(
            "execute_custom_shader", Integer(self.renderer_id), Long(self.texture_id),
            Long(self.custom_shader_target_id), Long(self.custom_shader_id),
            Integer(self.custom_shader_revision), types, floats, integers))
        if not executed:
            raise RuntimeError("Custom GLSL execution failed: " + self._read_last_error())
        with self.lock:
            self.custom_shader_execution_count += 1
            self.custom_shader_last_executed_amount = amount
        self.log("Custom GLSL pass completed: id=%d revision=%d amount=%.2f source=%d output=%d" %
                 (self.custom_shader_id, self.custom_shader_revision, amount,
                  self.texture_id, self.custom_shader_target_id))

    def _resize_texture_view_width_worker(self, fraction):
        if self.texture_view is None:
            raise RuntimeError("Pipeline resize soak requires an attached TextureView")
        fraction = float(fraction)
        if fraction <= 0.0 or fraction > 1.0:
            raise ValueError("TextureView width fraction must be in (0, 1]")
        previous_revision = int(self.surface_size_revision)
        self.surface_resize_error = None
        self.surface_resize_event.clear()

        def apply_resize():
            try:
                view = self.texture_view
                if view is None:
                    raise RuntimeError("TextureView disappeared during resize")
                parent = view.getParent()
                parent_width = int(parent.getWidth()) if parent is not None else int(view.getWidth())
                if parent_width <= 0:
                    raise RuntimeError("TextureView parent has no measured width")
                params = view.getLayoutParams()
                params.width = -1 if fraction >= 0.999 else max(1, int(parent_width * fraction))
                view.setLayoutParams(params)
            except Exception as error:
                self.surface_resize_error = str(error)
                self.surface_resize_event.set()

        run_on_ui_thread(apply_resize)
        if not self.surface_resize_event.wait(5.0):
            raise RuntimeError("Timed out waiting for TextureView Surface size callback")
        if self.surface_resize_error:
            raise RuntimeError("TextureView resize request failed: " + self.surface_resize_error)
        if int(self.surface_size_revision) <= previous_revision:
            raise RuntimeError("TextureView resize did not produce a new Surface size callback")
        return int(self.surface_width), int(self.surface_height)

    def run_custom_shader_pipeline_resize_soak(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_pipeline_resize_soak_worker)

    def _run_custom_shader_pipeline_resize_soak_worker(self):
        cycles = 12
        resize_plan = {
            3: 0.72,
            6: 0.88,
            9: 0.64,
            12: 1.0,
        }
        completed = 0
        resize_count = 0
        started = time.perf_counter()
        original_width = int(self.surface_width)
        original_height = int(self.surface_height)
        try:
            if self.session_id <= 0 or self.texture_id <= 0 or self.texture_view is None:
                raise RuntimeError("Pipeline Resize & Soak requires an attached GLES Surface")
            with self.lock:
                self.pipeline_resize_soak_active = True
            self.log("Shader Pipeline Resize & Soak started: cycles=%d passes=%d planned_surface_resizes=%d" %
                     (cycles, cycles * 3, len(resize_plan)))

            for cycle in range(1, cycles + 1):
                if cycle in resize_plan:
                    previous_width = int(self.surface_width)
                    width, height = self._resize_texture_view_width_worker(resize_plan[cycle])
                    if width == previous_width:
                        raise RuntimeError("Surface width did not change at resize cycle %d: width=%d" %
                                           (cycle, width))
                    resize_count += 1
                    self.log("PIPELINE SURFACE RESIZE %d/%d PASS: cycle=%d width=%d height=%d revision=%d" %
                             (resize_count, len(resize_plan), cycle, width, height,
                              self.surface_size_revision))
                    # The callback suppresses its ordinary queued render while
                    # this worker owns the test; present synchronously here.
                    self._render()

                previous_preview = int(self.pipeline_output_target_id)
                if not self._run_custom_shader_pipeline_validation(release_busy=False):
                    raise RuntimeError("Pipeline validation failed during soak cycle %d" % cycle)
                current_preview = int(self.pipeline_output_target_id)
                if current_preview <= 0 or current_preview == previous_preview:
                    raise RuntimeError("Soak cycle %d did not replace the previous preview target" % cycle)
                if not self.pipeline_last_cleanup_ok:
                    raise RuntimeError("Descriptor/temporary/previous-preview cleanup failed at cycle %d" % cycle)
                completed += 1
                self.log("PIPELINE SOAK CYCLE %d/%d PASS: passes=3 previous_preview=%d new_preview=%d cleanup_ok=true" %
                         (cycle, cycles, previous_preview, current_preview))

            if completed != cycles or resize_count != len(resize_plan):
                raise RuntimeError("Pipeline soak ended with incomplete cycle or resize counts")
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            self.log("SHADER PIPELINE RESIZE & SOAK PASS: cycles=%d passes=%d surface_resizes=%d preview_replacements=%d cleanup_ok=true elapsed_ms=%.2f final_surface=%dx%d" %
                     (completed, completed * 3, resize_count, completed, elapsed_ms,
                      self.surface_width, self.surface_height))
            self.set_status("Pipeline Resize & Soak · PASS")
        except Exception as error:
            self.plugin.log_exception("Shader Pipeline Resize & Soak FAILED", error)
            self.set_status("Pipeline Resize & Soak · FAIL")
        finally:
            # Restore the TextureView to its original match-parent width before
            # allowing the normal size callback to enqueue a render.
            if (self.texture_view is not None and self.session_id > 0 and
                    int(self.surface_width) != original_width):
                try:
                    self._resize_texture_view_width_worker(1.0)
                except Exception as error:
                    self.log("WARNING: TextureView width restore failed: " + str(error))
            with self.lock:
                self.pipeline_resize_soak_active = False
                self.texture_benchmark_running = False
            if self.session_id > 0 and not self.closed:
                try:
                    self._render()
                except Exception as error:
                    self.log("WARNING: final post-soak frame failed: " + str(error))
            self.log("Pipeline Resize & Soak cleanup: original_surface=%dx%d current_surface=%dx%d completed_cycles=%d" %
                     (original_width, original_height, self.surface_width, self.surface_height, completed))

    def run_custom_shader_pipeline_validation(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_pipeline_validation)

    def _run_custom_shader_pipeline_validation(self, inject_failure=False, release_busy=True):
        target_a = 0
        target_b = 0
        descriptors = []
        completed = False
        cleanup_ok = True
        if inject_failure:
            self.pipeline_injected_failure_observed = False
        original_effect = self.effect
        original_pipeline_target = self.pipeline_output_target_id
        if self.session_id <= 0 or self.texture_id <= 0:
            if release_busy:
                with self.lock:
                    self.texture_benchmark_running = False
            raise RuntimeError("Shader Pipeline Validation requires an attached GLES session")

        size = int(self.texture_size)
        self.log("Shader Pipeline Validation started: passes=3 ping_pong_targets=2 source_immutable=true format=RGBA8 size=%dx%d injected_failure=%s" %
                 (size, size, str(bool(inject_failure))))
        stages = (
            ("invert", "custom.shader_lab.pipeline.invert",
             """precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
void main() {
    vec4 source = texture2D(uTexture, vTexCoord);
    vec3 effected = vec3(1.0) - source.rgb;
    gl_FragColor = vec4(mix(source.rgb, effected, clamp(uParam_amount, 0.0, 1.0)), source.a);
}
""",
             """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
out vec4 fragColor;
void main() {
    vec4 source = texture(uTexture, vTexCoord);
    vec3 effected = vec3(1.0) - source.rgb;
    fragColor = vec4(mix(source.rgb, effected, clamp(uParam_amount, 0.0, 1.0)), source.a);
}
""", 0.85),
            ("sepia", "custom.shader_lab.pipeline.sepia",
             _CUSTOM_SEPIA_GLES2_SOURCE, _CUSTOM_SEPIA_GLES3_SOURCE, 0.75),
            ("grayscale", "custom.shader_lab.pipeline.grayscale",
             """precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
void main() {
    vec4 source = texture2D(uTexture, vTexCoord);
    float gray = dot(source.rgb, vec3(0.299, 0.587, 0.114));
    gl_FragColor = vec4(mix(source.rgb, vec3(gray), clamp(uParam_amount, 0.0, 1.0)), source.a);
}
""",
             """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
out vec4 fragColor;
void main() {
    vec4 source = texture(uTexture, vTexCoord);
    float gray = dot(source.rgb, vec3(0.299, 0.587, 0.114));
    fragColor = vec4(mix(source.rgb, vec3(gray), clamp(uParam_amount, 0.0, 1.0)), source.a);
}
""", 0.35),
        )
        try:
            target_a = int(self._future("create_render_target", Integer(self.renderer_id),
                                        Integer(size), Integer(size)))
            if target_a <= 0:
                raise RuntimeError("Pipeline ping-pong target A allocation failed: " + self._read_last_error())
            target_b = int(self._future("create_render_target", Integer(self.renderer_id),
                                        Integer(size), Integer(size)))
            if target_b <= 0:
                raise RuntimeError("Pipeline ping-pong target B allocation failed: " + self._read_last_error())
            if len({int(self.texture_id), target_a, target_b}) != 3:
                raise RuntimeError("Pipeline source and RGBA8 output targets must be distinct")
            self.log("Pipeline targets reserved: source=%d target_a=%d target_b=%d format=RGBA8 dimensions=%dx%d" %
                     (self.texture_id, target_a, target_b, size, size))

            for name, descriptor_name, source2, source3, amount in stages:
                metadata = self._custom_shader_metadata_arrays()
                descriptor_id = int(self._future(
                    "register_custom_shader", Integer(self.renderer_id),
                    String(descriptor_name), Integer(1), String(source2), String(source3), *metadata))
                if descriptor_id <= 0:
                    raise RuntimeError("Pipeline descriptor registration failed for %s: %s" %
                                       (name, self._read_last_error()))
                descriptors.append((name, descriptor_id, 1, amount))
                present = bool(self._future("has_custom_shader", Integer(self.renderer_id),
                                            Long(descriptor_id), Integer(1)))
                if not present:
                    raise RuntimeError("Pipeline descriptor lookup failed for " + name)
                self.log("Pipeline descriptor registered: pass=%s id=%d revision=1" %
                         (name, descriptor_id))

            source_id = int(self.texture_id)
            Array = _J("java.lang.reflect.Array")
            for index, (name, descriptor_id, revision, amount) in enumerate(descriptors):
                output_id = target_a if index in (0, 2) else target_b
                if source_id == output_id:
                    raise RuntimeError("Pipeline pass %s aliases its input and output" % name)
                types = Array.newInstance(Integer.TYPE, 1)
                floats = Array.newInstance(Float.TYPE, 4)
                integers = Array.newInstance(Integer.TYPE, 1)
                Array.setInt(types, 0, 0)
                Array.setFloat(floats, 0, float(amount))
                Array.setFloat(floats, 1, 0.0)
                Array.setFloat(floats, 2, 0.0)
                Array.setFloat(floats, 3, 0.0)
                Array.setInt(integers, 0, 0)
                execution_descriptor_id = 0 if inject_failure and index == 1 else descriptor_id
                if inject_failure and index == 1:
                    self.log("Injecting deterministic pass-2 rejection: descriptor_id=0 (Engine argument validation; no GL work expected)")
                started = time.perf_counter()
                try:
                    executed = bool(self._future(
                        "execute_custom_shader", Integer(self.renderer_id), Long(source_id),
                        Long(output_id), Long(execution_descriptor_id), Integer(revision),
                        types, floats, integers))
                except Exception as error:
                    elapsed = (time.perf_counter() - started) * 1000.0
                    error_text = str(error)
                    if (inject_failure and index == 1 and
                            ("InvocationTargetException" in error_text or
                             "Invalid custom shader execution or parameter snapshot" in error_text)):
                        self.pipeline_injected_failure_observed = True
                        self.log("EXPECTED PIPELINE FAILURE observed at pass 2: Engine rejected invalid descriptor via Java exception: " + error_text)
                    raise
                elapsed = (time.perf_counter() - started) * 1000.0
                if not executed:
                    failure_message = self._read_last_error()
                    if inject_failure and index == 1 and "Invalid custom shader Effects arguments" in failure_message:
                        self.pipeline_injected_failure_observed = True
                        self.log("EXPECTED PIPELINE FAILURE observed at pass 2: " + failure_message)
                    raise RuntimeError("Pipeline pass %s failed: %s" % (name, failure_message))
                lookup = bool(self._future("has_custom_shader", Integer(self.renderer_id),
                                           Long(descriptor_id), Integer(revision)))
                if not lookup:
                    raise RuntimeError("Pipeline descriptor disappeared after pass " + name)
                self.log("PIPELINE PASS %d/3 PASS: name=%s input_texture=%d output_texture=%d descriptor_id=%d revision=%d amount=%.2f format=RGBA8 alpha=preserved elapsed_ms=%.2f" %
                         (index + 1, name, source_id, output_id, descriptor_id, revision,
                          amount, elapsed))
                source_id = output_id

            if source_id != target_a:
                raise RuntimeError("Pipeline final output did not land in the expected ping-pong target")
            self.pipeline_output_target_id = target_a
            self.effect = "pipeline_preview"
            self._render()
            target_a = 0
            if original_pipeline_target > 0 and original_pipeline_target != self.pipeline_output_target_id:
                try:
                    previous_released = bool(self._future(
                        "delete_texture", Integer(self.renderer_id), Long(original_pipeline_target)))
                    if not previous_released:
                        cleanup_ok = False
                        self.log("WARNING: previous pipeline preview target release rejected: id=%d error=%s" %
                                 (original_pipeline_target, self._read_last_error()))
                    else:
                        self.log("Pipeline previous preview cleanup: id=%d released=true" %
                                 original_pipeline_target)
                except Exception as error:
                    cleanup_ok = False
                    self.log("WARNING: previous pipeline preview target release failed: " + str(error))
            completed = True
            self.log("SHADER PIPELINE VALIDATION PASS: passes=3 order=invert->sepia->grayscale ping_pong=2 source_immutable=true format=RGBA8 alpha=preserved output_texture=%d" %
                     self.pipeline_output_target_id)
            self.set_status("Shader Pipeline Validation · PASS")
        except Exception as error:
            self.plugin.log_exception("Shader Pipeline Validation failed", error)
            if self.pipeline_output_target_id != original_pipeline_target:
                self.pipeline_output_target_id = original_pipeline_target
            self.effect = original_effect
            if self.session_id > 0 and not self.closed:
                try:
                    self._render()
                except Exception as restore_error:
                    self.log("WARNING: previous preview restoration failed: " + str(restore_error))
            self.set_status("Shader Pipeline Validation · FAIL")
        finally:
            for name, descriptor_id, revision, amount in reversed(descriptors):
                try:
                    released = bool(self._future("unregister_custom_shader",
                                                 Integer(self.renderer_id), Long(descriptor_id)))
                    self.log("Pipeline descriptor cleanup: pass=%s id=%d released=%s" %
                             (name, descriptor_id, str(released)))
                    if not released:
                        cleanup_ok = False
                except Exception as error:
                    cleanup_ok = False
                    self.log("WARNING: pipeline descriptor cleanup failed: " + str(error))
            for label, target_id in (("B", target_b), ("A", target_a)):
                if target_id > 0 and self.session_id > 0:
                    try:
                        released = bool(self._future("delete_texture", Integer(self.renderer_id),
                                                     Long(target_id)))
                        if not released:
                            cleanup_ok = False
                            self.log("WARNING: pipeline target %s release rejected: %s" %
                                     (label, self._read_last_error()))
                        else:
                            self.log("Pipeline target cleanup: target_%s id=%d released=true" %
                                     (label, target_id))
                    except Exception as error:
                        cleanup_ok = False
                        self.log("WARNING: pipeline target %s cleanup failed: %s" %
                                 (label, error))
            self.pipeline_last_cleanup_ok = cleanup_ok
            self.log("Pipeline temporary cleanup summary: success=%s descriptors=%d targets=%d" %
                     (str(cleanup_ok), len(descriptors), int(target_a > 0) + int(target_b > 0)))
            if release_busy:
                with self.lock:
                    self.texture_benchmark_running = False
            if not completed:
                self.log("SHADER PIPELINE VALIDATION INCOMPLETE: previous output preserved; inspect first ERROR above")
        return completed

    def run_custom_shader_pipeline_failure_recovery(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_pipeline_failure_recovery_worker)

    def _run_custom_shader_pipeline_failure_recovery_worker(self):
        try:
            if self.session_id <= 0 or self.texture_id <= 0:
                raise RuntimeError("Pipeline Failure & Recovery requires an attached GLES session")
            if self.pipeline_output_target_id <= 0:
                self.log("Pipeline recovery baseline: no previous preview; creating a valid baseline first")
                if not self._run_custom_shader_pipeline_validation(release_busy=False):
                    raise RuntimeError("Unable to create the baseline pipeline preview")
            else:
                self.effect = "pipeline_preview"
                self._render()
            baseline_id = int(self.pipeline_output_target_id)
            if baseline_id <= 0 or self.effect != "pipeline_preview":
                raise RuntimeError("Pipeline recovery baseline preview is not active")
            self.log("PIPELINE BASELINE READY: preview_texture_id=%d" % baseline_id)
            failed_run_completed = self._run_custom_shader_pipeline_validation(inject_failure=True, release_busy=False)
            if failed_run_completed:
                raise RuntimeError("Injected pass-2 failure unexpectedly completed the pipeline")
            if not self.pipeline_injected_failure_observed:
                raise RuntimeError("Engine did not report the expected invalid-argument rejection")
            if self.pipeline_output_target_id != baseline_id or self.effect != "pipeline_preview":
                raise RuntimeError("Previous pipeline preview was not preserved after pass-2 failure")
            if not self.pipeline_last_cleanup_ok:
                raise RuntimeError("Temporary resources or descriptors were not fully released after failure")
            self.log("PIPELINE FAILURE RECOVERY CHECK PASS: pass2_rejected=true previous_preview_preserved=true preview_texture_id=%d cleanup_ok=true" % baseline_id)
            if not self._run_custom_shader_pipeline_validation(release_busy=False):
                raise RuntimeError("Valid pipeline did not recover after the injected failure")
            recovered_id = int(self.pipeline_output_target_id)
            if recovered_id <= 0 or recovered_id == baseline_id or self.effect != "pipeline_preview":
                raise RuntimeError("Recovered pipeline did not publish a new preview target")
            if not self.pipeline_last_cleanup_ok:
                raise RuntimeError("Recovery pipeline cleanup did not complete")
            self.log("SHADER PIPELINE FAILURE & RECOVERY PASS: injected_pass2_failure=true old_preview_preserved=true recovery_passes=3 new_preview_texture_id=%d old_preview_texture_id=%d cleanup_ok=true" % (recovered_id, baseline_id))
            self.set_status("Pipeline Failure & Recovery · PASS")
        except Exception as error:
            self.plugin.log_exception("Shader Pipeline Failure & Recovery FAILED", error)
            self.set_status("Pipeline Failure & Recovery · FAIL")
        finally:
            with self.lock:
                self.texture_benchmark_running = False

    def run_custom_shader_failure_recovery_test(self):
        self.enqueue(self._run_custom_shader_failure_recovery_worker)

    def _run_custom_shader_failure_recovery_worker(self):
        if self.closed or self.session_id <= 0 or self.texture_id <= 0:
            raise RuntimeError("Failure & Recovery test requires an attached GLES session")

        original_sources = (self.custom_shader_gles2_source,
                            self.custom_shader_gles3_source)
        original_amount = float(self.custom_shader_amount)
        compile_failure_observed = False
        missing_uniform_rejected = False

        self.log("Failure & Recovery test started; Engine-owned vertex shader remains unchanged")
        with self.lock:
            self.effect = "normal"
        if self.custom_shader_id > 0:
            self._unregister_custom_shader_worker()

        invalid_gles2 = """precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
void main() { gl_FragColor = vec4(1.0, 0.0, ; }
"""
        invalid_gles3 = """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
out vec4 fragColor;
void main() { fragColor = vec4(1.0, 0.0, ; }
"""
        self.custom_shader_gles2_source = invalid_gles2
        self.custom_shader_gles3_source = invalid_gles3
        self.custom_shader_amount = 0.5
        with self.lock:
            self.effect = "custom_shader"
        self.log("Failure test: registering syntactically invalid GLES2/GLES3 fragment variants")
        self._register_custom_shader_worker()
        try:
            self._prepare_custom_shader()
        except Exception as error:
            compile_failure_observed = True
            diagnostic = self._read_last_error()
            self.log("EXPECTED shader compile failure observed: exception=%s diagnostic=%s" %
                     (str(error), diagnostic))
        finally:
            if self.custom_shader_id > 0:
                self._unregister_custom_shader_worker()
        if not compile_failure_observed:
            raise RuntimeError("Invalid GLSL unexpectedly compiled; failure test did not trigger")

        missing_gles2 = """precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;
void main() { gl_FragColor = texture2D(uTexture, vTexCoord); }
"""
        missing_gles3 = """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
out vec4 fragColor;
void main() { fragColor = texture(uTexture, vTexCoord); }
"""
        self.custom_shader_gles2_source = missing_gles2
        self.custom_shader_gles3_source = missing_gles3
        self.log("Failure test: registering a descriptor missing required uParam_amount")
        try:
            self._register_custom_shader_worker()
        except Exception as error:
            missing_uniform_rejected = True
            self.log("EXPECTED descriptor rejection observed: missing required uParam_amount; %s" %
                     str(error))
        finally:
            if self.custom_shader_id > 0:
                self._unregister_custom_shader_worker()
        if not missing_uniform_rejected:
            raise RuntimeError("Descriptor without uParam_amount was unexpectedly accepted")

        self.custom_shader_gles2_source = original_sources[0]
        self.custom_shader_gles3_source = original_sources[1]
        self.custom_shader_amount = original_amount
        with self.lock:
            self.effect = "custom_shader"
        self.log("Recovery test: registering valid GLSL at a new revision")
        self._register_custom_shader_worker()
        recovery_id = self.custom_shader_id
        recovery_revision = self.custom_shader_revision
        self._render()
        self.log("RECOVERY PASS: valid shader rendered after compile/interface failures; id=%d revision=%d" %
                 (recovery_id, recovery_revision))

        # Queue one parameter render, then supersede it with normal mode and
        # unregister before the queued render can touch the released descriptor.
        with self.lock:
            self.effect = "custom_shader"
            self._schedule_custom_shader_render_locked()
            self.effect = "normal"
        self._render_custom_shader_latest()
        self.log("Queued custom render safely cancelled before unregister")
        self._unregister_custom_shader_worker()
        self._render()
        self.log("FAILURE & RECOVERY PASS: compile failure, missing-uniform rejection, revision recovery, queued-render cancellation, unregister and normal rendering")
        self.set_status("Shader Failure & Recovery · PASS")

    def run_custom_shader_lifecycle_stability_test(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_lifecycle_stability_test)

    def _run_custom_shader_lifecycle_stability_test(self):
        if self.session_id <= 0 or self.texture_id <= 0 or self.surface_texture is None:
            with self.lock:
                self.texture_benchmark_running = False
            raise RuntimeError("Lifecycle test requires an attached TextureView Surface")

        original_sources = (self.custom_shader_gles2_source,
                            self.custom_shader_gles3_source)
        original_amount = float(self.custom_shader_amount)
        original_effect = self.effect
        surface_texture = self.surface_texture
        surface_width = int(self.surface_width)
        surface_height = int(self.surface_height)
        initial_session_id = int(self.session_id)
        cycles = 5
        session_recreations = 3
        revisions = []
        completed = False

        self.log("Shader Lifecycle & Stability test started: registrations=%d surface_recreations=%d" %
                 (cycles, session_recreations))
        try:
            with self.lock:
                self.effect = "normal"
            if self.custom_shader_id > 0:
                self._unregister_custom_shader_worker()

            # Alternate two known-good programs. Every registration is followed
            # by multiple live parameter values, a draw, and an explicit release.
            presets = (
                (_CUSTOM_GLES2_SOURCE, _CUSTOM_GLES3_SOURCE, "invert"),
                (_CUSTOM_SEPIA_GLES2_SOURCE, _CUSTOM_SEPIA_GLES3_SOURCE, "sepia_vignette"),
            )
            parameter_values = (0.0, 0.35, 0.70, 1.0)
            for cycle in range(1, cycles + 1):
                source2, source3, preset_name = presets[(cycle - 1) % len(presets)]
                self.custom_shader_gles2_source = source2
                self.custom_shader_gles3_source = source3
                self.custom_shader_amount = 0.5
                with self.lock:
                    self.effect = "custom_shader"
                self._register_custom_shader_worker()
                shader_id = int(self.custom_shader_id)
                revision = int(self.custom_shader_revision)
                revisions.append(revision)
                for amount in parameter_values:
                    self.custom_shader_amount = amount
                    self._prepare_custom_shader()
                    self._render()
                self._unregister_custom_shader_worker()
                still_present = bool(self._future(
                    "has_custom_shader", Integer(self.renderer_id),
                    Long(shader_id), Integer(revision)))
                if still_present:
                    raise RuntimeError("Unregistered shader remained discoverable: id=%d revision=%d" %
                                       (shader_id, revision))
                self.log("Lifecycle shader cycle %d/%d PASS: preset=%s id=%d revision=%d parameter_updates=%d unregister_lookup=absent" %
                         (cycle, cycles, preset_name, shader_id, revision, len(parameter_values)))

            # Keep a valid descriptor active while repeatedly detaching and
            # recreating the EGL Surface session on the same live TextureView.
            self.custom_shader_gles2_source = _CUSTOM_GLES2_SOURCE
            self.custom_shader_gles3_source = _CUSTOM_GLES3_SOURCE
            self.custom_shader_amount = 0.5
            with self.lock:
                self.effect = "custom_shader"
            self._register_custom_shader_worker()
            self._prepare_custom_shader()
            self._render()

            for cycle in range(1, session_recreations + 1):
                previous_session = int(self.session_id)
                previous_renderer = int(self.renderer_id)
                self.log("Lifecycle Surface cycle %d/%d: detaching active shader id=%d revision=%d session_id=%d" %
                         (cycle, session_recreations, self.custom_shader_id,
                          self.custom_shader_revision, previous_session))
                self._detach_surface_worker()
                if self.session_id != 0 or self.texture_id != 0 or self.custom_shader_id != 0:
                    raise RuntimeError("Surface detach left session-owned handles alive")
                self._attach_and_render(surface_texture, surface_width, surface_height)
                if self.session_id <= 0:
                    raise RuntimeError("EGL session was not recreated after detach")
                if self.renderer_id != previous_renderer:
                    raise RuntimeError("Renderer identity changed during Surface-only recreation")
                if self.effect != "custom_shader":
                    raise RuntimeError("Custom shader mode was not preserved across Surface recreation")
                self._prepare_custom_shader()
                self._render()
                self.log("Lifecycle Surface cycle %d/%d PASS: old_session=%d new_session=%d renderer_id=%d shader_revision=%d" %
                         (cycle, session_recreations, previous_session,
                          self.session_id, self.renderer_id, self.custom_shader_revision))

            completed = True
            self.log("SHADER LIFECYCLE & STABILITY PASS: registrations=%d revisions=%s parameter_updates_per_registration=%d surface_recreations=%d initial_session=%d final_session=%d renderer_id=%d" %
                     (cycles, ",".join(str(value) for value in revisions),
                      len(parameter_values), session_recreations, initial_session_id,
                      self.session_id, self.renderer_id))
            self.set_status("Shader Lifecycle & Stability · PASS")
        finally:
            # Restore the user's pre-test shader/effect even if a diagnostic
            # assertion fails. Never leave a temporary descriptor registered.
            try:
                if self.session_id <= 0 and surface_texture is not None and not self.closed:
                    self._attach_and_render(surface_texture, surface_width, surface_height)
                if self.custom_shader_id > 0:
                    self._unregister_custom_shader_worker()
                self.custom_shader_gles2_source = original_sources[0]
                self.custom_shader_gles3_source = original_sources[1]
                self.custom_shader_amount = original_amount
                with self.lock:
                    self.effect = original_effect
                if self.session_id > 0 and original_effect == "custom_shader":
                    self._register_custom_shader_worker()
                if self.session_id > 0:
                    self._render()
            except Exception as cleanup_error:
                self.log("WARNING: lifecycle test state restoration failed: " + str(cleanup_error))
            with self.lock:
                self.texture_benchmark_running = False
            if not completed:
                self.log("SHADER LIFECYCLE & STABILITY INCOMPLETE: inspect the first ERROR above")

    def run_texture_view_destroy_recreate_test(self, race_close_on_restore=False):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        threading.Thread(target=self._run_texture_view_destroy_recreate_test_worker,
                         args=(bool(race_close_on_restore),),
                         name="ShaderLabTextureViewLifecycle", daemon=True).start()

    def _run_texture_view_destroy_recreate_test_worker(self, race_close_on_restore=False):
        cycles = 3
        renderer_id = int(self.renderer_id)
        original_effect = self.effect
        original_sources = (self.custom_shader_gles2_source,
                            self.custom_shader_gles3_source)
        original_amount = float(self.custom_shader_amount)
        original_shader_was_registered = self.custom_shader_id > 0
        completed_cycles = 0
        completed = False
        cleanup_ok = True
        race_close_completed = False
        slot = {"parent": None, "index": 0, "params": None, "context": None}

        if (self.session_id <= 0 or self.texture_id <= 0
                or self.surface_texture is None or self.texture_view is None):
            with self.lock:
                self.texture_benchmark_running = False
            self.log("TEXTUREVIEW DESTROY / RECREATE SKIPPED: active TextureView Surface is required")
            return
        if self.pipeline_output_target_id > 0 or original_effect == "pipeline_preview":
            with self.lock:
                self.texture_benchmark_running = False
            self.log("TEXTUREVIEW DESTROY / RECREATE SKIPPED: close/reset the existing Pipeline Preview first; user preview will not be overwritten")
            self.set_status("TextureView Lifecycle · skipped (active Pipeline Preview)")
            return

        self.log("TEXTUREVIEW DESTROY / RECREATE STARTED: cycles=%d renderer_id=%d initial_session=%d" %
                 (cycles, renderer_id, self.session_id))

        def capture_dialog_layout(stage, view=None, parent_override=None):
            completed = threading.Event()

            def read_layout():
                try:
                    dialog = self.dialog
                    window = dialog.getWindow() if dialog is not None else None
                    decor = window.getDecorView() if window is not None else None
                    root = getattr(self, "dialog_root", None)
                    parent = parent_override
                    if parent is None and view is not None:
                        parent = view.getParent()

                    def describe(candidate):
                        if candidate is None:
                            return "none"
                        try:
                            return "%dx%d@%d,%d" % (
                                int(candidate.getWidth()), int(candidate.getHeight()),
                                int(candidate.getLeft()), int(candidate.getTop()))
                        except Exception:
                            return "unavailable"

                    attrs = window.getAttributes() if window is not None else None
                    window_state = ("w=%d,h=%d,x=%d,y=%d" % (
                        int(attrs.width), int(attrs.height), int(attrs.x), int(attrs.y)
                    )) if attrs is not None else "unavailable"
                    self.log(
                        "TEXTUREVIEW WINDOW LAYOUT: phase=%s window{%s} decor{%s} root{%s} parent{%s} texture{%s}" %
                        (stage, window_state, describe(decor), describe(root),
                         describe(parent), describe(view)))
                except Exception as error:
                    self.log("TEXTUREVIEW WINDOW LAYOUT WARNING: phase=%s error=%s" %
                             (stage, str(error)))
                finally:
                    completed.set()

            def schedule_snapshot():
                dialog = self.dialog
                window = dialog.getWindow() if dialog is not None else None
                decor = window.getDecorView() if window is not None else None
                if decor is None:
                    read_layout()
                else:
                    decor.postOnAnimation(_PostRunnable(read_layout))

            self.plugin._session_stress_ui_call(schedule_snapshot, timeout=12.0)
            if not completed.wait(5.0):
                self.log("TEXTUREVIEW WINDOW LAYOUT WARNING: phase=%s snapshot timed out" % stage)

        def install_replacement_view():
            TextureView = _J("android.view.TextureView")
            parent = slot["parent"]
            placeholder = slot.get("placeholder")
            if parent is None or placeholder is None:
                raise RuntimeError("TextureView placeholder is unavailable for recovery")
            index = int(parent.indexOfChild(placeholder))
            if index < 0:
                raise RuntimeError("TextureView placeholder is no longer attached")
            view = TextureView(slot["context"])
            view.setOpaque(True)
            view.setSurfaceTextureListener(self.texture_callbacks)
            parent.removeView(placeholder)
            try:
                parent.addView(view, index, slot["params"])
            except Exception:
                parent.addView(placeholder, index, slot["params"])
                raise
            slot["placeholder"] = None
            self.texture_view = view
            self.log("Replacement TextureView swapped into reserved layout slot at child index=%d" %
                     index)

        def wait_until(predicate, timeout, description):
            deadline = time.time() + float(timeout)
            while time.time() < deadline:
                if predicate():
                    return
                if self.closed:
                    raise RuntimeError("Shader Lab session closed while waiting for " + description)
                time.sleep(0.02)
            raise RuntimeError("Timed out waiting for " + description)

        try:
            with self.lock:
                self.effect = "custom_shader"
            shader_ready = threading.Event()
            shader_errors = []

            def prepare_active_shader():
                try:
                    self._render()
                    if self.custom_shader_id <= 0 or self.custom_shader_target_id <= 0:
                        raise RuntimeError("Active shader resources were not created before TextureView destruction")
                except Exception as error:
                    shader_errors.append(error)
                finally:
                    shader_ready.set()

            self.enqueue(prepare_active_shader)
            if not shader_ready.wait(15.0):
                raise RuntimeError("Active shader baseline timed out")
            if shader_errors:
                raise shader_errors[0]
            expected_amount = float(self.custom_shader_amount)
            baseline_executions = int(self.custom_shader_execution_count)
            self.log("TEXTUREVIEW ACTIVE SHADER BASELINE PASS: shader_id=%d revision=%d amount=%.2f target=%d" %
                     (self.custom_shader_id, self.custom_shader_revision,
                      expected_amount, self.custom_shader_target_id))

            for cycle in range(1, cycles + 1):
                old_view = self.texture_view
                old_surface_texture = self.surface_texture
                old_surface_identity = int(_J("java.lang.System").identityHashCode(old_surface_texture))
                old_session_id = int(self.session_id)
                old_source_texture_id = int(self.texture_id)
                destroy_count = int(self.surface_destroy_callback_count)
                if old_view is None or old_surface_texture is None or old_session_id <= 0:
                    raise RuntimeError("TextureView cycle began without a live View/Surface/session")

                self.surface_ready.clear()
                self.log("TEXTUREVIEW DESTROY BEGIN: cycle=%d/%d session=%d source_texture=%d surface_identity=%d" %
                         (cycle, cycles, old_session_id, old_source_texture_id,
                          old_surface_identity))
                capture_dialog_layout("cycle_%d_before_remove" % cycle,
                                      old_view, old_view.getParent())

                removed = []
                def remove_current_view():
                    View = _J("android.view.View")
                    parent = old_view.getParent()
                    if parent is None:
                        raise RuntimeError("Current TextureView has no parent")
                    index = int(parent.indexOfChild(old_view))
                    if index < 0:
                        raise RuntimeError("Current TextureView is not attached to its parent")
                    params = old_view.getLayoutParams()
                    context = old_view.getContext()
                    placeholder = View(context)
                    placeholder.setFocusable(False)
                    placeholder.setClickable(False)
                    parent.removeView(old_view)
                    try:
                        # Keep the weighted TextureView slot occupied while Android
                        # delivers onSurfaceTextureDestroyed and EGL resources detach.
                        parent.addView(placeholder, index, params)
                    except Exception:
                        parent.addView(old_view, index, params)
                        raise
                    slot.update({"parent": parent, "index": index,
                                 "params": params, "context": context,
                                 "placeholder": placeholder})
                    self.texture_view = None
                    removed.append(True)

                self.plugin._session_stress_ui_call(remove_current_view, timeout=12.0)
                if not removed:
                    raise RuntimeError("TextureView removal did not complete")
                self.log("TEXTUREVIEW LAYOUT SLOT RESERVED: cycle=%d placeholder=true weight_preserved=true" % cycle)
                capture_dialog_layout("cycle_%d_after_remove" % cycle,
                                      slot.get("placeholder"), slot["parent"])
                wait_until(lambda: (
                    self.surface_destroy_callback_count > destroy_count
                    and self.session_id == 0
                    and self.texture_id == 0
                    and self.surface_texture is None
                    and self.surface is None
                    and self.surface_detached
                ), 12.0, "platform SurfaceTexture destruction and confirmed EGL detach")

                if (self.renderer_id != renderer_id or self.custom_shader_id != 0
                        or self.custom_shader_target_id != 0):
                    raise RuntimeError("TextureView destruction did not clear session GPU/shader handles")
                self.log("TEXTUREVIEW DESTROY PASS: cycle=%d callback=true egl_detached=true session_handles_cleared=true renderer_id=%d" %
                         (cycle, renderer_id))

                available_count = int(self.surface_available_callback_count)
                if race_close_on_restore:
                    self.lifecycle_race_close_triggered.clear()
                    with self.lock:
                        self.lifecycle_race_close_on_surface_available = True
                self.plugin._session_stress_ui_call(install_replacement_view, timeout=12.0)
                if race_close_on_restore:
                    if not self.lifecycle_race_close_triggered.wait(15.0):
                        raise RuntimeError("Replacement Surface availability did not trigger the close race")
                    if not self.shutdown_complete.wait(20.0):
                        raise RuntimeError("Renderer shutdown timed out after close during Surface restoration")
                    self.worker.join(10.0)
                    if self.worker.is_alive() or not self.worker_stopped.is_set():
                        raise RuntimeError("Render worker remained alive after close during Surface restoration")
                    if (self.renderer_id != 0 or self.session_id != 0 or self.texture_id != 0
                            or self.custom_shader_id != 0 or self.custom_shader_target_id != 0):
                        raise RuntimeError("GPU/session handles survived close during Surface restoration")
                    if not self.renderer_destroyed or not self.surface_detached:
                        raise RuntimeError("Engine renderer destruction/EGL detach was not confirmed after restore-close race")
                    race_close_completed = True
                    completed = True
                    self.log("TEXTUREVIEW RESTORE/CLOSE RACE PASS: replacement_available=true close_during_attach=true renderer_destroyed=true egl_detached=true handles_cleared=true worker_stopped=true")
                    break
                if not self.surface_ready.wait(20.0):
                    raise RuntimeError("Replacement TextureView did not attach and present a frame")
                capture_dialog_layout("cycle_%d_after_recreate" % cycle,
                                      self.texture_view, self.texture_view.getParent())
                wait_until(lambda: self.surface_available_callback_count > available_count,
                           2.0, "replacement TextureView availability callback")

                new_surface_texture = self.surface_texture
                if new_surface_texture is None:
                    raise RuntimeError("Replacement TextureView has no SurfaceTexture")
                new_surface_identity = int(_J("java.lang.System").identityHashCode(new_surface_texture))
                new_session_id = int(self.session_id)
                new_source_texture_id = int(self.texture_id)
                if new_surface_identity == old_surface_identity:
                    raise RuntimeError("Replacement TextureView reused the destroyed SurfaceTexture identity")
                if new_session_id <= 0 or new_session_id == old_session_id:
                    raise RuntimeError("Replacement TextureView did not create a fresh Engine session")
                if self.renderer_id != renderer_id or new_source_texture_id <= 0:
                    raise RuntimeError("Renderer identity/source texture was not restored after TextureView recreation")
                if (self.custom_shader_id <= 0 or self.custom_shader_target_id <= 0
                        or self.custom_shader_execution_count <= baseline_executions):
                    raise RuntimeError("Active custom shader was not re-registered and executed after TextureView recreation")
                if abs(float(self.custom_shader_last_executed_amount) - expected_amount) > 0.0001:
                    raise RuntimeError("Custom shader parameter changed during TextureView recreation")

                baseline_executions = int(self.custom_shader_execution_count)
                completed_cycles += 1
                self.log("TEXTUREVIEW RECREATE PASS: cycle=%d/%d old_session=%d new_session=%d renderer_id=%d old_surface_identity=%d new_surface_identity=%d old_source=%d new_source=%d active_shader_recreated=true frame_presented=true" %
                         (cycle, cycles, old_session_id, new_session_id, renderer_id,
                          old_surface_identity, new_surface_identity,
                          old_source_texture_id, new_source_texture_id))

            completed = True
        except Exception as error:
            self.plugin.log_exception("TextureView Destroy / Recreate FAILED", error)
        finally:
            if not self.closed and self.session_id <= 0:
                try:
                    if self.texture_view is None and slot["parent"] is not None:
                        self.plugin._session_stress_ui_call(install_replacement_view, timeout=12.0)
                    if self.texture_view is not None:
                        self.surface_ready.wait(20.0)
                except Exception as recovery_error:
                    cleanup_ok = False
                    self.log("WARNING: TextureView recovery after failed test could not restore a live Surface: " + str(recovery_error))
                if self.session_id <= 0:
                    cleanup_ok = False
                    self.log("WARNING: TextureView recovery ended without an attached Engine session")

            self.custom_shader_gles2_source = original_sources[0]
            self.custom_shader_gles3_source = original_sources[1]
            self.custom_shader_amount = original_amount
            if self.session_id > 0 and not self.closed:
                try:
                    with self.lock:
                        self.effect = original_effect
                    if original_effect == "custom_shader" or original_shader_was_registered:
                        if self.custom_shader_id <= 0 and not self._register_custom_shader_worker():
                            raise RuntimeError("Unable to restore the original custom shader registration")
                    self._render()
                except Exception as restore_error:
                    cleanup_ok = False
                    self.log("WARNING: TextureView lifecycle state restoration failed: " + str(restore_error))
            elif not race_close_completed:
                cleanup_ok = False

            with self.lock:
                self.texture_benchmark_running = False
            if not completed:
                self.log("TEXTUREVIEW DESTROY / RECREATE INCOMPLETE: completed_cycles=%d expected_cycles=%d" %
                         (completed_cycles, cycles))
            if not cleanup_ok:
                self.log("TEXTUREVIEW DESTROY / RECREATE CLEANUP WARNING: live Surface/state restoration was not fully confirmed")

        if completed and cleanup_ok and race_close_completed:
            self.log("SHADER LAB TEXTUREVIEW RESTORE/CLOSE RACE PASS: close_during_replacement_attach=true renderer_destroyed=true egl_detached=true handles_cleared=true worker_stopped=true")
            self.set_status("TextureView Restore / Close Race · PASS")
        elif completed and cleanup_ok:
            self.log("SHADER LAB TEXTUREVIEW DESTROY / RECREATE PASS: cycles=%d renderer_stable=true new_surface_textures=true fresh_sessions=true source_reuploaded=true active_shader_recreated=true frames_presented=true state_restored=true" %
                     completed_cycles)
            self.set_status("TextureView Destroy / Recreate · PASS")
        elif completed:
            self.log("SHADER LAB TEXTUREVIEW DESTROY / RECREATE INCOMPLETE: cycles_passed=%d cleanup_failed=true" %
                     completed_cycles)
            self.set_status("TextureView Destroy / Recreate · CLEANUP WARNING")
        else:
            self.set_status("TextureView Destroy / Recreate · FAIL")

    def run_custom_shader_surface_resize_reattach_test(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_surface_resize_reattach_test)

    def _run_custom_shader_surface_resize_reattach_test(self):
        if self.session_id <= 0 or self.texture_id <= 0 or self.surface_texture is None:
            with self.lock:
                self.texture_benchmark_running = False
            raise RuntimeError("Surface Resize & Reattach requires an attached TextureView Surface")

        surface_texture = self.surface_texture
        original_width = int(self.surface_width)
        original_height = int(self.surface_height)
        original_sources = (self.custom_shader_gles2_source,
                            self.custom_shader_gles3_source)
        original_amount = float(self.custom_shader_amount)
        original_effect = self.effect
        original_shader_was_registered = self.custom_shader_id > 0
        initial_session_id = int(self.session_id)
        initial_renderer_id = int(self.renderer_id)
        initial_revision = int(self.custom_shader_revision)
        completed = False
        resize_count = 0

        self.log("Custom Shader Surface Resize & Reattach started: initial_session=%d renderer_id=%d surface=%dx%d" %
                 (initial_session_id, initial_renderer_id, original_width, original_height))
        try:
            with self.lock:
                self.pipeline_resize_soak_active = True
                self.effect = "custom_shader"
                self.custom_shader_gles2_source = _CUSTOM_GLES2_SOURCE
                self.custom_shader_gles3_source = _CUSTOM_GLES3_SOURCE
                self.custom_shader_amount = 0.41

            if self.custom_shader_id > 0:
                self._unregister_custom_shader_worker()
            if not self._register_custom_shader_worker():
                raise RuntimeError("Unable to register baseline custom shader")
            self._render()
            baseline_shader_id = int(self.custom_shader_id)
            baseline_revision = int(self.custom_shader_revision)
            baseline_target_id = int(self.custom_shader_target_id)
            if baseline_shader_id <= 0 or baseline_target_id <= 0:
                raise RuntimeError("Baseline custom shader resources were not created")
            if self.custom_shader_last_executed_amount is None or abs(
                    float(self.custom_shader_last_executed_amount) - 0.41) > 0.0001:
                raise RuntimeError("Baseline shader parameter was not applied")

            for fraction, label in ((0.72, "before-detach"), (0.88, "before-detach")):
                width, height = self._resize_texture_view_width_worker(fraction)
                self._render()
                resize_count += 1
                if self.custom_shader_id != baseline_shader_id or self.custom_shader_revision != baseline_revision:
                    raise RuntimeError("Shader descriptor changed during a simple Surface resize")
                if self.custom_shader_last_executed_amount is None or abs(
                        float(self.custom_shader_last_executed_amount) - 0.41) > 0.0001:
                    raise RuntimeError("Shader amount changed during Surface resize")
                self.log("SURFACE RESIZE %d PASS: phase=%s size=%dx%d shader_id=%d revision=%d amount=%.2f" %
                         (resize_count, label, width, height, self.custom_shader_id,
                          self.custom_shader_revision, self.custom_shader_last_executed_amount))

            previous_session = int(self.session_id)
            previous_shader_id = int(self.custom_shader_id)
            previous_revision = int(self.custom_shader_revision)
            self.log("SURFACE DETACH BEGIN: active_shader_id=%d revision=%d session_id=%d" %
                     (previous_shader_id, previous_revision, previous_session))
            self._detach_surface_worker()
            if (self.session_id != 0 or self.texture_id != 0 or self.custom_shader_id != 0
                    or self.custom_shader_target_id != 0):
                raise RuntimeError("Surface detach did not release all session-owned GPU handles")
            self.log("SURFACE DETACH PASS: old_session=%d texture_handles_cleared=true shader_descriptor_cleared=true" %
                     previous_session)

            with self.lock:
                self.effect = "custom_shader"
                self.custom_shader_amount = 0.41
            self._attach_and_render(surface_texture, int(self.surface_width or original_width),
                                    int(self.surface_height or original_height))
            if self.session_id <= 0 or self.session_id == previous_session:
                raise RuntimeError("A fresh Engine session was not created after Surface reattach")
            if self.renderer_id != initial_renderer_id:
                raise RuntimeError("Renderer identity changed during Surface-only reattach")
            if self.custom_shader_id <= 0 or self.custom_shader_revision <= previous_revision:
                raise RuntimeError("Custom shader descriptor was not re-registered at a new revision")
            if self.custom_shader_target_id <= 0:
                raise RuntimeError("Custom shader output target was not recreated")
            if self.custom_shader_last_executed_amount is None or abs(
                    float(self.custom_shader_last_executed_amount) - 0.41) > 0.0001:
                raise RuntimeError("Custom shader parameter was not restored after reattach")
            self.log("SURFACE REATTACH PASS: old_session=%d new_session=%d renderer_id=%d old_shader=%d new_shader=%d revision=%d amount=%.2f output_target=%d" %
                     (previous_session, self.session_id, self.renderer_id,
                      previous_shader_id, self.custom_shader_id,
                      self.custom_shader_revision, self.custom_shader_last_executed_amount,
                      self.custom_shader_target_id))

            width, height = self._resize_texture_view_width_worker(0.64)
            self._render()
            resize_count += 1
            if self.custom_shader_last_executed_amount is None or abs(
                    float(self.custom_shader_last_executed_amount) - 0.41) > 0.0001:
                raise RuntimeError("Shader parameter was lost after post-reattach resize")
            self.log("SURFACE RESIZE %d PASS: phase=after-reattach size=%dx%d shader_id=%d revision=%d amount=%.2f" %
                     (resize_count, width, height, self.custom_shader_id,
                      self.custom_shader_revision, self.custom_shader_last_executed_amount))

            with self.lock:
                self.custom_shader_amount = 0.73
                self.effect = "custom_shader"
                self._schedule_custom_shader_render_locked()
            self._render_custom_shader_latest()
            if self.custom_shader_last_executed_amount is None or abs(
                    float(self.custom_shader_last_executed_amount) - 0.73) > 0.0001:
                raise RuntimeError("New parameter update failed after Surface reattach")
            with self.lock:
                pending = bool(self.custom_shader_render_pending)
            if pending:
                raise RuntimeError("Custom shader render remained pending after reattach update")

            width, height = self._resize_texture_view_width_worker(1.0)
            self._render()
            resize_count += 1
            if width != original_width or height != original_height:
                raise RuntimeError("TextureView Surface dimensions were not restored to their original size")
            completed = True
            self.log("CUSTOM SHADER SURFACE RESIZE & REATTACH PASS: surface_resizes=%d detach_reattach=1 renderer_stable=true session_recreated=true shader_reregistered=true parameter_preserved=true post_reattach_update=0.73 pending=false final_surface=%dx%d" %
                     (resize_count, width, height))
            self.set_status("Shader Surface Resize & Reattach · PASS")
        finally:
            try:
                if self.session_id <= 0 and not self.closed:
                    self._attach_and_render(surface_texture, original_width, original_height)
                if self.custom_shader_id > 0:
                    self._unregister_custom_shader_worker()
                self.custom_shader_gles2_source = original_sources[0]
                self.custom_shader_gles3_source = original_sources[1]
                self.custom_shader_amount = original_amount
                with self.lock:
                    self.effect = original_effect
                if self.session_id > 0:
                    if original_effect == "custom_shader" or original_shader_was_registered:
                        self._register_custom_shader_worker()
                    if original_effect == "pipeline_preview":
                        self._run_custom_shader_pipeline_validation(release_busy=False)
                    else:
                        self._render()
            except Exception as cleanup_error:
                self.log("WARNING: Surface Resize & Reattach state restoration failed: " + str(cleanup_error))
            if self.session_id > 0 and not self.closed and int(self.surface_width) != original_width:
                try:
                    self._resize_texture_view_width_worker(1.0)
                    self._render()
                except Exception as cleanup_error:
                    self.log("WARNING: Surface size restoration failed: " + str(cleanup_error))
            with self.lock:
                self.pipeline_resize_soak_active = False
                self.texture_benchmark_running = False
            if not completed:
                self.log("CUSTOM SHADER SURFACE RESIZE & REATTACH INCOMPLETE: inspect the first ERROR above")


    def run_custom_shader_multipass_composition_test(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_multipass_composition_test)

    def _run_custom_shader_multipass_composition_test(self, release_busy=True, target_size=None, source_texture_id=None):
        descriptors = []
        targets = []
        registered_descriptor_ids = []
        created_target_ids = []
        released_target_ids = []
        retained_preview = 0
        last_good_preview = int(self.pipeline_output_target_id)
        last_good_effect = self.effect
        completed = False
        cleanup_ok = True
        original_effect = self.effect
        original_preview = int(self.pipeline_output_target_id)
        previous_preview_released = original_preview <= 0
        if self.session_id <= 0 or self.texture_id <= 0:
            with self.lock:
                self.texture_benchmark_running = False
            raise RuntimeError("Multi-Pass Composition requires an attached GLES session")

        size = int(self.texture_size if target_size is None else target_size)
        if size < 64 or size > 2048:
            raise ValueError("Multi-Pass Render Target size must be between 64 and 2048")
        source_texture_id = int(self.texture_id if source_texture_id is None else source_texture_id)
        if source_texture_id <= 0:
            raise ValueError("Multi-Pass source texture ID must be positive")
        replacement_gles2 = """precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
void main() {
    vec4 source = texture2D(uTexture, vTexCoord);
    vec3 warm = vec3(source.r * 1.08, source.g * 0.98, source.b * 0.82);
    gl_FragColor = vec4(mix(source.rgb, clamp(warm, 0.0, 1.0), clamp(uParam_amount, 0.0, 1.0)), source.a);
}
"""
        replacement_gles3 = """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
out vec4 fragColor;
void main() {
    vec4 source = texture(uTexture, vTexCoord);
    vec3 warm = vec3(source.r * 1.08, source.g * 0.98, source.b * 0.82);
    fragColor = vec4(mix(source.rgb, clamp(warm, 0.0, 1.0), clamp(uParam_amount, 0.0, 1.0)), source.a);
}
"""
        invert2 = """precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
void main() {
    vec4 source = texture2D(uTexture, vTexCoord);
    gl_FragColor = vec4(mix(source.rgb, vec3(1.0) - source.rgb, clamp(uParam_amount, 0.0, 1.0)), source.a);
}
"""
        invert3 = """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
out vec4 fragColor;
void main() {
    vec4 source = texture(uTexture, vTexCoord);
    fragColor = vec4(mix(source.rgb, vec3(1.0) - source.rgb, clamp(uParam_amount, 0.0, 1.0)), source.a);
}
"""
        gray2 = """precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
void main() {
    vec4 source = texture2D(uTexture, vTexCoord);
    float gray = dot(source.rgb, vec3(0.299, 0.587, 0.114));
    gl_FragColor = vec4(mix(source.rgb, vec3(gray), clamp(uParam_amount, 0.0, 1.0)), source.a);
}
"""
        gray3 = """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
out vec4 fragColor;
void main() {
    vec4 source = texture(uTexture, vTexCoord);
    float gray = dot(source.rgb, vec3(0.299, 0.587, 0.114));
    fragColor = vec4(mix(source.rgb, vec3(gray), clamp(uParam_amount, 0.0, 1.0)), source.a);
}
"""
        try:
            self.log("Multi-Pass Shader Composition started: stages=3 ping_pong_targets=2 replacement=middle_stage failure_probe=pass2")
            def register_stage(name, stable_name, source2, source3, amount):
                metadata = self._custom_shader_metadata_arrays()
                descriptor_id = int(self._future(
                    "register_custom_shader", Integer(self.renderer_id),
                    String(stable_name), Integer(1), String(source2), String(source3), *metadata))
                if descriptor_id <= 0:
                    raise RuntimeError("Composition descriptor registration failed for %s: %s" %
                                       (name, self._read_last_error()))
                if not bool(self._future("has_custom_shader", Integer(self.renderer_id),
                                         Long(descriptor_id), Integer(1))):
                    raise RuntimeError("Composition descriptor lookup failed: " + name)
                entry = {"name": name, "id": descriptor_id, "revision": 1, "amount": amount}
                descriptors.append(entry)
                registered_descriptor_ids.append((descriptor_id, 1))
                self.log("COMPOSITION DESCRIPTOR REGISTERED: stage=%s id=%d revision=1" %
                         (name, descriptor_id))
                return entry

            stages = [
                register_stage("invert", "custom.shader_lab.composition.invert", invert2, invert3, 0.85),
                register_stage("sepia", "custom.shader_lab.composition.sepia", _CUSTOM_SEPIA_GLES2_SOURCE, _CUSTOM_SEPIA_GLES3_SOURCE, 0.72),
                register_stage("grayscale", "custom.shader_lab.composition.grayscale", gray2, gray3, 0.55),
            ]

            def execute_composition(label, fail_at=None):
                target_a = int(self._future("create_render_target", Integer(self.renderer_id), Integer(size), Integer(size)))
                if target_a <= 0:
                    raise RuntimeError(label + ": target A allocation failed: " + self._read_last_error())
                targets.append(target_a)
                created_target_ids.append(target_a)
                target_b = int(self._future("create_render_target", Integer(self.renderer_id), Integer(size), Integer(size)))
                if target_b <= 0:
                    raise RuntimeError(label + ": target B allocation failed: " + self._read_last_error())
                targets.append(target_b)
                created_target_ids.append(target_b)
                if len({source_texture_id, target_a, target_b}) != 3:
                    raise RuntimeError(label + ": source and ping-pong targets are not unique")
                source_id = source_texture_id
                Array = _J("java.lang.reflect.Array")
                for index, stage in enumerate(stages):
                    output_id = target_a if index % 2 == 0 else target_b
                    if source_id == output_id:
                        raise RuntimeError(label + ": feedback loop detected at stage " + stage["name"])
                    types = Array.newInstance(Integer.TYPE, 1)
                    floats = Array.newInstance(Float.TYPE, 4)
                    integers = Array.newInstance(Integer.TYPE, 1)
                    Array.setInt(types, 0, 0)
                    Array.setFloat(floats, 0, float(stage["amount"]))
                    Array.setFloat(floats, 1, 0.0)
                    Array.setFloat(floats, 2, 0.0)
                    Array.setFloat(floats, 3, 0.0)
                    Array.setInt(integers, 0, 0)
                    descriptor_id = 0 if fail_at == index else int(stage["id"])
                    try:
                        executed = bool(self._future(
                            "execute_custom_shader", Integer(self.renderer_id), Long(source_id),
                            Long(output_id), Long(descriptor_id), Integer(stage["revision"]),
                            types, floats, integers))
                    except Exception as error:
                        if fail_at == index:
                            self.log("EXPECTED COMPOSITION FAILURE: label=%s stage=%d name=%s rejected=%s" %
                                     (label, index + 1, stage["name"], str(error)))
                            return None
                        raise
                    if not executed:
                        if fail_at == index:
                            self.log("EXPECTED COMPOSITION FAILURE: label=%s stage=%d name=%s error=%s" %
                                     (label, index + 1, stage["name"], self._read_last_error()))
                            return None
                        raise RuntimeError(label + ": stage execution failed: " + stage["name"] + " " + self._read_last_error())
                    if not bool(self._future("has_custom_shader", Integer(self.renderer_id),
                                             Long(stage["id"]), Integer(stage["revision"]))):
                        raise RuntimeError(label + ": descriptor disappeared during composition")
                    self.log("COMPOSITION PASS %d/3 PASS: label=%s stage=%s input_texture=%d output_texture=%d descriptor_id=%d amount=%.2f" %
                             (index + 1, label, stage["name"], source_id, output_id,
                              stage["id"], stage["amount"]))
                    source_id = output_id
                return source_id

            def publish_preview(candidate_id, label):
                nonlocal retained_preview, last_good_preview, last_good_effect, previous_preview_released
                previous_id = int(self.pipeline_output_target_id)
                previous_effect = self.effect
                self.pipeline_output_target_id = int(candidate_id)
                self.effect = "pipeline_preview"
                try:
                    self._render()
                except Exception:
                    self.pipeline_output_target_id = previous_id
                    self.effect = previous_effect
                    raise
                retained_preview = int(candidate_id)
                last_good_preview = retained_preview
                last_good_effect = "pipeline_preview"
                if previous_id > 0 and previous_id != retained_preview:
                    released = bool(self._future("delete_texture", Integer(self.renderer_id), Long(previous_id)))
                    if not released:
                        raise RuntimeError(label + ": previous preview release failed: " + self._read_last_error())
                    if previous_id in targets:
                        targets.remove(previous_id)
                    if previous_id in created_target_ids:
                        released_target_ids.append(previous_id)
                    if previous_id == original_preview:
                        previous_preview_released = True
                    self.log("COMPOSITION PREVIOUS PREVIEW RELEASED: id=%d" % previous_id)
                self.log("COMPOSITION PREVIEW PUBLISHED: label=%s texture_id=%d" % (label, retained_preview))

            first_output = execute_composition("baseline")
            if first_output is None:
                raise RuntimeError("Baseline composition unexpectedly rejected a stage")
            publish_preview(first_output, "baseline")
            self.log("MULTI-PASS BASELINE PASS: order=invert->sepia->grayscale final_texture=%d" % retained_preview)

            old_middle = stages[1]
            if not bool(self._future("unregister_custom_shader", Integer(self.renderer_id), Long(old_middle["id"]))):
                raise RuntimeError("Middle stage descriptor could not be removed before replacement")
            descriptors.remove(old_middle)
            replacement = register_stage("sepia_replacement", "custom.shader_lab.composition.sepia.replacement",
                                         replacement_gles2, replacement_gles3, 0.68)
            stages[1] = replacement
            old_middle_absent = not bool(self._future(
                "has_custom_shader", Integer(self.renderer_id),
                Long(old_middle["id"]), Integer(old_middle["revision"])))
            if not old_middle_absent:
                raise RuntimeError("Removed middle-stage descriptor is still discoverable")
            self.log("COMPOSITION STAGE REPLACED: old_descriptor=%d new_descriptor=%d stage_index=2 old_absent=true new_present=true" %
                     (old_middle["id"], replacement["id"]))
            replaced_output = execute_composition("after-stage-replacement")
            if replaced_output is None:
                raise RuntimeError("Composition failed after middle-stage replacement")
            publish_preview(replaced_output, "after-stage-replacement")
            self.log("MULTI-PASS STAGE REPLACEMENT PASS: stage=2 descriptor_replaced=true downstream_stage_executed=true preview_updated=true")

            previous_valid_preview = int(self.pipeline_output_target_id)
            failure_output = execute_composition("failure-probe", fail_at=1)
            if failure_output is not None:
                raise RuntimeError("Injected invalid descriptor unexpectedly completed composition")
            if int(self.pipeline_output_target_id) != previous_valid_preview or self.effect != "pipeline_preview":
                raise RuntimeError("Previous valid preview was not preserved after composition failure")
            self.log("MULTI-PASS FAILURE ISOLATION PASS: failed_stage=2 previous_preview=%d preserved=true" %
                     previous_valid_preview)

            recovered_output = execute_composition("recovery")
            if recovered_output is None:
                raise RuntimeError("Valid composition did not recover after the rejected stage")
            publish_preview(recovered_output, "recovery")
            completed = True
        except Exception as error:
            self.plugin.log_exception("Multi-Pass Shader Composition FAILED", error)
            self.set_status("Multi-Pass Shader Composition · FAIL")
        finally:
            for stage in reversed(descriptors):
                try:
                    released = bool(self._future("unregister_custom_shader", Integer(self.renderer_id), Long(stage["id"])))
                    if not released:
                        cleanup_ok = False
                    self.log("Composition descriptor cleanup: stage=%s id=%d released=%s" %
                             (stage["name"], stage["id"], str(released)))
                except Exception as error:
                    cleanup_ok = False
                    self.log("WARNING: composition descriptor cleanup failed: " + str(error))
            for target_id in list(targets):
                if target_id > 0 and target_id != retained_preview and self.session_id > 0:
                    try:
                        released = bool(self._future("delete_texture", Integer(self.renderer_id), Long(target_id)))
                        if not released:
                            cleanup_ok = False
                            self.log("WARNING: composition target cleanup rejected: id=%d error=%s" %
                                     (target_id, self._read_last_error()))
                        else:
                            released_target_ids.append(target_id)
                            self.log("Composition target cleanup: id=%d released=true" % target_id)
                    except Exception as error:
                        cleanup_ok = False
                        self.log("WARNING: composition target cleanup failed: " + str(error))
            if not completed:
                self.pipeline_output_target_id = last_good_preview
                self.effect = last_good_effect
                if self.session_id > 0 and not self.closed:
                    try:
                        self._render()
                    except Exception as error:
                        self.log("WARNING: composition previous-preview restoration failed: " + str(error))
            descriptors_absent = True
            for descriptor_id, revision in registered_descriptor_ids:
                try:
                    still_present = bool(self._future("has_custom_shader", Integer(self.renderer_id),
                                                      Long(descriptor_id), Integer(revision)))
                    if still_present:
                        descriptors_absent = False
                        cleanup_ok = False
                        self.log("WARNING: composition descriptor remains registered: id=%d" % descriptor_id)
                except Exception as error:
                    descriptors_absent = False
                    cleanup_ok = False
                    self.log("WARNING: composition descriptor state query failed: id=%d error=%s" %
                             (descriptor_id, str(error)))
            if completed and original_preview > 0 and not previous_preview_released:
                cleanup_ok = False
                self.log("WARNING: previous published preview was not released: id=%d" % original_preview)
            created_set = set(created_target_ids)
            released_set = set(released_target_ids)
            retained_set = set([retained_preview]) if retained_preview > 0 else set()
            target_cleanup_verified = (created_set == (released_set | retained_set) and
                                       not (released_set & retained_set))
            if not target_cleanup_verified:
                cleanup_ok = False
                self.log("WARNING: composition target accounting mismatch: created=%d released=%d retained=%d" %
                         (len(created_set), len(released_set), len(retained_set)))
            self.pipeline_last_cleanup_snapshot = {
                "target_size": size,
                "source_texture_id": source_texture_id,
                "previous_preview_id": original_preview,
                "previous_preview_released": previous_preview_released,
                "descriptor_ids": [item[0] for item in registered_descriptor_ids],
                "descriptors_absent": descriptors_absent,
                "created_target_ids": list(created_target_ids),
                "released_target_ids": list(released_target_ids),
                "retained_preview": retained_preview,
                "target_cleanup_verified": target_cleanup_verified,
                "cleanup_ok": cleanup_ok,
            }
            self.pipeline_last_cleanup_ok = cleanup_ok
            self.log("MULTI-PASS COMPOSITION CLEANUP: success=%s descriptors=%d transient_targets=%d retained_preview=%d" %
                     (str(cleanup_ok), len(descriptors), len(targets), retained_preview))
            if completed and cleanup_ok:
                self.log("MULTI-PASS SHADER COMPOSITION PASS: baseline=3/3 replacement=3/3 failure_rejected=true recovery=3/3 preview_preserved=true ping_pong=true cleanup_ok=true")
                self.set_status("Multi-Pass Shader Composition · PASS")
            elif not cleanup_ok:
                self.set_status("Multi-Pass Shader Composition · CLEANUP WARNING")
            if release_busy:
                with self.lock:
                    self.texture_benchmark_running = False
            if not completed:
                self.log("MULTI-PASS SHADER COMPOSITION INCOMPLETE: inspect the first ERROR above")
        return bool(completed and cleanup_ok)

    def run_custom_shader_multipass_soak_test(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_multipass_soak_test)

    def _run_custom_shader_multipass_soak_test(self):
        cycles = 12
        completed = 0
        started = time.perf_counter()
        try:
            if self.session_id <= 0 or self.texture_id <= 0:
                raise RuntimeError("Multi-Pass Composition Soak requires an attached GLES session")
            self.log("MULTI-PASS COMPOSITION SOAK STARTED: cycles=%d stages=3 replacement=true failure_probe=true recovery=true" % cycles)
            for cycle in range(1, cycles + 1):
                with self.lock:
                    if self.closed:
                        raise RuntimeError("Shader Lab session closed during Multi-Pass Soak")
                self.log("MULTI-PASS SOAK CYCLE %d/%d START" % (cycle, cycles))
                passed = self._run_custom_shader_multipass_composition_test(release_busy=False)
                if not passed:
                    raise RuntimeError("Composition lifecycle failed during soak cycle %d" % cycle)
                if not self.pipeline_last_cleanup_ok:
                    raise RuntimeError("Composition cleanup failed during soak cycle %d" % cycle)
                completed += 1
                self.log("MULTI-PASS SOAK CYCLE %d/%d PASS: valid_stage_executions=9 expected_failures=1 replacement=true recovery=true cleanup_ok=true retained_preview=%d" %
                         (cycle, cycles, int(self.pipeline_output_target_id)))
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            self.log("MULTI-PASS SHADER COMPOSITION SOAK PASS: cycles=%d valid_stage_executions=%d expected_failures=%d replacements=%d recoveries=%d cleanup_ok=true elapsed_ms=%.2f final_preview=%d" %
                     (completed, completed * 9, completed, completed, completed,
                      elapsed_ms, int(self.pipeline_output_target_id)))
            self.set_status("Multi-Pass Composition Soak · PASS")
        except Exception as error:
            self.plugin.log_exception("Multi-Pass Shader Composition Soak FAILED", error)
            self.set_status("Multi-Pass Composition Soak · FAIL")
        finally:
            with self.lock:
                self.texture_benchmark_running = False
            if completed != cycles:
                self.log("MULTI-PASS SHADER COMPOSITION SOAK INCOMPLETE: completed_cycles=%d expected_cycles=%d" %
                         (completed, cycles))

    def run_custom_shader_multipass_extended_soak_test(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_multipass_extended_soak_test)

    def _run_custom_shader_multipass_extended_soak_test(self):
        cycles = 24
        target_sizes = (256, 512, 768, 1024)
        completed = 0
        started = time.perf_counter()
        size_counts = {}
        try:
            if self.session_id <= 0 or self.texture_id <= 0:
                raise RuntimeError("Extended Multi-Pass Soak requires an attached GLES session")
            self.log("MULTI-PASS EXTENDED SOAK STARTED: cycles=%d target_sizes=%s stages=3 replacement=true failure_probe=true recovery=true resource_audit=true" %
                     (cycles, ",".join([str(value) for value in target_sizes])))
            for cycle in range(1, cycles + 1):
                with self.lock:
                    if self.closed:
                        raise RuntimeError("Shader Lab session closed during Extended Multi-Pass Soak")
                size = target_sizes[(cycle - 1) % len(target_sizes)]
                self.log("MULTI-PASS EXTENDED SOAK CYCLE %d/%d START: target_size=%dx%d" %
                         (cycle, cycles, size, size))
                cycle_bitmap = None
                cycle_source_texture_id = 0
                source_released = False
                try:
                    cycle_bitmap = self._make_test_bitmap(size)
                    cycle_source_texture_id = int(self._future(
                        "create_texture", Integer(self.renderer_id)))
                    if cycle_source_texture_id <= 0:
                        raise RuntimeError("Extended soak source texture allocation failed: " +
                                           self._read_last_error())
                    uploaded = bool(self._future(
                        "upload_bitmap", Integer(self.renderer_id),
                        Long(cycle_source_texture_id), cycle_bitmap))
                    if not uploaded:
                        raise RuntimeError("Extended soak source upload failed at %dx%d: %s" %
                                           (size, size, self._read_last_error()))
                    self.log("MULTI-PASS EXTENDED SOAK SOURCE READY: texture_id=%d size=%dx%d rgba8=true" %
                             (cycle_source_texture_id, size, size))
                    passed = self._run_custom_shader_multipass_composition_test(
                        release_busy=False, target_size=size,
                        source_texture_id=cycle_source_texture_id)
                    if not passed:
                        raise RuntimeError("Composition lifecycle failed during extended soak cycle %d" % cycle)
                finally:
                    if cycle_source_texture_id > 0:
                        try:
                            if self.session_id > 0:
                                source_released = bool(self._future(
                                    "delete_texture", Integer(self.renderer_id),
                                    Long(cycle_source_texture_id)))
                            else:
                                self.log("WARNING: source texture cleanup skipped because Engine session is detached")
                        except Exception as cleanup_error:
                            self.log("WARNING: extended soak source texture cleanup failed: " +
                                     str(cleanup_error))
                        self.log("MULTI-PASS EXTENDED SOAK SOURCE CLEANUP: texture_id=%d released=%s" %
                                 (cycle_source_texture_id, str(source_released)))
                    if cycle_bitmap is not None:
                        try:
                            cycle_bitmap.recycle()
                        except Exception:
                            pass
                if cycle_source_texture_id <= 0 or not source_released:
                    raise RuntimeError("Extended soak source texture cleanup failed during cycle %d" % cycle)
                snapshot = getattr(self, "pipeline_last_cleanup_snapshot", None)
                if not snapshot or not snapshot.get("cleanup_ok"):
                    raise RuntimeError("Composition cleanup failed during extended soak cycle %d" % cycle)
                if int(snapshot.get("source_texture_id", 0)) != cycle_source_texture_id:
                    raise RuntimeError("Composition source texture audit mismatch during cycle %d" % cycle)
                if int(snapshot.get("target_size", 0)) != size:
                    raise RuntimeError("Render Target size mismatch during extended soak cycle %d" % cycle)
                if not snapshot.get("descriptors_absent"):
                    raise RuntimeError("Descriptor leak detected after extended soak cycle %d" % cycle)
                if not snapshot.get("target_cleanup_verified"):
                    raise RuntimeError("Render Target accounting failed during extended soak cycle %d" % cycle)
                if int(snapshot.get("retained_preview", 0)) != int(self.pipeline_output_target_id):
                    raise RuntimeError("Published preview does not match retained target after cycle %d" % cycle)
                completed += 1
                size_counts[size] = size_counts.get(size, 0) + 1
                self.log("MULTI-PASS EXTENDED SOAK CYCLE %d/%d PASS: target_size=%dx%d source_texture=%d source_released=true valid_stage_executions=9 expected_failures=1 descriptors_absent=true created_targets=%d released_targets=%d retained_preview=%d target_accounting=PASS cleanup_ok=true" %
                         (cycle, cycles, size, size, cycle_source_texture_id,
                          len(snapshot["created_target_ids"]), len(snapshot["released_target_ids"]),
                          int(snapshot["retained_preview"])))
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            size_summary = ",".join(["%s:%s" % (key, size_counts[key]) for key in sorted(size_counts)])
            self.log("MULTI-PASS SHADER COMPOSITION EXTENDED SOAK PASS: cycles=%d valid_stage_executions=%d expected_failures=%d replacements=%d recoveries=%d descriptors_absent=true target_accounting=PASS cleanup_ok=true size_cycles=%s elapsed_ms=%.2f final_preview=%d" %
                     (completed, completed * 9, completed, completed, completed,
                      size_summary, elapsed_ms, int(self.pipeline_output_target_id)))
            self.set_status("Multi-Pass Extended Soak · PASS")
        except Exception as error:
            self.plugin.log_exception("Multi-Pass Shader Composition Extended Soak FAILED", error)
            self.set_status("Multi-Pass Extended Soak · FAIL")
        finally:
            with self.lock:
                self.texture_benchmark_running = False
            if completed != cycles:
                self.log("MULTI-PASS SHADER COMPOSITION EXTENDED SOAK INCOMPLETE: completed_cycles=%d expected_cycles=%d" %
                         (completed, cycles))

    def run_custom_shader_multipass_resource_soak_test(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_multipass_resource_soak_test)

    def _run_custom_shader_multipass_resource_soak_test(self):
        cycles = 120
        round_size = 24
        target_sizes = (256, 512, 768, 1024)
        completed = 0
        size_counts = {}
        source_allocations = 0
        source_releases = 0
        target_allocations = 0
        target_releases = 0
        descriptor_registrations = 0
        previous_preview_releases = 0
        memory_samples = []
        started = time.perf_counter()
        try:
            if self.session_id <= 0 or self.texture_id <= 0:
                raise RuntimeError("Multi-Pass Resource Soak requires an attached GLES session")
            baseline_memory = self._read_memory_snapshot()
            memory_samples.append((0, baseline_memory))
            self.log("MULTI-PASS RESOURCE SOAK STARTED: cycles=%d rounds=%d cycles_per_round=%d target_sizes=%s stages=3 replacement=true failure_probe=true recovery=true resource_audit=true forced_gc=false" %
                     (cycles, cycles // round_size, round_size, ",".join([str(value) for value in target_sizes])))
            self.log("MULTI-PASS RESOURCE SOAK MEMORY BASELINE: java_heap_used_kb=%d java_heap_total_kb=%d native_heap_allocated_kb=%d native_heap_size_kb=%d" %
                     (baseline_memory.get("java_heap_used_bytes", 0) // 1024,
                      baseline_memory.get("java_heap_total_bytes", 0) // 1024,
                      baseline_memory.get("native_heap_allocated_bytes", 0) // 1024,
                      baseline_memory.get("native_heap_size_bytes", 0) // 1024))
            for cycle in range(1, cycles + 1):
                with self.lock:
                    if self.closed:
                        raise RuntimeError("Shader Lab session closed during Multi-Pass Resource Soak")
                size = target_sizes[(cycle - 1) % len(target_sizes)]
                round_number = ((cycle - 1) // round_size) + 1
                previous_preview_id = int(self.pipeline_output_target_id)
                cycle_bitmap = None
                cycle_source_texture_id = 0
                source_released = False
                self.log("MULTI-PASS RESOURCE SOAK CYCLE %d/%d START: round=%d/5 target_size=%dx%d previous_preview=%d" %
                         (cycle, cycles, round_number, size, size, previous_preview_id))
                try:
                    cycle_bitmap = self._make_test_bitmap(size)
                    cycle_source_texture_id = int(self._future("create_texture", Integer(self.renderer_id)))
                    if cycle_source_texture_id <= 0:
                        raise RuntimeError("Resource soak source texture allocation failed: " + self._read_last_error())
                    source_allocations += 1
                    uploaded = bool(self._future("upload_bitmap", Integer(self.renderer_id),
                                                 Long(cycle_source_texture_id), cycle_bitmap))
                    if not uploaded:
                        raise RuntimeError("Resource soak source upload failed at %dx%d: %s" %
                                           (size, size, self._read_last_error()))
                    self.log("MULTI-PASS RESOURCE SOAK SOURCE READY: texture_id=%d size=%dx%d rgba8=true" %
                             (cycle_source_texture_id, size, size))
                    passed = self._run_custom_shader_multipass_composition_test(
                        release_busy=False, target_size=size, source_texture_id=cycle_source_texture_id)
                    if not passed:
                        raise RuntimeError("Composition lifecycle failed during resource soak cycle %d" % cycle)
                finally:
                    if cycle_source_texture_id > 0:
                        try:
                            if self.session_id > 0:
                                source_released = bool(self._future("delete_texture", Integer(self.renderer_id),
                                                                    Long(cycle_source_texture_id)))
                            else:
                                self.log("WARNING: resource soak source cleanup skipped because Engine session is detached")
                        except Exception as cleanup_error:
                            self.log("WARNING: resource soak source texture cleanup failed: " + str(cleanup_error))
                        self.log("MULTI-PASS RESOURCE SOAK SOURCE CLEANUP: texture_id=%d released=%s" %
                                 (cycle_source_texture_id, str(source_released)))
                    if cycle_bitmap is not None:
                        try:
                            cycle_bitmap.recycle()
                        except Exception as recycle_error:
                            self.log("WARNING: resource soak Bitmap recycle failed: " + str(recycle_error))
                if cycle_source_texture_id <= 0 or not source_released:
                    raise RuntimeError("Resource soak source texture cleanup failed during cycle %d" % cycle)
                source_releases += 1
                snapshot = getattr(self, "pipeline_last_cleanup_snapshot", None)
                if not snapshot or not snapshot.get("cleanup_ok"):
                    raise RuntimeError("Composition cleanup failed during resource soak cycle %d" % cycle)
                if int(snapshot.get("source_texture_id", 0)) != cycle_source_texture_id:
                    raise RuntimeError("Composition source texture audit mismatch during cycle %d" % cycle)
                if int(snapshot.get("target_size", 0)) != size:
                    raise RuntimeError("Render Target size mismatch during resource soak cycle %d" % cycle)
                if not snapshot.get("descriptors_absent") or not snapshot.get("target_cleanup_verified"):
                    raise RuntimeError("Descriptor/Render Target cleanup audit failed during cycle %d" % cycle)
                if int(snapshot.get("previous_preview_id", -1)) != previous_preview_id:
                    raise RuntimeError("Previous preview identity mismatch during cycle %d" % cycle)
                if previous_preview_id > 0 and not snapshot.get("previous_preview_released"):
                    raise RuntimeError("Previous preview was not released during cycle %d" % cycle)
                if int(snapshot.get("retained_preview", 0)) != int(self.pipeline_output_target_id):
                    raise RuntimeError("Published preview does not match retained target after cycle %d" % cycle)
                if int(self.pipeline_output_target_id) <= 0 or int(self.pipeline_output_target_id) == previous_preview_id:
                    raise RuntimeError("Preview was not replaced with a fresh target during cycle %d" % cycle)
                created_count = len(snapshot.get("created_target_ids", []))
                released_count = len(snapshot.get("released_target_ids", []))
                descriptor_count = len(snapshot.get("descriptor_ids", []))
                if created_count != 8 or released_count != 7 or descriptor_count != 4:
                    raise RuntimeError("Unexpected per-cycle resource accounting at cycle %d: targets=%d/%d descriptors=%d" %
                                       (cycle, created_count, released_count, descriptor_count))
                target_allocations += created_count
                target_releases += released_count
                descriptor_registrations += descriptor_count
                if previous_preview_id > 0:
                    previous_preview_releases += 1
                completed += 1
                size_counts[size] = size_counts.get(size, 0) + 1
                self.log("MULTI-PASS RESOURCE SOAK CYCLE %d/%d PASS: round=%d/5 target_size=%dx%d source=%d source_released=true descriptors_registered=%d descriptors_absent=true targets_created=%d targets_released=%d previous_preview=%d previous_preview_released=%s retained_preview=%d target_accounting=PASS cleanup_ok=true" %
                         (cycle, cycles, round_number, size, size, cycle_source_texture_id,
                          descriptor_count, created_count, released_count, previous_preview_id,
                          str(snapshot.get("previous_preview_released")), int(snapshot["retained_preview"])))
                if cycle % round_size == 0:
                    memory = self._read_memory_snapshot()
                    memory_samples.append((cycle, memory))
                    ju = memory.get("java_heap_used_bytes", -1)
                    nu = memory.get("native_heap_allocated_bytes", -1)
                    jb = baseline_memory.get("java_heap_used_bytes", -1)
                    nb = baseline_memory.get("native_heap_allocated_bytes", -1)
                    jd = (ju - jb) // 1024 if ju >= 0 and jb >= 0 else None
                    nd = (nu - nb) // 1024 if nu >= 0 and nb >= 0 else None
                    self.log("MULTI-PASS RESOURCE SOAK MEMORY CHECKPOINT: cycles=%d/120 java_heap_used_kb=%s java_delta_from_start_kb=%s native_heap_allocated_kb=%s native_delta_from_start_kb=%s native_heap_size_kb=%d" %
                             (cycle, str(ju // 1024 if ju >= 0 else "unavailable"), str(jd),
                              str(nu // 1024 if nu >= 0 else "unavailable"), str(nd),
                              memory.get("native_heap_size_bytes", 0) // 1024))
                    self.log("MULTI-PASS RESOURCE SOAK ROUND PASS: round=%d/5 completed_cycles=%d source_allocations=%d source_releases=%d target_allocations=%d target_releases=%d descriptor_registrations=%d previous_preview_releases=%d" %
                             (round_number, completed, source_allocations, source_releases,
                              target_allocations, target_releases, descriptor_registrations, previous_preview_releases))
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            final_memory = memory_samples[-1][1]
            jb = baseline_memory.get("java_heap_used_bytes", -1)
            ju = final_memory.get("java_heap_used_bytes", -1)
            nb = baseline_memory.get("native_heap_allocated_bytes", -1)
            nu = final_memory.get("native_heap_allocated_bytes", -1)
            java_delta = (ju - jb) // 1024 if jb >= 0 and ju >= 0 else -1
            native_delta = (nu - nb) // 1024 if nb >= 0 and nu >= 0 else -1
            size_summary = ",".join(["%s:%s" % (key, size_counts[key]) for key in sorted(size_counts)])
            if source_allocations != cycles or source_releases != cycles:
                raise RuntimeError("Source texture allocation/release totals do not balance")
            if target_allocations != cycles * 8 or target_releases != cycles * 7:
                raise RuntimeError("Render Target allocation/release totals do not balance")
            if descriptor_registrations != cycles * 4:
                raise RuntimeError("Descriptor registration total mismatch")
            self.log("MULTI-PASS SHADER COMPOSITION RESOURCE SOAK PASS: cycles=%d rounds=5 valid_stage_executions=%d expected_failures=%d replacements=%d recoveries=%d source_allocations=%d source_releases=%d target_allocations=%d target_releases=%d descriptor_registrations=%d descriptors_absent=true previous_preview_releases=%d target_accounting=PASS cleanup_ok=true size_cycles=%s java_heap_delta_kb=%d native_heap_delta_kb=%d elapsed_ms=%.2f final_preview=%d" %
                     (completed, completed * 9, completed, completed, completed,
                      source_allocations, source_releases, target_allocations, target_releases,
                      descriptor_registrations, previous_preview_releases, size_summary,
                      java_delta, native_delta, elapsed_ms, int(self.pipeline_output_target_id)))
            self.log("MULTI-PASS RESOURCE SOAK MEMORY NOTE: Java heap and Android native heap are process-level diagnostics only; GPU/driver allocation size is not exposed by this Engine API; no forced GC was requested.")
            self.set_status("Multi-Pass Resource Soak · PASS")
        except Exception as error:
            self.plugin.log_exception("Multi-Pass Shader Composition Resource Soak FAILED", error)
            self.set_status("Multi-Pass Resource Soak · FAIL")
        finally:
            with self.lock:
                self.texture_benchmark_running = False
            if completed != cycles:
                self.log("MULTI-PASS SHADER COMPOSITION RESOURCE SOAK INCOMPLETE: completed_cycles=%d expected_cycles=%d" %
                         (completed, cycles))



    def run_custom_shader_multipass_surface_recovery_test(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_multipass_surface_recovery_test)

    def _run_custom_shader_multipass_surface_recovery_test(self):
        cycles = 3
        surface_texture = self.surface_texture
        original_width = int(self.surface_width)
        original_height = int(self.surface_height)
        original_effect = self.effect
        original_sources = (self.custom_shader_gles2_source,
                            self.custom_shader_gles3_source)
        original_amount = float(self.custom_shader_amount)
        original_shader_was_registered = self.custom_shader_id > 0
        renderer_id = int(self.renderer_id)
        initial_session_id = int(self.session_id)
        completed_cycles = 0
        composition_runs = 0
        completed = False
        cleanup_ok = True

        if initial_session_id <= 0 or self.texture_id <= 0 or surface_texture is None:
            with self.lock:
                self.texture_benchmark_running = False
            raise RuntimeError("Multi-Pass Surface Recovery requires an attached TextureView Surface")
        if self.pipeline_output_target_id > 0 or original_effect == "pipeline_preview":
            self.log("MULTI-PASS SURFACE RECOVERY SKIPPED: close/reset the existing Pipeline Preview before running; user preview will not be overwritten")
            self.set_status("Surface Recovery · skipped (active Pipeline Preview)")
            with self.lock:
                self.texture_benchmark_running = False
            return

        self.log("MULTI-PASS SURFACE RECOVERY STARTED: detach_reattach_cycles=%d composition_runs=%d initial_session=%d renderer_id=%d surface=%dx%d surface_texture_retained=true platform_destroy_callback=false" %
                 (cycles, cycles + 1, initial_session_id, renderer_id,
                  original_width, original_height))

        def run_and_verify_composition(label):
            nonlocal composition_runs
            if not self._run_custom_shader_multipass_composition_test(release_busy=False):
                raise RuntimeError("Multi-Pass composition failed during " + label)
            composition_runs += 1
            snapshot = getattr(self, "pipeline_last_cleanup_snapshot", None)
            if not snapshot or not snapshot.get("cleanup_ok"):
                raise RuntimeError("Composition cleanup snapshot failed during " + label)
            if not snapshot.get("descriptors_absent") or not snapshot.get("target_cleanup_verified"):
                raise RuntimeError("Composition descriptor/target audit failed during " + label)
            if int(snapshot.get("source_texture_id", 0)) != int(self.texture_id):
                raise RuntimeError("Composition did not use the current session source texture during " + label)
            if int(snapshot.get("retained_preview", 0)) <= 0:
                raise RuntimeError("Composition did not publish a retained preview during " + label)
            if int(snapshot.get("retained_preview", 0)) != int(self.pipeline_output_target_id):
                raise RuntimeError("Published preview handle mismatch during " + label)
            return int(snapshot["retained_preview"])

        try:
            preview_id = run_and_verify_composition("initial session")
            self.log("MULTI-PASS SURFACE RECOVERY BASELINE PASS: session=%d source_texture=%d preview=%d composition_cleanup=true" %
                     (self.session_id, self.texture_id, preview_id))

            for cycle in range(1, cycles + 1):
                with self.lock:
                    if self.closed:
                        raise RuntimeError("Shader Lab session closed during Surface Recovery")
                old_session_id = int(self.session_id)
                old_source_texture_id = int(self.texture_id)
                old_preview_id = int(self.pipeline_output_target_id)
                if old_session_id <= 0 or old_source_texture_id <= 0 or old_preview_id <= 0:
                    raise RuntimeError("Surface Recovery cycle began without a complete live composition")
                self.log("MULTI-PASS SURFACE RECOVERY CYCLE %d/%d DETACH BEGIN: session=%d source_texture=%d preview=%d" %
                         (cycle, cycles, old_session_id, old_source_texture_id, old_preview_id))

                with self.lock:
                    self.effect = "normal"
                self._detach_surface_worker()
                if (self.session_id != 0 or self.texture_id != 0
                        or self.pipeline_output_target_id != 0
                        or self.custom_shader_target_id != 0
                        or self.blur_texture_id != 0
                        or self.effects_output_target_id != 0
                        or self.color_adjust_target_id != 0
                        or self.custom_shader_id != 0):
                    raise RuntimeError("Surface detach left session-owned texture or shader handles alive")
                self.log("MULTI-PASS SURFACE RECOVERY DETACH PASS: cycle=%d old_session=%d all_session_handles_cleared=true" %
                         (cycle, old_session_id))

                self._attach_and_render(surface_texture, original_width, original_height)
                if self.session_id <= 0 or self.session_id == old_session_id:
                    raise RuntimeError("Surface reattach did not create a fresh Engine session")
                if self.renderer_id != renderer_id:
                    raise RuntimeError("Renderer identity changed during Surface recovery")
                if self.texture_id <= 0 or self.pipeline_output_target_id != 0:
                    raise RuntimeError("Fresh session did not create a clean source texture state")
                if self.surface_texture is not surface_texture:
                    raise RuntimeError("SurfaceTexture identity changed during controlled EGL reattach")
                new_session_id = int(self.session_id)
                new_source_texture_id = int(self.texture_id)
                self.log("MULTI-PASS SURFACE RECOVERY REATTACH PASS: cycle=%d old_session=%d new_session=%d renderer_id=%d source_texture=%d surface_texture_retained=true" %
                         (cycle, old_session_id, new_session_id, self.renderer_id,
                          new_source_texture_id))

                recovered_preview_id = run_and_verify_composition("recovery cycle %d" % cycle)
                if self.session_id != new_session_id or self.renderer_id != renderer_id:
                    raise RuntimeError("Session/Renderer identity changed during recovered composition")
                completed_cycles += 1
                self.log("MULTI-PASS SURFACE RECOVERY CYCLE %d/%d PASS: old_session=%d new_session=%d old_source=%d new_source=%d old_preview=%d recovered_preview=%d composition_recovered=true descriptors_absent=true targets_accounted=true cleanup_ok=true" %
                         (cycle, cycles, old_session_id, new_session_id,
                          old_source_texture_id, new_source_texture_id,
                          old_preview_id, recovered_preview_id))

            completed = True
        except Exception as error:
            self.plugin.log_exception("Multi-Pass Shader Composition Surface Recovery FAILED", error)
            self.set_status("Multi-Pass Surface Recovery · FAIL")
        finally:
            if self.session_id <= 0 and not self.closed:
                try:
                    with self.lock:
                        self.effect = "normal"
                    self._attach_and_render(surface_texture, original_width, original_height)
                except Exception as cleanup_error:
                    cleanup_ok = False
                    self.log("WARNING: Surface Recovery could not restore an attached session: " + str(cleanup_error))

            if self.session_id > 0 and self.pipeline_output_target_id > 0:
                test_preview_id = int(self.pipeline_output_target_id)
                try:
                    released = bool(self._future("delete_texture", Integer(self.renderer_id),
                                                 Long(test_preview_id)))
                    if released:
                        self.pipeline_output_target_id = 0
                    else:
                        cleanup_ok = False
                        self.log("WARNING: Surface Recovery test preview release rejected: id=%d error=%s" %
                                 (test_preview_id, self._read_last_error()))
                except Exception as cleanup_error:
                    cleanup_ok = False
                    self.log("WARNING: Surface Recovery test preview release failed: " + str(cleanup_error))

            self.custom_shader_gles2_source = original_sources[0]
            self.custom_shader_gles3_source = original_sources[1]
            self.custom_shader_amount = original_amount
            with self.lock:
                self.effect = original_effect
            if self.session_id > 0 and not self.closed:
                try:
                    if original_effect == "custom_shader" or original_shader_was_registered:
                        self._register_custom_shader_worker()
                    self._render()
                except Exception as cleanup_error:
                    cleanup_ok = False
                    self.log("WARNING: Multi-Pass Surface Recovery state restoration failed: " + str(cleanup_error))

            if self.session_id > 0 and not self.closed and (
                    self.surface_width != original_width or self.surface_height != original_height):
                try:
                    self._attach_and_render(surface_texture, original_width, original_height)
                except Exception as cleanup_error:
                    cleanup_ok = False
                    self.log("WARNING: Surface Recovery size restoration failed: " + str(cleanup_error))

            with self.lock:
                self.texture_benchmark_running = False
            if not completed:
                self.log("MULTI-PASS SURFACE RECOVERY INCOMPLETE: completed_cycles=%d expected_cycles=%d composition_runs=%d" %
                         (completed_cycles, cycles, composition_runs))
            if not cleanup_ok:
                self.log("MULTI-PASS SURFACE RECOVERY CLEANUP WARNING: state restoration was not fully confirmed")
            elif completed:
                self.log("MULTI-PASS SURFACE RECOVERY RESTORE PASS: original_effect=%s shader_configuration_restored=true test_preview_released=true" %
                         original_effect)

        if completed and cleanup_ok:
            self.log("MULTI-PASS SHADER COMPOSITION SURFACE RECOVERY PASS: detach_reattach_cycles=%d composition_runs=%d successful_stage_executions=%d expected_failures=%d replacements=%d recoveries=%d renderer_stable=true fresh_sessions=true source_recreated=true preview_republished=true descriptor_cleanup=true target_cleanup=true state_restored=true" %
                     (completed_cycles, composition_runs, composition_runs * 9,
                      composition_runs, composition_runs, composition_runs))
            self.set_status("Multi-Pass Surface Recovery · PASS")
        elif completed:
            self.log("MULTI-PASS SHADER COMPOSITION SURFACE RECOVERY INCOMPLETE: cycles_passed=%d but state_cleanup_failed=true" %
                     completed_cycles)
            self.set_status("Multi-Pass Surface Recovery · CLEANUP WARNING")


    def run_custom_shader_multi_descriptor_test(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_multi_descriptor_test)

    def _run_custom_shader_multi_descriptor_test(self):
        descriptors = []
        targets = []
        entries = []
        completed = False
        cleanup_ok = True
        original_effect = self.effect
        original_preview = int(self.pipeline_output_target_id)
        if self.session_id <= 0 or self.texture_id <= 0:
            with self.lock:
                self.texture_benchmark_running = False
            raise RuntimeError("Multi-descriptor test requires an attached GLES session")

        size = int(self.texture_size)
        stages = (
            ("invert", "custom.shader_lab.multi.invert",
             """precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
void main() {
    vec4 source = texture2D(uTexture, vTexCoord);
    vec3 effected = vec3(1.0) - source.rgb;
    gl_FragColor = vec4(mix(source.rgb, effected, clamp(uParam_amount, 0.0, 1.0)), source.a);
}
""",
             """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
out vec4 fragColor;
void main() {
    vec4 source = texture(uTexture, vTexCoord);
    vec3 effected = vec3(1.0) - source.rgb;
    fragColor = vec4(mix(source.rgb, effected, clamp(uParam_amount, 0.0, 1.0)), source.a);
}
""", 0.23),
            ("sepia", "custom.shader_lab.multi.sepia",
             _CUSTOM_SEPIA_GLES2_SOURCE, _CUSTOM_SEPIA_GLES3_SOURCE, 0.61),
            ("grayscale", "custom.shader_lab.multi.grayscale",
             """precision mediump float;
varying vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
void main() {
    vec4 source = texture2D(uTexture, vTexCoord);
    float gray = dot(source.rgb, vec3(0.299, 0.587, 0.114));
    gl_FragColor = vec4(mix(source.rgb, vec3(gray), clamp(uParam_amount, 0.0, 1.0)), source.a);
}
""",
             """#version 300 es
precision mediump float;
in vec2 vTexCoord;
uniform sampler2D uTexture;
uniform float uParam_amount;
out vec4 fragColor;
void main() {
    vec4 source = texture(uTexture, vTexCoord);
    float gray = dot(source.rgb, vec3(0.299, 0.587, 0.114));
    fragColor = vec4(mix(source.rgb, vec3(gray), clamp(uParam_amount, 0.0, 1.0)), source.a);
}
""", 0.87),
        )

        def execute_entry(entry, amount):
            Array = _J("java.lang.reflect.Array")
            types = Array.newInstance(Integer.TYPE, 1)
            floats = Array.newInstance(Float.TYPE, 4)
            integers = Array.newInstance(Integer.TYPE, 1)
            Array.setInt(types, 0, 0)
            Array.setFloat(floats, 0, float(amount))
            Array.setFloat(floats, 1, 0.0)
            Array.setFloat(floats, 2, 0.0)
            Array.setFloat(floats, 3, 0.0)
            Array.setInt(integers, 0, 0)
            executed = bool(self._future(
                "execute_custom_shader", Integer(self.renderer_id),
                Long(self.texture_id), Long(entry["target_id"]),
                Long(entry["descriptor_id"]), Integer(entry["revision"]),
                types, floats, integers))
            if not executed:
                raise RuntimeError("Independent shader execution failed: name=%s error=%s" %
                                   (entry["name"], self._read_last_error()))
            present = bool(self._future(
                "has_custom_shader", Integer(self.renderer_id),
                Long(entry["descriptor_id"]), Integer(entry["revision"])))
            if not present:
                raise RuntimeError("Descriptor disappeared after execution: " + entry["name"])
            entry["last_amount"] = float(amount)
            self.log("INDEPENDENT SHADER EXECUTION PASS: name=%s descriptor_id=%d revision=%d amount=%.2f source=%d output=%d" %
                     (entry["name"], entry["descriptor_id"], entry["revision"],
                      float(amount), self.texture_id, entry["target_id"]))

        def present_entry(entry):
            self.pipeline_output_target_id = int(entry["target_id"])
            self.effect = "pipeline_preview"
            self._render()
            self.log("INDEPENDENT SHADER PREVIEW PASS: name=%s target=%d" %
                     (entry["name"], entry["target_id"]))

        self.log("Custom Shader Multi-Descriptor Isolation started: descriptors=3 independent_targets=3")
        try:
            for name, descriptor_name, source2, source3, amount in stages:
                target_id = int(self._future(
                    "create_render_target", Integer(self.renderer_id),
                    Integer(size), Integer(size)))
                if target_id <= 0:
                    raise RuntimeError("Render Target allocation failed for " + name + ": " +
                                       self._read_last_error())
                targets.append(target_id)
                metadata = self._custom_shader_metadata_arrays()
                descriptor_id = int(self._future(
                    "register_custom_shader", Integer(self.renderer_id),
                    String(descriptor_name), Integer(1), String(source2),
                    String(source3), *metadata))
                if descriptor_id <= 0:
                    raise RuntimeError("Descriptor registration failed for " + name + ": " +
                                       self._read_last_error())
                entry = {
                    "name": name,
                    "descriptor_id": descriptor_id,
                    "revision": 1,
                    "amount": float(amount),
                    "last_amount": None,
                    "target_id": target_id,
                }
                entries.append(entry)
                descriptors.append(entry)
                if len({int(item["descriptor_id"]) for item in entries}) != len(entries):
                    raise RuntimeError("Independent descriptor IDs are not unique")
                if len(set(targets)) != len(targets) or self.texture_id in targets:
                    raise RuntimeError("Independent Render Target IDs are not unique")
                present = bool(self._future(
                    "has_custom_shader", Integer(self.renderer_id),
                    Long(descriptor_id), Integer(1)))
                if not present:
                    raise RuntimeError("Descriptor lookup failed after registration: " + name)
                self.log("INDEPENDENT DESCRIPTOR REGISTERED: name=%s id=%d revision=1 target=%d amount=%.2f" %
                         (name, descriptor_id, target_id, amount))

            for entry in entries:
                execute_entry(entry, entry["amount"])
                present_entry(entry)

            # Change only the middle descriptor's parameter, then prove that
            # the other two descriptors still execute with their own snapshots.
            entries[1]["amount"] = 0.94
            execute_entry(entries[1], entries[1]["amount"])
            present_entry(entries[1])
            for entry in (entries[0], entries[2]):
                execute_entry(entry, entry["amount"])
                present_entry(entry)

            removed = entries[1]
            released = bool(self._future(
                "unregister_custom_shader", Integer(self.renderer_id),
                Long(removed["descriptor_id"])))
            if not released:
                raise RuntimeError("Middle descriptor unregister failed: " + removed["name"])
            descriptors.remove(removed)
            still_present = bool(self._future(
                "has_custom_shader", Integer(self.renderer_id),
                Long(removed["descriptor_id"]), Integer(removed["revision"])))
            if still_present:
                raise RuntimeError("Removed descriptor is still visible to Engine")
            self.log("INDEPENDENT DESCRIPTOR REMOVAL PASS: name=%s id=%d absent=true" %
                     (removed["name"], removed["descriptor_id"]))

            target_released = bool(self._future(
                "delete_texture", Integer(self.renderer_id), Long(removed["target_id"])))
            if not target_released:
                raise RuntimeError("Middle Render Target release failed: " + self._read_last_error())
            targets.remove(removed["target_id"])
            removed["target_id"] = 0
            self.log("INDEPENDENT TARGET REMOVAL PASS: name=%s released=true" % removed["name"])

            for entry in (entries[0], entries[2]):
                present = bool(self._future(
                    "has_custom_shader", Integer(self.renderer_id),
                    Long(entry["descriptor_id"]), Integer(entry["revision"])))
                if not present:
                    raise RuntimeError("Removing middle descriptor affected " + entry["name"])
                execute_entry(entry, entry["amount"])
                present_entry(entry)

            completed = True
        except Exception as error:
            self.plugin.log_exception("Custom Shader Multi-Descriptor Isolation failed", error)
            self.set_status("Multi-Descriptor Isolation · FAIL")
        finally:
            for entry in reversed(descriptors):
                try:
                    released = bool(self._future(
                        "unregister_custom_shader", Integer(self.renderer_id),
                        Long(entry["descriptor_id"])))
                    cleanup_ok = cleanup_ok and released
                    self.log("Multi-descriptor cleanup: name=%s id=%d released=%s" %
                             (entry["name"], entry["descriptor_id"], str(released)))
                except Exception as cleanup_error:
                    cleanup_ok = False
                    self.log("WARNING: multi-descriptor unregister failed: " + str(cleanup_error))
            for target_id in reversed(targets):
                try:
                    released = bool(self._future(
                        "delete_texture", Integer(self.renderer_id), Long(target_id)))
                    cleanup_ok = cleanup_ok and released
                    self.log("Multi-descriptor target cleanup: id=%d released=%s" %
                             (target_id, str(released)))
                except Exception as cleanup_error:
                    cleanup_ok = False
                    self.log("WARNING: multi-descriptor target release failed: " + str(cleanup_error))
            self.pipeline_output_target_id = original_preview
            self.effect = original_effect
            if self.session_id > 0 and not self.closed:
                try:
                    self._render()
                except Exception as cleanup_error:
                    cleanup_ok = False
                    self.log("WARNING: original Shader Lab preview restoration failed: " + str(cleanup_error))
            self.log("Multi-descriptor cleanup summary: success=%s descriptors_remaining=%d targets_remaining=%d" %
                     (str(cleanup_ok), len(descriptors), len(targets)))
            with self.lock:
                self.texture_benchmark_running = False
            if completed and cleanup_ok:
                self.log("CUSTOM SHADER MULTI-DESCRIPTOR ISOLATION PASS: registered=3 unique_descriptors=3 unique_targets=3 independent_amounts=true removed=1 remaining_active=2 cleanup_ok=true")
                self.set_status("Multi-Descriptor Isolation · PASS")
            else:
                self.log("CUSTOM SHADER MULTI-DESCRIPTOR ISOLATION INCOMPLETE: cleanup_ok=%s inspect the first ERROR above" %
                         str(cleanup_ok))
                self.set_status("Multi-Descriptor Isolation · FAIL")

    def run_custom_shader_parameter_stress_test(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
        self.enqueue(self._run_custom_shader_parameter_stress_test)

    def _run_custom_shader_parameter_stress_test(self):
        if self.session_id <= 0 or self.texture_id <= 0 or self.surface_texture is None:
            with self.lock:
                self.texture_benchmark_running = False
            raise RuntimeError("Parameter stress test requires an attached TextureView Surface")

        original_sources = (self.custom_shader_gles2_source,
                            self.custom_shader_gles3_source)
        original_amount = float(self.custom_shader_amount)
        original_effect = self.effect
        original_was_registered = self.custom_shader_id > 0
        update_count = 32
        final_amount = 0.37
        producer_started = threading.Event()
        producer_done = threading.Event()
        producer_errors = []
        producer = None
        completed = False
        execution_start = int(self.custom_shader_execution_count)
        revision_start = int(self.custom_shader_parameter_revision)

        self.log("Custom Shader Parameter Coalescing Stress started: updates=%d final_amount=%.2f" %
                 (update_count + 1, final_amount))
        try:
            with self.lock:
                self.effect = "normal"
            if self.custom_shader_id > 0:
                self._unregister_custom_shader_worker()

            self.custom_shader_gles2_source = _CUSTOM_GLES2_SOURCE
            self.custom_shader_gles3_source = _CUSTOM_GLES3_SOURCE
            self.custom_shader_amount = 0.5
            with self.lock:
                self.effect = "custom_shader"
            if not self._register_custom_shader_worker():
                raise RuntimeError("Parameter stress shader registration failed")

            # Establish a known-good active descriptor and output before updates.
            self._render()
            execution_start = int(self.custom_shader_execution_count)
            revision_start = int(self.custom_shader_parameter_revision)

            def produce_parameter_updates():
                try:
                    for index in range(update_count):
                        amount = float((index * 17) % 101) / 100.0
                        self.set_custom_shader_amount(amount, update_status=False)
                        if index == 0:
                            producer_started.set()
                        time.sleep(0.001)
                    self.set_custom_shader_amount(final_amount, update_status=False)
                    producer_started.set()
                except Exception as error:
                    producer_errors.append(error)
                finally:
                    producer_done.set()

            producer = threading.Thread(
                target=produce_parameter_updates,
                name="ShaderLabParameterProducer",
                daemon=True)
            producer.start()
            if not producer_started.wait(2.0):
                raise RuntimeError("Parameter producer did not start")

            # Run the same coalescing worker while updates arrive concurrently.
            self._render_custom_shader_latest()
            if not producer_done.wait(5.0):
                raise RuntimeError("Parameter producer did not finish")
            producer.join(1.0)
            if producer_errors:
                raise RuntimeError("Parameter producer failed: " + str(producer_errors[0]))

            # A final update may have landed just after the render loop observed
            # a stable revision. Drain it before validating the final snapshot.
            with self.lock:
                needs_final_render = (
                    self.custom_shader_render_pending
                    or self.custom_shader_last_executed_amount is None
                    or abs(float(self.custom_shader_last_executed_amount) - final_amount) > 0.0001)
            if needs_final_render:
                self._render_custom_shader_latest()

            with self.lock:
                revision_delta = int(self.custom_shader_parameter_revision) - revision_start
                execution_delta = int(self.custom_shader_execution_count) - execution_start
                last_amount = self.custom_shader_last_executed_amount
                pending = bool(self.custom_shader_render_pending)
            expected_updates = update_count + 1
            if revision_delta != expected_updates:
                raise RuntimeError("Parameter revision mismatch: expected=%d actual=%d" %
                                   (expected_updates, revision_delta))
            if last_amount is None or abs(float(last_amount) - final_amount) > 0.0001:
                raise RuntimeError("Latest parameter was not rendered: expected=%.2f actual=%s" %
                                   (final_amount, str(last_amount)))
            if execution_delta < 1 or pending:
                raise RuntimeError("Coalesced render worker did not settle: executions=%d pending=%s" %
                                   (execution_delta, str(pending)))

            completed = True
            self.log("CUSTOM SHADER PARAMETER COALESCING PASS: requested_updates=%d revisions=%d render_executions=%d coalesced_updates=%d final_amount=%.2f pending=%s" %
                     (expected_updates, revision_delta, execution_delta,
                      max(0, expected_updates - execution_delta), float(last_amount), str(pending)))
            self.set_status("Custom Shader Parameter Stress · PASS")
        finally:
            if producer is not None:
                producer.join(5.0)
                if producer.is_alive():
                    self.log("WARNING: parameter producer did not stop before cleanup")
            try:
                with self.lock:
                    self.effect = "normal"
                self._render_custom_shader_latest()
                if self.custom_shader_id > 0:
                    self._unregister_custom_shader_worker()
                self.custom_shader_gles2_source = original_sources[0]
                self.custom_shader_gles3_source = original_sources[1]
                self.custom_shader_amount = original_amount
                with self.lock:
                    self.effect = original_effect
                if self.session_id > 0 and (original_was_registered or original_effect == "custom_shader"):
                    self._register_custom_shader_worker()
                if self.session_id > 0:
                    self._render()
            except Exception as cleanup_error:
                self.log("WARNING: parameter stress state restoration failed: " + str(cleanup_error))
            with self.lock:
                self.texture_benchmark_running = False
            if not completed:
                self.log("CUSTOM SHADER PARAMETER COALESCING INCOMPLETE: inspect the first ERROR above")

    def _schedule_custom_shader_render_locked(self):
        self.custom_shader_parameter_revision += 1
        if not self.custom_shader_render_pending:
            self.custom_shader_render_pending = True
            self.ops.put((self._render_custom_shader_latest, ()))

    def _render_custom_shader_latest(self):
        while True:
            with self.lock:
                if self.closed or self.effect != "custom_shader":
                    self.custom_shader_render_pending = False
                    return
                revision = self.custom_shader_parameter_revision
            try:
                self._render()
            except Exception:
                with self.lock:
                    self.custom_shader_render_pending = False
                raise
            with self.lock:
                if (self.closed or self.effect != "custom_shader"
                        or revision == self.custom_shader_parameter_revision):
                    self.custom_shader_render_pending = False
                    return

    def set_custom_shader_amount(self, amount, update_status=True):
        amount = max(0.0, min(1.0, float(amount)))
        with self.lock:
            if self.closed:
                return
            self.custom_shader_amount = amount
            self.effect = "custom_shader"
            self._schedule_custom_shader_render_locked()
        if update_status:
            self.set_status("Custom GLSL · amount %.2f" % amount)

    def _draw_effect(self):
        renderer = Integer(self.renderer_id)
        if self.effect == "gaussian_blur":
            active_texture = self.blur_texture_id
        elif self.effect == "effects_chain":
            active_texture = self.effects_output_target_id
        elif self.effect == "color_adjust":
            active_texture = self.color_adjust_target_id
        elif self.effect == "custom_shader":
            active_texture = self.custom_shader_target_id
        elif self.effect == "pipeline_preview":
            active_texture = self.pipeline_output_target_id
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

    def _read_memory_snapshot(self):
        snapshot = {}
        errors = []
        try:
            Runtime = _J("java.lang.Runtime")
            runtime = Runtime.getRuntime()
            total = int(runtime.totalMemory())
            free = int(runtime.freeMemory())
            snapshot["java_heap_used_bytes"] = max(0, total - free)
            snapshot["java_heap_total_bytes"] = total
        except Exception as error:
            errors.append("java_heap=" + str(error))
        try:
            Debug = _J("android.os.Debug")
            snapshot["native_heap_allocated_bytes"] = int(Debug.getNativeHeapAllocatedSize())
            snapshot["native_heap_free_bytes"] = int(Debug.getNativeHeapFreeSize())
            snapshot["native_heap_size_bytes"] = int(Debug.getNativeHeapSize())
        except Exception as error:
            errors.append("native_heap=" + str(error))
        if errors:
            self.log("WARNING: memory snapshot partially unavailable: " + "; ".join(errors))
        if not snapshot:
            raise RuntimeError("Java/native heap snapshot unavailable: " + "; ".join(errors))
        return snapshot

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
        self.log("Render begin; effect=%s; texture_id=%d; size=%dx%d; pattern=calibration-8x8-v3" % (
            self.effect, self.texture_id, self.texture_size, self.texture_size))
        renderer = Integer(self.renderer_id)
        if self.effect == "gaussian_blur" and not self.blur_ready:
            self._prepare_blur_effect()
        if self.effect == "effects_chain":
            self._prepare_effects_chain()
        if self.effect == "color_adjust":
            self._prepare_color_adjust()
        if self.effect == "custom_shader":
            self._prepare_custom_shader()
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
        elif self.effect == "custom_shader":
            active_texture = self.custom_shader_target_id
        elif self.effect == "pipeline_preview":
            active_texture = self.pipeline_output_target_id
        else:
            active_texture = self.texture_id
        self.log("Frame presented; effect=%s; texture_id=%d" % (
            self.effect, active_texture))
        self.set_status("GLES · " + self.effect + " · frame presented")

    def _schedule_blur_render_locked(self):
        self.blur_revision += 1
        self.blur_ready = False
        if not self.blur_render_pending:
            self.blur_render_pending = True
            self.ops.put((self._render_blur_latest, ()))

    def _render_blur_latest(self):
        # Coalesce rapid radius changes so the render worker only processes the
        # latest requested radius rather than building a backlog of GPU passes.
        while True:
            with self.lock:
                if self.closed or self.effect != "gaussian_blur":
                    self.blur_render_pending = False
                    return
                revision = self.blur_revision
            try:
                self._render()
            except Exception:
                with self.lock:
                    self.blur_render_pending = False
                raise
            with self.lock:
                if self.closed or self.effect != "gaussian_blur" or revision == self.blur_revision:
                    self.blur_render_pending = False
                    return

    def set_gaussian_blur_radius(self, radius):
        radius = max(1, min(24, int(radius)))
        with self.lock:
            if self.closed:
                return
            self.blur_radius = radius
            self.effect = "gaussian_blur"
            self._schedule_blur_render_locked()
        self.set_status("Gaussian Blur · radius %d" % radius)

    def benchmark_texture_size(self, size):
        size = int(size)
        if size not in (256, 512, 1024, 2048):
            return
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
            self.effect = "gaussian_blur"
            self.blur_radius = 8
            self.blur_ready = False
            self.ops.put((self._run_texture_size_benchmark, (size,)))
        self.set_status("Texture benchmark · %d×%d · подготовка" % (size, size))

    def benchmark_upload_lifecycle(self, size):
        size = int(size)
        if size not in (256, 512, 1024, 2048):
            return
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
            self.ops.put((self._run_upload_lifecycle_benchmark, (size,)))
        self.set_status("Upload / RenderTarget benchmark · %d×%d" % (size, size))

    def _run_upload_lifecycle_benchmark(self, size):
        bitmap = None
        probe_texture_id = 0
        target_id = 0
        bitmap_create_ms = 0.0
        texture_create_ms = 0.0
        first_upload_ms = 0.0
        repeated_upload_samples = []
        target_create_samples = []
        target_delete_samples = []
        try:
            if self.session_id <= 0:
                raise RuntimeError("Upload lifecycle benchmark requires an attached Engine Surface")
            byte_count = int(size) * int(size) * 4
            self.log("Upload lifecycle benchmark begin: size=%dx%d rgba_bytes=%d repeated_uploads=3 render_target_cycles=3" %
                     (size, size, byte_count))

            started = time.perf_counter()
            bitmap = self._make_test_bitmap(size)
            bitmap_create_ms = (time.perf_counter() - started) * 1000.0
            self.log("Upload lifecycle bitmap created: size=%dx%d bytes=%d bitmap_create_ms=%.2f" %
                     (size, size, byte_count, bitmap_create_ms))

            started = time.perf_counter()
            probe_texture_id = int(self._future("create_texture", Integer(self.renderer_id)))
            texture_create_ms = (time.perf_counter() - started) * 1000.0
            if probe_texture_id <= 0:
                raise RuntimeError("Probe texture allocation failed")
            self.log("Upload lifecycle texture handle created: texture_id=%d create_ms=%.2f" %
                     (probe_texture_id, texture_create_ms))

            started = time.perf_counter()
            uploaded = bool(self._future("upload_bitmap", Integer(self.renderer_id),
                                         Long(probe_texture_id), bitmap))
            first_upload_ms = (time.perf_counter() - started) * 1000.0
            if not uploaded:
                raise RuntimeError("First Bitmap upload failed: " + self._read_last_error())
            self.log("Upload lifecycle first upload: texture_id=%d upload_ms=%.2f" %
                     (probe_texture_id, first_upload_ms))

            for sample in range(1, 4):
                started = time.perf_counter()
                uploaded = bool(self._future("upload_bitmap", Integer(self.renderer_id),
                                             Long(probe_texture_id), bitmap))
                elapsed = (time.perf_counter() - started) * 1000.0
                if not uploaded:
                    raise RuntimeError("Repeated Bitmap upload failed at sample %d: %s" %
                                       (sample, self._read_last_error()))
                repeated_upload_samples.append(elapsed)
                self.log("Upload lifecycle repeated upload %d/3: same_texture_id=%d upload_ms=%.2f" %
                         (sample, probe_texture_id, elapsed))

            for sample in range(1, 4):
                started = time.perf_counter()
                target_id = int(self._future("create_render_target", Integer(self.renderer_id),
                                             Integer(size), Integer(size)))
                created = (time.perf_counter() - started) * 1000.0
                if target_id <= 0:
                    raise RuntimeError("Render Target creation failed at sample %d: %s" %
                                       (sample, self._read_last_error()))
                target_create_samples.append(created)

                started = time.perf_counter()
                deleted = bool(self._future("delete_texture", Integer(self.renderer_id),
                                            Long(target_id)))
                deleted_ms = (time.perf_counter() - started) * 1000.0
                if not deleted:
                    raise RuntimeError("Render Target deletion failed at sample %d: %s" %
                                       (sample, self._read_last_error()))
                target_delete_samples.append(deleted_ms)
                self.log("Upload lifecycle RenderTarget %d/3: size=%dx%d create_ms=%.2f delete_ms=%.2f" %
                         (sample, size, size, created, deleted_ms))
                target_id = 0

            average = lambda values: sum(values) / float(len(values))
            self.log("Upload lifecycle summary: size=%dx%d bitmap_create_ms=%.2f texture_handle_create_ms=%.2f first_upload_ms=%.2f repeated_upload_avg_ms=%.2f repeated_upload_min_ms=%.2f repeated_upload_max_ms=%.2f render_target_create_avg_ms=%.2f render_target_create_min_ms=%.2f render_target_create_max_ms=%.2f render_target_delete_avg_ms=%.2f render_target_delete_min_ms=%.2f render_target_delete_max_ms=%.2f" %
                     (size, size, bitmap_create_ms, texture_create_ms, first_upload_ms,
                      average(repeated_upload_samples), min(repeated_upload_samples),
                      max(repeated_upload_samples), average(target_create_samples),
                      min(target_create_samples), max(target_create_samples),
                      average(target_delete_samples), min(target_delete_samples),
                      max(target_delete_samples)))
            self.set_status("Upload lifecycle %d×%d · готово" % (size, size))
        except Exception as error:
            self.log("ERROR: upload lifecycle benchmark failed for %dx%d: %s" %
                     (size, size, error))
            self.set_status("Upload lifecycle error · %d×%d" % (size, size))
            raise
        finally:
            if target_id > 0:
                try:
                    self._future("delete_texture", Integer(self.renderer_id), Long(target_id))
                except Exception as cleanup_error:
                    self.log("WARNING: RenderTarget cleanup failed: " + str(cleanup_error))
            if probe_texture_id > 0:
                try:
                    self._future("delete_texture", Integer(self.renderer_id), Long(probe_texture_id))
                except Exception as cleanup_error:
                    self.log("WARNING: probe texture cleanup failed: " + str(cleanup_error))
            if bitmap is not None:
                try:
                    bitmap.recycle()
                except Exception:
                    pass
            with self.lock:
                self.texture_benchmark_running = False

    def benchmark_gpu_resource_reuse(self):
        with self.lock:
            if self.closed or self.texture_benchmark_running:
                return
            self.texture_benchmark_running = True
            self.ops.put((self._run_gpu_resource_reuse_benchmark, ()))
        self.set_status("GPU resource reuse benchmark · запуск")

    def _run_gpu_resource_reuse_benchmark(self):
        try:
            if self.session_id <= 0 or self.texture_id <= 0:
                raise RuntimeError("GPU resource reuse benchmark requires an attached Engine Surface")
            size = int(self.texture_size)
            self.log("GPU resource reuse benchmark begin: size=%dx%d source_texture_id=%d cycles=3 effects=2 bitmap_uploads=0" %
                     (size, size, self.texture_id))

            if self.effects_output_target_id <= 0:
                self.effects_output_target_id = int(self._future(
                    "create_render_target", Integer(self.renderer_id), Integer(size), Integer(size)))
                if self.effects_output_target_id <= 0:
                    raise RuntimeError("Reuse benchmark effects target allocation failed: " + self._read_last_error())
                self.log("GPU reuse target allocated: role=effects id=%d size=%dx%d" %
                         (self.effects_output_target_id, size, size))
            if self.color_adjust_target_id <= 0:
                self.color_adjust_target_id = int(self._future(
                    "create_render_target", Integer(self.renderer_id), Integer(size), Integer(size)))
                if self.color_adjust_target_id <= 0:
                    raise RuntimeError("Reuse benchmark color target allocation failed: " + self._read_last_error())
                self.log("GPU reuse target allocated: role=color_adjust id=%d size=%dx%d" %
                         (self.color_adjust_target_id, size, size))

            effects_id = int(self.effects_output_target_id)
            color_id = int(self.color_adjust_target_id)
            effects_samples = []
            color_samples = []
            for cycle in range(1, 4):
                started = time.perf_counter()
                self._prepare_effects_chain()
                elapsed = (time.perf_counter() - started) * 1000.0
                effects_samples.append(elapsed)
                self.log("GPU reuse cycle %d/3: effect=effects_chain target_id=%d elapsed_ms=%.2f" %
                         (cycle, self.effects_output_target_id, elapsed))

                started = time.perf_counter()
                self._prepare_color_adjust()
                elapsed = (time.perf_counter() - started) * 1000.0
                color_samples.append(elapsed)
                self.log("GPU reuse cycle %d/3: effect=color_adjust target_id=%d elapsed_ms=%.2f" %
                         (cycle, self.color_adjust_target_id, elapsed))

                if self.effects_output_target_id != effects_id or self.color_adjust_target_id != color_id:
                    raise RuntimeError("GPU Render Target identity changed during reuse benchmark")

            average = lambda values: sum(values) / float(len(values))
            self.log("GPU resource reuse summary: size=%dx%d source_texture_id=%d effects_target_id=%d color_target_id=%d effects_avg_ms=%.2f effects_min_ms=%.2f effects_max_ms=%.2f color_adjust_avg_ms=%.2f color_adjust_min_ms=%.2f color_adjust_max_ms=%.2f target_reallocations=0 bitmap_uploads=0 cycles=3" %
                     (size, size, self.texture_id, effects_id, color_id,
                      average(effects_samples), min(effects_samples), max(effects_samples),
                      average(color_samples), min(color_samples), max(color_samples)))
            with self.lock:
                self.effect = "effects_chain"
            self._render()
            self.set_status("GPU resource reuse · готово · targets reused")
        except Exception as error:
            self.log("ERROR: GPU resource reuse benchmark failed: " + str(error))
            self.set_status("GPU resource reuse · ошибка")
            raise
        finally:
            with self.lock:
                self.texture_benchmark_running = False

    def _run_texture_size_benchmark(self, size):
        old_bitmap = self.bitmap
        new_bitmap = None
        try:
            if self.session_id <= 0 or self.texture_id <= 0:
                raise RuntimeError("Texture benchmark requires an attached Engine Surface")
            self.log("Texture benchmark begin: size=%dx%d radius=8 samples=3" % (size, size))
            new_bitmap = self._make_test_bitmap(size)

            # Existing size-dependent Render Targets must not be reused after
            # changing source dimensions. They are lazily recreated at the new size.
            for label, attr in (("effects_output", "effects_output_target_id"),
                                ("color_adjust_output", "color_adjust_target_id"),
                                ("custom_shader_output", "custom_shader_target_id"),
                                ("pipeline_output", "pipeline_output_target_id")):
                target_id = int(getattr(self, attr))
                if target_id > 0:
                    self._future("delete_texture", Integer(self.renderer_id), Long(target_id))
                    setattr(self, attr, 0)
                    self.log("Texture benchmark released old target: %s id=%d" % (label, target_id))

            uploaded = bool(self._future("upload_bitmap", Integer(self.renderer_id),
                                         Long(self.texture_id), new_bitmap))
            if not uploaded:
                raise RuntimeError("Benchmark source texture upload failed: " + self._read_last_error())
            self.bitmap = new_bitmap
            self.texture_size = size
            new_bitmap = None
            self.blur_ready = False
            if old_bitmap is not None:
                try:
                    old_bitmap.recycle()
                except Exception:
                    pass

            if self.blur_texture_id <= 0:
                self.blur_texture_id = int(self._future(
                    "create_texture", Integer(self.renderer_id)))
                if self.blur_texture_id <= 0:
                    raise RuntimeError("Benchmark blur texture allocation failed")
                self.log("Gaussian blur texture allocated: texture_id=" + str(self.blur_texture_id))

            upload_samples = []
            blur_samples = []
            total_samples = []
            for sample in range(1, 4):
                started = time.perf_counter()
                source_uploaded = bool(self._future(
                    "upload_bitmap", Integer(self.renderer_id),
                    Long(self.blur_texture_id), self.bitmap))
                upload_finished = time.perf_counter()
                if not source_uploaded:
                    raise RuntimeError("Benchmark upload failed at sample %d: %s" %
                                       (sample, self._read_last_error()))
                blurred = bool(self._future(
                    "blur_texture", Integer(self.renderer_id),
                    Long(self.blur_texture_id), Integer(8)))
                blur_finished = time.perf_counter()
                if not blurred:
                    raise RuntimeError("Benchmark blur failed at sample %d: %s" %
                                       (sample, self._read_last_error()))
                upload_ms = (upload_finished - started) * 1000.0
                blur_ms = (blur_finished - upload_finished) * 1000.0
                total_ms = (blur_finished - started) * 1000.0
                upload_samples.append(upload_ms)
                blur_samples.append(blur_ms)
                total_samples.append(total_ms)
                self.log("Texture benchmark sample %d/3: size=%dx%d radius=8 upload_ms=%.2f blur_ms=%.2f total_ms=%.2f" %
                         (sample, size, size, upload_ms, blur_ms, total_ms))

            self.blur_ready = True
            self._render()
            average = lambda values: sum(values) / float(len(values))
            self.log("Texture benchmark summary: size=%dx%d radius=8 samples=3 upload_avg_ms=%.2f upload_min_ms=%.2f upload_max_ms=%.2f blur_avg_ms=%.2f blur_min_ms=%.2f blur_max_ms=%.2f total_avg_ms=%.2f" %
                     (size, size, average(upload_samples), min(upload_samples), max(upload_samples),
                      average(blur_samples), min(blur_samples), max(blur_samples), average(total_samples)))
            self.set_status("Benchmark %d×%d · blur avg %.1f ms" %
                            (size, size, average(blur_samples)))
        except Exception as error:
            self.blur_ready = False
            self.log("ERROR: texture benchmark failed for %dx%d: %s" % (size, size, error))
            self.set_status("Texture benchmark error · %d×%d" % (size, size))
            raise
        finally:
            if new_bitmap is not None:
                try:
                    new_bitmap.recycle()
                except Exception:
                    pass
            with self.lock:
                self.texture_benchmark_running = False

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
        if self.custom_shader_id > 0 and self.session_id > 0:
            try:
                self._unregister_custom_shader_worker()
            except Exception as error:
                self.log("custom shader release warning: " + str(error))
        for label, texture_id in (("source", self.texture_id),
                                  ("blur", self.blur_texture_id),
                                  ("effects_output", self.effects_output_target_id),
                                  ("color_adjust_output", self.color_adjust_target_id),
                                  ("custom_shader_output", self.custom_shader_target_id),
                                  ("pipeline_output", self.pipeline_output_target_id)):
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
        self.custom_shader_target_id = 0
        self.pipeline_output_target_id = 0
        self.custom_shader_id = 0
        self.custom_shader_registered_sources = None

    def _detach_surface_worker(self, completed=None):
        try:
            self._delete_texture_worker()
            if self.session_id > 0:
                try:
                    detached = bool(self._future("detach_surface", Integer(self.renderer_id)))
                    if not detached:
                        raise RuntimeError("Engine rejected EGL Surface detach")
                    self.surface_detached = True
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
        try:
            try:
                self._detach_surface_worker()
            except Exception as error:
                self.log("surface detach warning during shutdown: " + str(error))
            # Renderer destruction is the final ownership barrier. The
            # TextureView callback returns False, so release its SurfaceTexture
            # explicitly only after Engine detach/destruction has completed.
            surface_texture = self.surface_texture
            self.surface_texture = None
            self.surface_width = 0
            self.surface_height = 0
            if self.renderer_id > 0:
                renderer_id = self.renderer_id
                try:
                    self._invoke("destroy_renderer", Integer(renderer_id))
                    self.renderer_destroyed = True
                    self.log("Renderer destroyed: renderer_id=" + str(renderer_id))
                except Exception as error:
                    self.log("renderer destroy warning: " + str(error))
                finally:
                    self.renderer_id = 0
            if surface_texture is not None:
                if self.renderer_destroyed or self.surface_detached:
                    try:
                        surface_texture.release()
                        self.log("SurfaceTexture shutdown release PASS: renderer teardown completed")
                    except Exception as error:
                        self.log("SurfaceTexture shutdown release warning: " + str(error))
                else:
                    self.log("SurfaceTexture shutdown release DEFERRED: Engine teardown was not confirmed")
            if self.bitmap is not None:
                try:
                    self.bitmap.recycle()
                except Exception:
                    pass
                self.bitmap = None
        finally:
            self.shutdown_complete.set()

    def close(self):
        editor = self.custom_editor_dialog
        self.custom_editor_dialog = None
        if editor is not None:
            try:
                run_on_ui_thread(editor.dismiss)
            except Exception:
                pass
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
        self._logging_enabled = False
        self._log_lines = []
        self._log_view = None
        self._test_dialog = None
        self._test_dialog_callbacks = []
        self._log_scroll = None
        self._logs_dialog = None
        self._logs_close_listener = None
        self._session_stress_running = False
        self._session_stress_lock = threading.RLock()
        self._session_stress_cancel = threading.Event()

    def log(self, message):
        with self._log_lock:
            if not self._logging_enabled:
                return
            line = datetime.datetime.now().strftime("%H:%M:%S") + " " + str(message)
            self._log_lines.append(line)
            if len(self._log_lines) > 500:
                self._log_lines = self._log_lines[-500:]
        try:
            super().log(line)
        except Exception:
            pass
        self._refresh_log_view()

    def _set_logging_enabled(self, enabled):
        with self._log_lock:
            self._logging_enabled = bool(enabled)
        if enabled:
            self.log("Diagnostic recording enabled by user")
        self._refresh_log_view()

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
        heading.setText(String("Запись диагностических логов"))
        heading.setTextSize(18)
        heading.setPadding(24, 20, 16, 8)
        root.addView(heading, LayoutParams(-1, -2))
        logging_status = TextView(context)
        logging_status.setTextSize(13)
        logging_status.setPadding(24, 0, 24, 12)
        root.addView(logging_status, LayoutParams(-1, -2))
        scroll = ScrollView(context)
        text_view = TextView(context)
        text_view.setTextSize(12)
        text_view.setTextIsSelectable(True)
        text_view.setPadding(24, 12, 24, 12)
        scroll.addView(text_view)
        root.addView(scroll, LayoutParams(-1, 0, 1.0))
        buttons = LinearLayout(context)
        buttons.setOrientation(LinearLayout.HORIZONTAL)
        toggle_button = Button(context)
        toggle_button.setAllCaps(False)
        copy_button = Button(context)
        copy_button.setText(String("Копировать"))
        copy_button.setAllCaps(False)
        close_button = Button(context)
        close_button.setText(String("Закрыть"))
        close_button.setAllCaps(False)
        buttons.addView(toggle_button, LayoutParams(0, -2, 1.0))
        buttons.addView(copy_button, LayoutParams(0, -2, 1.0))
        buttons.addView(close_button, LayoutParams(0, -2, 1.0))
        root.addView(buttons, LayoutParams(-1, -2))

        plugin = self
        def update_logging_controls():
            enabled = bool(plugin._logging_enabled)
            logging_status.setText(String(
                "Запись включена. Логи собираются только после явного включения."
                if enabled else
                "Запись выключена. Никакие диагностические логи не сохраняются."
            ))
            toggle_button.setText(String("Остановить запись" if enabled else "Включить запись"))

        class ToggleLogsClickListener(dynamic_proxy(_ClickListener)):
            def onClick(self, clicked_view):
                plugin._set_logging_enabled(not plugin._logging_enabled)
                update_logging_controls()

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

        toggle_listener = ToggleLogsClickListener()
        copy_listener = CopyLogsClickListener()
        close_listener = CloseLogsClickListener()
        toggle_button.setOnClickListener(toggle_listener)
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
        self._logs_toggle_listener = toggle_listener
        self._log_view = text_view
        update_logging_controls()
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

    def _show_tests_dialog(self, context):
        try:
            if self._test_dialog is not None and self._test_dialog.isShowing():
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
        dialog.setTitle(String("Shader Lab — тесты и диагностика"))
        root = LinearLayout(context)
        root.setOrientation(LinearLayout.VERTICAL)
        root.setPadding(24, 16, 24, 16)
        intro = TextView(context)
        intro.setText(String("Все независимые стресс-тесты Shader Lab собраны здесь. Сценарии остаются отдельными."))
        intro.setTextSize(13)
        intro.setPadding(0, 0, 0, 12)
        root.addView(intro, LayoutParams(-1, -2))
        scroll = ScrollView(context)
        items = LinearLayout(context)
        items.setOrientation(LinearLayout.VERTICAL)
        tests = (
            ("Shader Session Stress · 5 полных циклов открытия/закрытия окна", self.run_shader_session_stress_test),
            ("Dialog + TextureView Lifecycle Stress · 3 × 3", self.run_dialog_textureview_lifecycle_stress_test),
            ("Long Lifecycle Soak · 10 окон × 3 Surface recovery", self.run_long_lifecycle_soak_test),
            ("Lifecycle Race Stress · Surface close/reopen + Activity pause/resume", self.run_lifecycle_race_stress_test),
        )
        plugin = self
        callbacks = []
        for label, action in tests:
            button = Button(context)
            button.setText(String(label))
            button.setAllCaps(False)
            class TestClick(dynamic_proxy(_ClickListener)):
                def __init__(self, callback):
                    super().__init__()
                    self.callback = callback
                def onClick(self, clicked_view):
                    try:
                        dialog.dismiss()
                    except Exception:
                        pass
                    if plugin._test_dialog is dialog:
                        plugin._test_dialog = None
                    self.callback()
            callback = TestClick(action)
            callbacks.append(callback)
            button.setOnClickListener(callback)
            items.addView(button, LayoutParams(-1, -2))
        scroll.addView(items)
        root.addView(scroll, LayoutParams(-1, 0, 1.0))
        close = Button(context)
        close.setText(String("Закрыть"))
        close.setAllCaps(False)
        class CloseTestsClick(dynamic_proxy(_ClickListener)):
            def onClick(self, clicked_view):
                dialog.dismiss()
                if plugin._test_dialog is dialog:
                    plugin._test_dialog = None
        close_callback = CloseTestsClick()
        callbacks.append(close_callback)
        close.setOnClickListener(close_callback)
        root.addView(close, LayoutParams(-1, -2))
        dialog.setContentView(root)
        dialog.show()
        window = dialog.getWindow()
        if window is not None:
            window.setLayout(-1, -1)
        self._test_dialog = dialog
        self._test_dialog_callbacks = callbacks

    def _open_tests_from_settings(self):
        try:
            self._show_tests_dialog(self._activity())
        except Exception as error:
            self.log_exception("Не удалось открыть панель тестов", error)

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
        self._session_stress_cancel.set()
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

    def _session_stress_ui_call(self, callback, timeout=12.0):
        completed = threading.Event()
        errors = []
        def run():
            try:
                callback()
            except Exception as error:
                errors.append(error)
            finally:
                completed.set()
        run_on_ui_thread(run)
        if not completed.wait(float(timeout)):
            raise RuntimeError("UI thread did not complete Shader Lab session stress action")
        if errors:
            raise errors[0]

    def run_shader_session_stress_test(self):
        with self._session_stress_lock:
            if self._session_stress_running:
                self.log("Shader Session Stress already running")
                return
            self._session_stress_running = True
            self._session_stress_cancel.clear()
        self.log("Shader Session Stress started: full_dialog_cycles=5 active_shader_close=true")
        threading.Thread(target=self._run_shader_session_stress_worker,
                         name="ShaderLabSessionStress", daemon=True).start()

    def _run_shader_session_stress_worker(self):
        passed = 0
        try:
            active = self.session
            if active is not None:
                self._session_stress_ui_call(lambda: active.dialog.dismiss())
                if not active.shutdown_complete.wait(20.0):
                    raise RuntimeError("Existing Shader Lab session did not shut down")
                active.worker.join(10.0)
                if active.worker.is_alive() or active.renderer_id != 0:
                    raise RuntimeError("Existing Shader Lab renderer did not stop cleanly")

            for cycle in range(1, 6):
                if self._session_stress_cancel.is_set():
                    raise RuntimeError("Shader Session Stress cancelled")
                self._session_stress_ui_call(self.open_lab)
                deadline = time.time() + 15.0
                session = None
                while time.time() < deadline:
                    session = self.session
                    if session is not None:
                        break
                    time.sleep(0.05)
                if session is None:
                    raise RuntimeError("Shader Lab dialog did not create a session")
                if not session.surface_ready.wait(20.0):
                    raise RuntimeError("Shader Lab Surface did not attach and present its initial frame")
                if session.renderer_id <= 0 or session.session_id <= 0 or session.texture_id <= 0:
                    raise RuntimeError("Shader Lab session opened without live renderer/Surface/texture")
                self.log("Shader Session open cycle %d/5 PASS: renderer_id=%d session_id=%d texture_id=%d" % (
                    cycle, session.renderer_id, session.session_id, session.texture_id))

                shader_ready = threading.Event()
                shader_errors = []
                def activate_shader():
                    try:
                        if not session._register_custom_shader_worker():
                            raise RuntimeError("Custom GLSL registration failed during session stress")
                        session.effect = "custom_shader"
                        session.custom_shader_amount = 0.65
                        session._render()
                        if session.custom_shader_id <= 0:
                            raise RuntimeError("Active custom shader id is missing")
                    except Exception as error:
                        shader_errors.append(error)
                    finally:
                        shader_ready.set()
                session.enqueue(activate_shader)
                if not shader_ready.wait(12.0):
                    raise RuntimeError("Active shader setup timed out")
                if shader_errors:
                    raise shader_errors[0]
                self.log("Shader Session active-shader check %d/5 PASS: shader_id=%d revision=%d" % (
                    cycle, session.custom_shader_id, session.custom_shader_revision))

                self._session_stress_ui_call(lambda: session.dialog.dismiss())
                if not session.shutdown_complete.wait(20.0):
                    raise RuntimeError("Shader Lab renderer shutdown timed out")
                session.worker.join(10.0)
                if session.worker.is_alive():
                    raise RuntimeError("Shader Lab render worker remained alive after dialog close")
                if session.renderer_id != 0 or session.session_id != 0:
                    raise RuntimeError("Renderer or EGL Surface remained active after dialog close")
                if not session.renderer_destroyed or not session.surface_detached:
                    raise RuntimeError("Engine did not confirm renderer destruction and EGL detach")
                if session.texture_id != 0 or session.custom_shader_id != 0:
                    raise RuntimeError("Shader or texture handles remained in the closed session")
                if not session.worker_stopped.is_set():
                    raise RuntimeError("Shader Lab render worker did not consume its shutdown sentinel")
                self.log("Shader Session close cycle %d/5 PASS: renderer_destroyed=true egl_detached=true worker_stopped=true handles_cleared=true" % cycle)
                passed += 1
                def clear_closed_session():
                    if self.session is session:
                        self.session = None
                self._session_stress_ui_call(clear_closed_session)

            self.log("SHADER SESSION STRESS PASS: cycles=%d renderer_creations=%d renderer_destroys=%d active_shader_close=true worker_threads_stopped=true" % (
                passed, passed, passed))
        except Exception as error:
            self.log_exception("Shader Session Stress FAILED after %d/5 cycles" % passed, error)
            self.log("SHADER SESSION STRESS FAIL: completed_cycles=%d" % passed)
            active = self.session
            if active is not None and not active.closed:
                try:
                    self._session_stress_ui_call(lambda: active.dialog.dismiss())
                    active.shutdown_complete.wait(20.0)
                    active.worker.join(10.0)
                except Exception as cleanup_error:
                    self.log("Stress cleanup warning: " + str(cleanup_error))
        finally:
            with self._session_stress_lock:
                self._session_stress_running = False

    def run_dialog_textureview_lifecycle_stress_test(self):
        with self._session_stress_lock:
            if self._session_stress_running:
                self.log("Dialog + TextureView Lifecycle Stress already running")
                return
            self._session_stress_running = True
            self._session_stress_cancel.clear()
        self.log("Dialog + TextureView Lifecycle Stress started: dialogs=3 textureview_cycles_per_dialog=3")
        threading.Thread(target=self._run_dialog_textureview_lifecycle_stress_worker,
                         name="ShaderLabDialogTextureViewStress", daemon=True).start()

    def _run_dialog_textureview_lifecycle_stress_worker(
            self, dialog_cycles=3, textureview_cycles_per_dialog=3, long_soak=False):
        completed_dialogs = 0
        completed_textureview_cycles = 0
        completed = False
        cleanup_ok = True
        renderer_ids = set()
        render_frames = 0
        soak_started = time.time()
        try:
            active = self.session
            if active is not None:
                self._session_stress_ui_call(lambda: active.dialog.dismiss())
                if not active.shutdown_complete.wait(20.0):
                    raise RuntimeError("Existing Shader Lab session did not shut down before combined stress")
                active.worker.join(10.0)
                if active.worker.is_alive() or active.renderer_id != 0:
                    raise RuntimeError("Existing Shader Lab renderer did not stop before combined stress")
                self._session_stress_ui_call(
                    lambda: setattr(self, "session", None) if self.session is active else None)

            for dialog_cycle in range(1, dialog_cycles + 1):
                if self._session_stress_cancel.is_set():
                    raise RuntimeError("Dialog + TextureView Lifecycle Stress cancelled")
                self._session_stress_ui_call(self.open_lab)
                deadline = time.time() + 15.0
                session = None
                while time.time() < deadline:
                    session = self.session
                    if session is not None:
                        break
                    if self._session_stress_cancel.is_set():
                        raise RuntimeError("Dialog + TextureView Lifecycle Stress cancelled while opening dialog")
                    time.sleep(0.05)
                if session is None:
                    raise RuntimeError("Shader Lab dialog did not create a session")
                if not session.surface_ready.wait(20.0):
                    raise RuntimeError("Shader Lab Surface did not present its initial frame")
                if session.renderer_id <= 0 or session.session_id <= 0 or session.texture_id <= 0:
                    raise RuntimeError("Dialog cycle opened without live renderer/Surface/texture")

                initial_renderer_id = int(session.renderer_id)
                if initial_renderer_id in renderer_ids:
                    raise RuntimeError("Long lifecycle soak reused a previous Renderer identity")
                renderer_ids.add(initial_renderer_id)
                destroy_before = int(session.surface_destroy_callback_count)
                available_before = int(session.surface_available_callback_count)
                executions_before = int(session.custom_shader_execution_count)
                shader_ready = threading.Event()
                shader_errors = []

                def activate_shader():
                    try:
                        session.custom_shader_amount = 0.65
                        session.effect = "custom_shader"
                        if not session._register_custom_shader_worker():
                            raise RuntimeError("Custom GLSL registration failed before TextureView recovery")
                        session._render()
                        if session.custom_shader_id <= 0 or session.custom_shader_target_id <= 0:
                            raise RuntimeError("Active custom shader resources were not created")
                    except Exception as error:
                        shader_errors.append(error)
                    finally:
                        shader_ready.set()

                session.enqueue(activate_shader)
                if not shader_ready.wait(12.0):
                    raise RuntimeError("Active custom shader setup timed out")
                if shader_errors:
                    raise shader_errors[0]
                self.log("COMBINED LIFECYCLE SHADER BASELINE PASS: dialog=%d/%d renderer_id=%d shader_id=%d revision=%d amount=0.65" %
                         (dialog_cycle, dialog_cycles, initial_renderer_id,
                          session.custom_shader_id, session.custom_shader_revision))

                session.run_texture_view_destroy_recreate_test()
                deadline = time.time() + 180.0
                while session.texture_benchmark_running and time.time() < deadline:
                    if self._session_stress_cancel.is_set():
                        raise RuntimeError("Dialog + TextureView Lifecycle Stress cancelled during TextureView cycles")
                    time.sleep(0.05)
                if session.texture_benchmark_running:
                    raise RuntimeError("TextureView destroy/recreate subtest timed out")

                destroyed = int(session.surface_destroy_callback_count) - destroy_before
                available = int(session.surface_available_callback_count) - available_before
                if destroyed != textureview_cycles_per_dialog:
                    raise RuntimeError("Dialog %d completed %d/%d TextureView destroy callbacks" %
                                       (dialog_cycle, destroyed, textureview_cycles_per_dialog))
                if available < textureview_cycles_per_dialog:
                    raise RuntimeError("Dialog %d did not recreate all TextureViews: available_callbacks=%d" %
                                       (dialog_cycle, available))
                if (session.renderer_id != initial_renderer_id or session.session_id <= 0
                        or session.texture_id <= 0 or not session.surface_ready.is_set()):
                    raise RuntimeError("Dialog %d did not finish with a live restored Engine Surface" % dialog_cycle)
                if (session.custom_shader_id <= 0 or session.custom_shader_target_id <= 0
                        or session.custom_shader_execution_count <= executions_before
                        or abs(float(session.custom_shader_last_executed_amount) - 0.65) > 0.0001):
                    raise RuntimeError("Dialog %d did not restore and execute the active custom shader" % dialog_cycle)

                completed_textureview_cycles += destroyed
                self.log("COMBINED TEXTUREVIEW RECOVERY PASS: dialog=%d/%d destroy_recreate_cycles=%d available_callbacks=%d renderer_stable=true active_shader_restored=true amount=0.65" %
                         (dialog_cycle, dialog_cycles, destroyed, available))

                if long_soak:
                    for frame_index in range(1, 13):
                        if self._session_stress_cancel.is_set():
                            raise RuntimeError("Long Lifecycle Soak cancelled during steady rendering")
                        frame_done = threading.Event()
                        frame_errors = []
                        def render_soak_frame():
                            try:
                                session._render()
                            except Exception as render_error:
                                frame_errors.append(render_error)
                            finally:
                                frame_done.set()
                        session.enqueue(render_soak_frame)
                        if not frame_done.wait(5.0):
                            raise RuntimeError("Long Lifecycle Soak steady render frame timed out")
                        if frame_errors:
                            raise frame_errors[0]
                        render_frames += 1
                        if frame_index < 12:
                            time.sleep(0.10)
                    if (session.custom_shader_id <= 0 or session.custom_shader_target_id <= 0
                            or abs(float(session.custom_shader_last_executed_amount) - 0.65) > 0.0001):
                        raise RuntimeError("Long Lifecycle Soak lost the active shader during steady rendering")
                    self.log("LONG LIFECYCLE STEADY RENDER PASS: dialog=%d/%d frames=12 shader_active=true amount=0.65" %
                             (dialog_cycle, dialog_cycles))

                self._session_stress_ui_call(lambda: session.dialog.dismiss())
                if not session.shutdown_complete.wait(20.0):
                    raise RuntimeError("Dialog %d renderer shutdown timed out" % dialog_cycle)
                session.worker.join(10.0)
                if session.worker.is_alive():
                    raise RuntimeError("Dialog %d render worker remained alive after close" % dialog_cycle)
                if (session.renderer_id != 0 or session.session_id != 0
                        or session.texture_id != 0 or session.custom_shader_id != 0):
                    raise RuntimeError("Dialog %d retained renderer/Surface/shader handles after close" % dialog_cycle)
                if not session.renderer_destroyed or not session.surface_detached:
                    raise RuntimeError("Dialog %d Engine destruction/detach was not confirmed" % dialog_cycle)
                if not session.worker_stopped.is_set():
                    raise RuntimeError("Dialog %d render worker did not stop" % dialog_cycle)
                self.log("COMBINED DIALOG SHUTDOWN PASS: dialog=%d/%d renderer_destroyed=true egl_detached=true worker_stopped=true handles_cleared=true" %
                         (dialog_cycle, dialog_cycles))
                completed_dialogs += 1
                self._session_stress_ui_call(
                    lambda: setattr(self, "session", None) if self.session is session else None)

            completed = True
        except Exception as error:
            self.log_exception("Dialog + TextureView Lifecycle Stress FAILED after dialogs=%d textureview_cycles=%d" %
                               (completed_dialogs, completed_textureview_cycles), error)
        finally:
            active = self.session
            if active is not None and not active.closed:
                try:
                    self._session_stress_ui_call(lambda: active.dialog.dismiss())
                    if not active.shutdown_complete.wait(20.0):
                        cleanup_ok = False
                        self.log("WARNING: combined lifecycle stress cleanup timed out waiting for dialog shutdown")
                    active.worker.join(10.0)
                    if active.worker.is_alive():
                        cleanup_ok = False
                        self.log("WARNING: combined lifecycle stress render worker remained alive")
                except Exception as cleanup_error:
                    cleanup_ok = False
                    self.log("WARNING: combined lifecycle stress cleanup failed: " + str(cleanup_error))
            if active is not None and self.session is active and active.closed:
                self._session_stress_ui_call(lambda: setattr(self, "session", None))
            with self._session_stress_lock:
                self._session_stress_running = False

        if completed and cleanup_ok and completed_dialogs == dialog_cycles and completed_textureview_cycles == dialog_cycles * textureview_cycles_per_dialog:
            if long_soak:
                self.log("LONG LIFECYCLE SOAK PASS: dialogs=%d renderer_creations=%d renderer_destroys=%d textureview_destroy_recreate_cycles=%d steady_render_frames=%d unique_renderer_ids=%d elapsed_seconds=%.2f all_handles_cleared=true workers_stopped=true" %
                         (completed_dialogs, completed_dialogs, completed_dialogs,
                          completed_textureview_cycles, render_frames, len(renderer_ids),
                          time.time() - soak_started))
            else:
                self.log("DIALOG + TEXTUREVIEW LIFECYCLE STRESS PASS: dialogs=%d renderer_creations=%d renderer_destroys=%d textureview_destroy_recreate_cycles=%d active_shader_restored=true all_handles_cleared=true workers_stopped=true" %
                         (completed_dialogs, completed_dialogs, completed_dialogs, completed_textureview_cycles))
        else:
            if long_soak:
                self.log("LONG LIFECYCLE SOAK INCOMPLETE: dialogs=%d/%d textureview_cycles=%d/%d steady_render_frames=%d/%d cleanup_ok=%s" %
                         (completed_dialogs, dialog_cycles, completed_textureview_cycles,
                          dialog_cycles * textureview_cycles_per_dialog, render_frames,
                          dialog_cycles * 12, str(cleanup_ok)))
            else:
                self.log("DIALOG + TEXTUREVIEW LIFECYCLE STRESS INCOMPLETE: dialogs=%d/%d textureview_cycles=%d/%d cleanup_ok=%s" %
                         (completed_dialogs, dialog_cycles, completed_textureview_cycles,
                          dialog_cycles * textureview_cycles_per_dialog, str(cleanup_ok)))

    def run_long_lifecycle_soak_test(self):
        with self._session_stress_lock:
            if self._session_stress_running:
                self.log("Long Lifecycle Soak already running")
                return
            self._session_stress_running = True
            self._session_stress_cancel.clear()
        dialog_cycles = 10
        textureview_cycles_per_dialog = 3
        self.log("LONG LIFECYCLE SOAK started: dialogs=%d textureview_cycles_per_dialog=%d steady_render_frames_per_dialog=12" %
                 (dialog_cycles, textureview_cycles_per_dialog))
        threading.Thread(target=self._run_dialog_textureview_lifecycle_stress_worker,
                         args=(dialog_cycles, textureview_cycles_per_dialog, True),
                         name="ShaderLabLongLifecycleSoak", daemon=True).start()

    def run_lifecycle_race_stress_test(self):
        with self._session_stress_lock:
            if self._session_stress_running:
                self.log("Lifecycle Race Stress already running")
                return
            self._session_stress_running = True
            self._session_stress_cancel.clear()
        self.log("Lifecycle Race Stress started: restore_close_races=2 immediate_reopens=2 activity_pause_resume=1")
        threading.Thread(target=self._run_lifecycle_race_stress_worker,
                         name="ShaderLabLifecycleRaceStress", daemon=True).start()

    def _run_lifecycle_race_stress_worker(self):
        race_cycles = 2
        close_race_passes = 0
        reopen_passes = 0
        pause_resume_passed = False
        cleanup_ok = True
        lifecycle_callback = None
        application = None
        paused_event = threading.Event()
        resumed_event = threading.Event()
        render_pump_stop = threading.Event()
        render_pump = None
        active = None
        try:
            active = self.session
            if active is not None:
                self._session_stress_ui_call(lambda: active.dialog.dismiss())
                if not active.shutdown_complete.wait(20.0):
                    raise RuntimeError("Existing Shader Lab session did not shut down before Lifecycle Race Stress")
                active.worker.join(10.0)
                if active.worker.is_alive() or active.renderer_id != 0:
                    raise RuntimeError("Existing Shader Lab renderer did not stop before Lifecycle Race Stress")
                self._session_stress_ui_call(
                    lambda: setattr(self, "session", None) if self.session is active else None)

            for cycle in range(1, race_cycles + 1):
                if self._session_stress_cancel.is_set():
                    raise RuntimeError("Lifecycle Race Stress cancelled")
                self._session_stress_ui_call(self.open_lab)
                deadline = time.time() + 15.0
                session = None
                while time.time() < deadline:
                    session = self.session
                    if session is not None:
                        break
                    time.sleep(0.05)
                if session is None or not session.surface_ready.wait(20.0):
                    raise RuntimeError("Lifecycle Race dialog did not establish its initial Surface")
                shader_ready = threading.Event()
                shader_errors = []

                def activate_shader():
                    try:
                        session.effect = "custom_shader"
                        session.custom_shader_amount = 0.65
                        if not session._register_custom_shader_worker():
                            raise RuntimeError("Custom GLSL registration failed before restore/close race")
                        session._render()
                        if session.custom_shader_id <= 0 or session.custom_shader_target_id <= 0:
                            raise RuntimeError("Custom GLSL resources were not active before restore/close race")
                    except Exception as error:
                        shader_errors.append(error)
                    finally:
                        shader_ready.set()

                session.enqueue(activate_shader)
                if not shader_ready.wait(12.0):
                    raise RuntimeError("Lifecycle Race active shader setup timed out")
                if shader_errors:
                    raise shader_errors[0]

                session.run_texture_view_destroy_recreate_test(race_close_on_restore=True)
                deadline = time.time() + 60.0
                while session.texture_benchmark_running and time.time() < deadline:
                    time.sleep(0.02)
                if session.texture_benchmark_running:
                    raise RuntimeError("Close-during-Surface-restore race diagnostic timed out")
                if not session.shutdown_complete.is_set() or session.worker.is_alive():
                    raise RuntimeError("Close-during-Surface-restore did not fully stop the old session")
                if not session.lifecycle_race_close_triggered.is_set():
                    raise RuntimeError("Close-during-Surface-restore callback was not observed")
                if (session.renderer_id != 0 or session.session_id != 0 or session.texture_id != 0
                        or session.custom_shader_id != 0 or not session.worker_stopped.is_set()):
                    raise RuntimeError("Old session retained resources after restore/close race")
                close_race_passes += 1
                self.log("LIFECYCLE RESTORE/CLOSE RACE PASS: cycle=%d/%d replacement_callback=true old_renderer_destroyed=true old_worker_stopped=true" %
                         (cycle, race_cycles))

                # Reopen immediately after the close callback. open_lab must retire
                # the closed session reference and create a distinct Renderer.
                old_session = session
                self._session_stress_ui_call(self.open_lab)
                new_session = self.session
                if new_session is None or new_session is old_session:
                    raise RuntimeError("Immediate reopen did not create a distinct Shader Lab session")
                if not new_session.surface_ready.wait(20.0):
                    raise RuntimeError("Immediate reopen did not attach and present a new Surface")
                if new_session.renderer_id <= 0 or new_session.renderer_id == old_session.renderer_id:
                    raise RuntimeError("Immediate reopen did not create a fresh Renderer identity")
                old_session.worker.join(10.0)
                if old_session.worker.is_alive() or not old_session.worker_stopped.is_set():
                    raise RuntimeError("Previous render worker remained alive after immediate reopen")
                reopen_passes += 1
                self.log("LIFECYCLE IMMEDIATE REOPEN PASS: cycle=%d/%d old_renderer_destroyed=true new_renderer_id=%d new_session_id=%d old_worker_stopped=true" %
                         (cycle, race_cycles, new_session.renderer_id, new_session.session_id))

            active = self.session
            if active is None or not active.surface_ready.wait(15.0):
                raise RuntimeError("No active Shader Lab session available for Activity pause/resume test")
            shader_ready = threading.Event()
            shader_errors = []

            def prepare_pause_shader():
                try:
                    active.effect = "custom_shader"
                    active.custom_shader_amount = 0.65
                    if active.custom_shader_id <= 0 and not active._register_custom_shader_worker():
                        raise RuntimeError("Custom GLSL registration failed before Activity pause")
                    active._render()
                except Exception as error:
                    shader_errors.append(error)
                finally:
                    shader_ready.set()

            active.enqueue(prepare_pause_shader)
            if not shader_ready.wait(12.0):
                raise RuntimeError("Activity pause shader preparation timed out")
            if shader_errors:
                raise shader_errors[0]

            activity = self._activity()
            application = activity.getApplication()
            lifecycle_callback = _ActivityLifecycleTrace(activity, paused_event, resumed_event)
            application.registerActivityLifecycleCallbacks(lifecycle_callback)
            active.set_status("Lifecycle Race: сверни ExteraGram кнопкой Home и вернись в приложение")
            self.log("ACTIVITY PAUSE/RESUME WAITING: active_shader=true amount=0.65; press Home, then return to ExteraGram")

            def pump_frames():
                while not render_pump_stop.wait(0.12):
                    if active.closed:
                        return
                    active.enqueue(active._render)

            render_pump = threading.Thread(target=pump_frames,
                                           name="ShaderLabLifecycleRenderPump", daemon=True)
            render_pump.start()
            if not paused_event.wait(90.0):
                raise RuntimeError("Real Activity.onPause was not observed within 90 seconds; user background transition required")
            render_pump_stop.set()
            self.log("ACTIVITY ONPAUSE OBSERVED: actual_activity_callback=true active_shader=true")
            if not resumed_event.wait(120.0):
                raise RuntimeError("Real Activity.onResume was not observed within 120 seconds; return to ExteraGram")
            self.log("ACTIVITY ONRESUME OBSERVED: actual_activity_callback=true")

            deadline = time.time() + 25.0
            while time.time() < deadline:
                if active.closed:
                    raise RuntimeError("Shader Lab dialog closed during Activity pause/resume")
                if active.session_id > 0 and active.texture_id > 0 and active.surface is not None:
                    break
                time.sleep(0.05)
            if active.session_id <= 0 or active.texture_id <= 0 or active.surface is None:
                raise RuntimeError("Engine Surface/session was not live after Activity.onResume")

            render_done = threading.Event()
            render_errors = []

            def verify_resumed_render():
                try:
                    if active.custom_shader_id <= 0 and not active._register_custom_shader_worker():
                        raise RuntimeError("Custom GLSL descriptor was not restored after Activity resume")
                    active._render()
                    if (active.custom_shader_id <= 0 or active.custom_shader_target_id <= 0
                            or active.custom_shader_last_executed_amount is None
                            or abs(float(active.custom_shader_last_executed_amount) - 0.65) > 0.0001):
                        raise RuntimeError("Active custom shader did not render with restored amount after Activity resume")
                except Exception as error:
                    render_errors.append(error)
                finally:
                    render_done.set()

            active.enqueue(verify_resumed_render)
            if not render_done.wait(15.0):
                raise RuntimeError("Post-resume custom shader render timed out")
            if render_errors:
                raise render_errors[0]
            pause_resume_passed = True
            self.log("ACTIVITY PAUSE/RESUME PASS: onPause=true onResume=true surface_live=true active_shader_rendered=true amount=0.65")

        except Exception as error:
            self.log_exception("Lifecycle Race Stress failed: close_races=%d immediate_reopens=%d pause_resume=%s" %
                               (close_race_passes, reopen_passes, str(pause_resume_passed)), error)
        finally:
            render_pump_stop.set()
            if render_pump is not None:
                render_pump.join(3.0)
                if render_pump.is_alive():
                    cleanup_ok = False
                    self.log("WARNING: lifecycle render pump remained alive")
            if application is not None and lifecycle_callback is not None:
                try:
                    application.unregisterActivityLifecycleCallbacks(lifecycle_callback)
                except Exception as error:
                    cleanup_ok = False
                    self.log("WARNING: ActivityLifecycleCallbacks unregister failed: " + str(error))
            active = self.session
            if active is not None and not active.closed:
                try:
                    self._session_stress_ui_call(lambda: active.dialog.dismiss())
                    if not active.shutdown_complete.wait(20.0):
                        cleanup_ok = False
                        self.log("WARNING: Lifecycle Race cleanup timed out waiting for renderer shutdown")
                    active.worker.join(10.0)
                    if active.worker.is_alive():
                        cleanup_ok = False
                        self.log("WARNING: Lifecycle Race render worker remained alive")
                except Exception as cleanup_error:
                    cleanup_ok = False
                    self.log("WARNING: Lifecycle Race dialog cleanup failed: " + str(cleanup_error))
            if active is not None and self.session is active and active.closed:
                self._session_stress_ui_call(lambda: setattr(self, "session", None))
            with self._session_stress_lock:
                self._session_stress_running = False

        if (cleanup_ok and close_race_passes == race_cycles and reopen_passes == race_cycles
                and pause_resume_passed):
            self.log("LIFECYCLE RACE STRESS PASS: restore_close_races=%d immediate_reopens=%d activity_onPause=true activity_onResume=true active_shader_restored=true callbacks_unregistered=true workers_stopped=true" %
                     (close_race_passes, reopen_passes))
        else:
            self.log("LIFECYCLE RACE STRESS INCOMPLETE: restore_close_races=%d/%d immediate_reopens=%d/%d activity_pause_resume=%s cleanup_ok=%s" %
                     (close_race_passes, race_cycles, reopen_passes, race_cycles,
                      str(pause_resume_passed), str(cleanup_ok)))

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
        required = ("create_renderer", "attach_surface", "attach_surface_gles2_diagnostic", "get_gles_context_info", "create_texture", "create_render_target",
                    "upload_bitmap", "frame_begin", "draw_fit", "draw_texture_tint", "draw_channels",
                    "blur_texture", "execute_effects", "register_custom_shader", "has_custom_shader",
                    "unregister_custom_shader", "execute_custom_shader", "frame_end", "delete_texture",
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
            EditText = _J("android.widget.EditText")
            ScrollView = _J("android.widget.ScrollView")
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
            custom_shader_controls = LinearLayout(activity)
            custom_shader_controls.setOrientation(LinearLayout.VERTICAL)
            custom_shader_actions_primary = LinearLayout(activity)
            custom_shader_actions_primary.setOrientation(LinearLayout.HORIZONTAL)
            custom_shader_actions_secondary = LinearLayout(activity)
            custom_shader_actions_secondary.setOrientation(LinearLayout.HORIZONTAL)
            custom_shader_actions_presets = LinearLayout(activity)
            custom_shader_actions_presets.setOrientation(LinearLayout.HORIZONTAL)
            custom_shader_actions_tests = LinearLayout(activity)
            custom_shader_actions_tests.setOrientation(LinearLayout.HORIZONTAL)
            custom_shader_actions_lifecycle = LinearLayout(activity)
            custom_shader_actions_lifecycle.setOrientation(LinearLayout.HORIZONTAL)
            custom_shader_actions_pipeline = LinearLayout(activity)
            custom_shader_actions_pipeline.setOrientation(LinearLayout.HORIZONTAL)
            custom_shader_actions_parameter_stress = LinearLayout(activity)
            custom_shader_actions_parameter_stress.setOrientation(LinearLayout.HORIZONTAL)
            custom_shader_actions_surface_lifecycle = LinearLayout(activity)
            custom_shader_actions_surface_lifecycle.setOrientation(LinearLayout.HORIZONTAL)
            custom_shader_actions_multi_descriptor = LinearLayout(activity)
            custom_shader_actions_multi_descriptor.setOrientation(LinearLayout.HORIZONTAL)
            custom_shader_actions_multipass_soak = LinearLayout(activity)
            custom_shader_actions_multipass_soak.setOrientation(LinearLayout.HORIZONTAL)
            custom_shader_actions_profile_probe = LinearLayout(activity)
            custom_shader_actions_profile_probe.setOrientation(LinearLayout.HORIZONTAL)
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

            benchmark_heading = TextView(activity)
            benchmark_heading.setText(String("Texture Scale Benchmark · Gaussian Blur radius 8"))
            benchmark_heading.setTextSize(13)
            benchmark_heading.setPadding(0, dp(8), 0, dp(2))
            controls.addView(benchmark_heading, LayoutParams(-1, -2))

            benchmark_row = LinearLayout(activity)
            benchmark_row.setOrientation(LinearLayout.HORIZONTAL)
            for benchmark_size in (256, 512, 1024, 2048):
                benchmark_button = Button(activity)
                benchmark_button.setText(String(str(benchmark_size)))
                benchmark_button.setTextSize(11)
                benchmark_button.setAllCaps(False)
                benchmark_callback = _ButtonClick(
                    lambda selected=benchmark_size: session.benchmark_texture_size(selected))
                session.click_callbacks.append(benchmark_callback)
                benchmark_button.setOnClickListener(benchmark_callback)
                benchmark_row.addView(benchmark_button, LayoutParams(0, -2, 1.0))
            controls.addView(benchmark_row, LayoutParams(-1, -2))

            lifecycle_heading = TextView(activity)
            lifecycle_heading.setText(String("Upload / RenderTarget Lifecycle Benchmark"))
            lifecycle_heading.setTextSize(13)
            lifecycle_heading.setPadding(0, dp(6), 0, dp(2))
            controls.addView(lifecycle_heading, LayoutParams(-1, -2))

            lifecycle_row = LinearLayout(activity)
            lifecycle_row.setOrientation(LinearLayout.HORIZONTAL)
            for lifecycle_size in (256, 512, 1024, 2048):
                lifecycle_button = Button(activity)
                lifecycle_button.setText(String(str(lifecycle_size)))
                lifecycle_button.setTextSize(11)
                lifecycle_button.setAllCaps(False)
                lifecycle_callback = _ButtonClick(
                    lambda selected=lifecycle_size: session.benchmark_upload_lifecycle(selected))
                session.click_callbacks.append(lifecycle_callback)
                lifecycle_button.setOnClickListener(lifecycle_callback)
                lifecycle_row.addView(lifecycle_button, LayoutParams(0, -2, 1.0))
            controls.addView(lifecycle_row, LayoutParams(-1, -2))

            reuse_row = LinearLayout(activity)
            reuse_row.setOrientation(LinearLayout.HORIZONTAL)
            reuse_button = Button(activity)
            reuse_button.setText(String("Проверить повторное использование GPU-ресурсов"))
            reuse_button.setTextSize(11)
            reuse_button.setAllCaps(False)
            reuse_callback = _ButtonClick(session.benchmark_gpu_resource_reuse)
            session.click_callbacks.append(reuse_callback)
            reuse_button.setOnClickListener(reuse_callback)
            reuse_row.addView(reuse_button, LayoutParams(-1, -2))
            controls.addView(reuse_row, LayoutParams(-1, -2))

            blur_heading = TextView(activity)
            blur_heading.setText(String("Gaussian Blur · радиус размытия"))
            blur_heading.setTextSize(13)
            blur_heading.setPadding(0, 8, 0, 2)
            controls.addView(blur_heading, LayoutParams(-1, -2))

            blur_row = LinearLayout(activity)
            blur_row.setOrientation(LinearLayout.HORIZONTAL)
            blur_row.setPadding(0, dp(1), 0, dp(1))
            blur_label = TextView(activity)
            blur_label.setText(String("Radius"))
            blur_label.setTextSize(12)
            blur_label.setGravity(16)
            blur_row.addView(blur_label, LayoutParams(dp(92), dp(40)))
            blur_seekbar = SeekBar(activity)
            blur_seekbar.setMax(23)
            blur_seekbar.setProgress(7)
            blur_row.addView(blur_seekbar, LayoutParams(0, dp(40), 1.0))
            blur_value = TextView(activity)
            blur_value.setTextSize(12)
            blur_value.setGravity(17)
            blur_value.setText(String("8"))
            blur_row.addView(blur_value, LayoutParams(dp(48), dp(40)))
            def on_blur_radius(progress):
                radius = int(progress) + 1
                blur_value.setText(String(str(radius)))
                session.set_gaussian_blur_radius(radius)
            blur_callback = _SeekBarChange(on_blur_radius)
            session.seek_callbacks.append(blur_callback)
            blur_seekbar.setOnSeekBarChangeListener(blur_callback)
            session.blur_seekbar = blur_seekbar
            session.blur_value_label = blur_value
            controls.addView(blur_row, LayoutParams(-1, -2))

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

            controls.addView(primary_controls, LayoutParams(-1, -2))
            controls.addView(secondary_controls, LayoutParams(-1, -2))
            controls.addView(chain_controls, LayoutParams(-1, -2))
            controls.addView(color_adjust_controls, LayoutParams(-1, -2))
            custom_shader_heading = TextView(activity)
            custom_shader_heading.setText(String("Custom GLSL · пользовательский фрагментный шейдер"))
            custom_shader_heading.setTextSize(13)
            custom_shader_heading.setPadding(0, 8, 0, 2)
            controls.addView(custom_shader_heading, LayoutParams(-1, -2))

            def add_custom_button(parent, label, callback_fn):
                button = Button(activity)
                button.setText(String(label))
                button.setTextSize(12)
                button.setAllCaps(False)
                callback = _ButtonClick(callback_fn)
                session.click_callbacks.append(callback)
                button.setOnClickListener(callback)
                parent.addView(button, LayoutParams(0, -2, 1.0))

            def open_custom_editor():
                editor = Dialog(activity)
                editor.setTitle(String("Custom GLSL · редактор"))
                editor_root = LinearLayout(activity)
                editor_root.setOrientation(LinearLayout.VERTICAL)
                editor_root.setPadding(dp(12), dp(10), dp(12), dp(10))
                editor_scroll = ScrollView(activity)
                editor_content = LinearLayout(activity)
                editor_content.setOrientation(LinearLayout.VERTICAL)
                contract_note = TextView(activity)
                contract_note.setText(String(
                    "Сохраняй интерфейс v1: uniform sampler2D uTexture и "
                    "uniform float uParam_amount. Vertex shader и координаты принадлежат Engine."
                ))
                contract_note.setTextSize(12)
                editor_content.addView(contract_note, LayoutParams(-1, -2))

                label2 = TextView(activity)
                label2.setText(String("GLSL ES 1.00 · GLES 2.0"))
                editor_content.addView(label2, LayoutParams(-1, -2))
                source2 = EditText(activity)
                source2.setSingleLine(False)
                source2.setMinLines(7)
                source2.setGravity(48)
                source2.setText(String(session.custom_shader_gles2_source))
                editor_content.addView(source2, LayoutParams(-1, dp(190)))

                label3 = TextView(activity)
                label3.setText(String("GLSL ES 3.00 · GLES 3.0"))
                editor_content.addView(label3, LayoutParams(-1, -2))
                source3 = EditText(activity)
                source3.setSingleLine(False)
                source3.setMinLines(7)
                source3.setGravity(48)
                source3.setText(String(session.custom_shader_gles3_source))
                editor_content.addView(source3, LayoutParams(-1, dp(190)))
                editor_scroll.addView(editor_content)
                editor_root.addView(editor_scroll, LayoutParams(-1, 0, 1.0))

                register_button = Button(activity)
                register_button.setText(String("Зарегистрировать GLSL"))
                register_button.setAllCaps(False)
                def save_sources():
                    try:
                        session.set_custom_shader_sources(
                            str(source2.getText().toString()),
                            str(source3.getText().toString()))
                        editor.dismiss()
                    except Exception as error:
                        self.log_exception("Custom GLSL editor validation failed", error)
                        session.set_status("Ошибка GLSL: " + str(error))
                register_callback = _ButtonClick(save_sources)
                session.click_callbacks.append(register_callback)
                register_button.setOnClickListener(register_callback)
                editor_root.addView(register_button, LayoutParams(-1, -2))
                editor.setContentView(editor_root)
                session.custom_editor_dialog = editor
                editor.show()

            add_custom_button(custom_shader_actions_primary, "Редактор GLSL", open_custom_editor)
            add_custom_button(custom_shader_actions_primary, "Запустить", lambda: session.select_effect("custom_shader"))
            add_custom_button(custom_shader_actions_secondary, "Проверить", session.check_custom_shader)
            add_custom_button(custom_shader_actions_secondary, "Снять регистрацию", session.unregister_custom_shader)
            add_custom_button(custom_shader_actions_presets, "Сепия + виньетка", session.load_sepia_vignette_preset)
            add_custom_button(custom_shader_actions_tests, "Проверка ошибок GLSL и восстановления", session.run_custom_shader_failure_recovery_test)
            add_custom_button(custom_shader_actions_lifecycle, "Shader Lifecycle & Stability", session.run_custom_shader_lifecycle_stability_test)
            add_custom_button(custom_shader_actions_pipeline, "Shader Pipeline Validation · 3 passes", session.run_custom_shader_pipeline_validation)
            add_custom_button(custom_shader_actions_pipeline, "Pipeline Failure & Recovery", session.run_custom_shader_pipeline_failure_recovery)
            add_custom_button(custom_shader_actions_pipeline, "Pipeline Resize & Soak · 12 cycles", session.run_custom_shader_pipeline_resize_soak)
            add_custom_button(custom_shader_actions_pipeline, "Multi-Pass Shader Composition", session.run_custom_shader_multipass_composition_test)
            add_custom_button(custom_shader_actions_multipass_soak, "Multi-Pass Composition Soak · 12 cycles", session.run_custom_shader_multipass_soak_test)
            add_custom_button(custom_shader_actions_multipass_soak, "Multi-Pass Extended Soak · 24 cycles / 4 sizes", session.run_custom_shader_multipass_extended_soak_test)
            add_custom_button(custom_shader_actions_multipass_soak, "Multi-Pass Resource Soak · 120 cycles / 5 rounds", session.run_custom_shader_multipass_resource_soak_test)
            add_custom_button(custom_shader_actions_multipass_soak, "Multi-Pass Surface Recovery · 3 detach/reattach cycles", session.run_custom_shader_multipass_surface_recovery_test)
            add_custom_button(custom_shader_actions_profile_probe, "GLES Profile Probe · red / green", session.run_custom_shader_profile_probe)
            add_custom_button(custom_shader_actions_profile_probe, "GLES2 Engine Shader Manager · GLSL ES 1.00", session.run_gles2_only_profile_probe)
            add_custom_button(custom_shader_actions_profile_probe, "GLES Profile Branch Gate · exclusive source", session.run_custom_shader_profile_branch_gate)
            add_custom_button(custom_shader_actions_parameter_stress, "Custom Shader Parameter Stress · 33 updates", session.run_custom_shader_parameter_stress_test)
            add_custom_button(custom_shader_actions_parameter_stress, "Typed GLSL Parameters · Float/Int/Vec2/Vec4", session.run_custom_shader_typed_parameter_test)
            add_custom_button(custom_shader_actions_surface_lifecycle, "Shader Surface Resize & Reattach", session.run_custom_shader_surface_resize_reattach_test)
            add_custom_button(custom_shader_actions_surface_lifecycle, "TextureView Destroy / Recreate · 3 cycles", session.run_texture_view_destroy_recreate_test)
            add_custom_button(custom_shader_actions_multi_descriptor, "Custom Shader Multi-Descriptor Isolation", session.run_custom_shader_multi_descriptor_test)
            custom_shader_controls.addView(custom_shader_actions_primary, LayoutParams(-1, -2))
            custom_shader_controls.addView(custom_shader_actions_secondary, LayoutParams(-1, -2))
            custom_shader_controls.addView(custom_shader_actions_presets, LayoutParams(-1, -2))
            custom_shader_controls.addView(custom_shader_actions_tests, LayoutParams(-1, -2))
            custom_shader_controls.addView(custom_shader_actions_lifecycle, LayoutParams(-1, -2))
            custom_shader_controls.addView(custom_shader_actions_pipeline, LayoutParams(-1, -2))
            custom_shader_controls.addView(custom_shader_actions_parameter_stress, LayoutParams(-1, -2))
            custom_shader_controls.addView(custom_shader_actions_surface_lifecycle, LayoutParams(-1, -2))
            custom_shader_controls.addView(custom_shader_actions_multipass_soak, LayoutParams(-1, -2))
            custom_shader_controls.addView(custom_shader_actions_profile_probe, LayoutParams(-1, -2))
            custom_shader_controls.addView(custom_shader_actions_multi_descriptor, LayoutParams(-1, -2))
            controls.addView(custom_shader_controls, LayoutParams(-1, -2))

            custom_parameter_row = LinearLayout(activity)
            custom_parameter_row.setOrientation(LinearLayout.HORIZONTAL)
            custom_parameter_label = TextView(activity)
            custom_parameter_label.setText(String("amount"))
            custom_parameter_label.setTextSize(12)
            custom_parameter_label.setGravity(16)
            custom_parameter_row.addView(custom_parameter_label, LayoutParams(dp(92), dp(40)))
            custom_parameter_seekbar = SeekBar(activity)
            custom_parameter_seekbar.setMax(100)
            custom_parameter_seekbar.setProgress(50)
            custom_parameter_row.addView(custom_parameter_seekbar, LayoutParams(0, dp(40), 1.0))
            custom_parameter_value = TextView(activity)
            custom_parameter_value.setTextSize(12)
            custom_parameter_value.setGravity(17)
            custom_parameter_value.setText(String("0.50"))
            custom_parameter_row.addView(custom_parameter_value, LayoutParams(dp(48), dp(40)))
            def on_custom_amount(progress):
                amount = float(progress) / 100.0
                custom_parameter_value.setText(String("%.2f" % amount))
                session.set_custom_shader_amount(amount)
            custom_parameter_callback = _SeekBarChange(on_custom_amount)
            session.seek_callbacks.append(custom_parameter_callback)
            custom_parameter_seekbar.setOnSeekBarChangeListener(custom_parameter_callback)
            session.custom_shader_seekbar = custom_parameter_seekbar
            session.custom_shader_value_label = custom_parameter_value
            controls.addView(custom_parameter_row, LayoutParams(-1, -2))

            add_color_adjust_slider("brightness", "Яркость", 100)
            add_color_adjust_slider("contrast", "Контраст", 100)
            add_color_adjust_slider("saturation", "Насыщенность", 100)

            texture_view = TextureView(activity)
            texture_view.setOpaque(True)
            texture_view.setSurfaceTextureListener(session.texture_callbacks)
            session.texture_view = texture_view

            controls_scroll = ScrollView(activity)
            controls_scroll.setFillViewport(False)
            controls_scroll.addView(controls)
            root.addView(controls_scroll, LayoutParams(-1, dp(360)))
            root.addView(texture_view, LayoutParams(-1, 0, 1.0))
            root.addView(session.status_view, LayoutParams(-1, -2))
            dialog.setContentView(root)
            session.dialog_root = root
            dialog.setOnDismissListener(session.dismiss_callback)
            session.dialog = dialog
            self.session = session
            dialog.show()
            window = dialog.getWindow()
            session.dialog_window = window
            if window is not None:
                decor = window.getDecorView()
                def lock_dialog_width():
                    try:
                        measured_width = int(decor.getWidth())
                        if measured_width > 0:
                            session.dialog_window_width = measured_width
                            # Freeze the initially measured dialog width. The resize
                            # soak may resize TextureView, but must not resize the
                            # wrap-content Dialog itself as a side effect.
                            window.setLayout(measured_width, -2)
                            session.log("Dialog width locked for Surface resize tests: %dpx" % measured_width)
                        else:
                            session.log("WARNING: unable to lock dialog width; decor width is zero")
                    except Exception as error:
                        session.log("WARNING: dialog width lock failed: " + str(error))
                decor.post(_PostRunnable(lock_dialog_width))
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
                subtext="Обычный вывод, оттенок, каналы, Gaussian Blur с радиусом 1–24, Effects chain, Color Adjust и пользовательские GLSL ES 1.00/3.00 с параметром amount. Требуется ChatWallEngine с Custom Shader Runtime API.",
                on_click=lambda *args: run_on_ui_thread(self.open_lab),
            ),
            Divider(),
            Text(
                text="Тесты и диагностика",
                subtext="Стресс-тесты жизненного цикла, Surface, Renderer и восстановления. Все сценарии собраны в одной панели.",
                on_click=lambda *args: self._open_tests_from_settings(),
            ),
            Divider(),
            Text(
                text="Диагностические логи · запись выключена",
                subtext="Запись по умолчанию отключена. Здесь можно явно включить её, просмотреть и скопировать логи.",
                icon="msg_info",
                on_click=lambda *args: self._open_logs_from_settings(),
            ),
        ]
