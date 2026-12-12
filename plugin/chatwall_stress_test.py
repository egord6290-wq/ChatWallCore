# -*- coding: utf-8 -*-
"""ChatWallStressTest — standalone on-device Engine API and GLES smoke tester."""
import datetime
import math
import os
import queue
import sys
import threading
import time
import traceback
import uuid

from android_utils import run_on_ui_thread
from base_plugin import BasePlugin
from android.content import ClipData
from java import dynamic_proxy, jclass
from java.lang import Float, Integer, Long, String
from org.telegram.messenger import ApplicationLoader
from ui.settings import Divider, Header, Text


__id__ = "chatwall_stress_test"
__name__ = "ChatWall Stress Test"
__description__ = "Изолированная проверка ChatWallEngine, GPU API и жизненного цикла ресурсов"
__author__ = "@DeathSpank17"
__version__ = "0.8.5-recovery-event-trace-build1"
__build_marker__ = "20261212-stress-recovery-event-trace-001"
__min_version__ = "13.2.2"
__category__ = "libraries"
__icon__ = "ChatWallCorePlugins/0"


_LOG_LIMIT = 2000
_LOG_VIEW_REFRESH_INTERVAL_SECONDS = 2.0
_FUTURE_TIMEOUT_SECONDS = 15
_TEXTURE_STRESS_CYCLES = 3
_LIFECYCLE_STRESS_CYCLES = 3
_LIFECYCLE_RENDERER_CYCLES = 3
_LIFECYCLE_SOAK_ROUNDS = 12
_LIFECYCLE_SOAK_INTERVAL_SECONDS = 1.0
_LIFECYCLE_SOAK_MAX_DURATION_SECONDS = 180
_LIFECYCLE_SOAK_MAX_LATENCY_SAMPLES = 512
_EGL_RECOVERY_PROBES = 120
_EGL_RECOVERY_INTERVAL_SECONDS = 1.0
_EGL_RECOVERY_MAX_DURATION_SECONDS = 180
_EGL_RECOVERY_MAX_RECOVERIES = 4
_EGL_RECOVERY_EXTENDED_PROBES = 600
_EGL_RECOVERY_EXTENDED_MAX_DURATION_SECONDS = 660
_EGL_CONTEXT_RECREATE_CYCLES = 3
_EGL_CONTEXT_RECREATE_MAX_DURATION_SECONDS = 90
_EGL_RECOVERY_API_GUARD_ITERATIONS = 12
_EGL_SESSION_READY = 0
_EGL_SESSION_SURFACE_LOST = 1
_EGL_SESSION_CONTEXT_LOST = 2
_EGL_SESSION_UNKNOWN = 3
_EFFECTS_STRESS_CYCLES = 2
_SOAK_ROUNDS = 4
_SOAK_INTERVAL_SECONDS = 2.0
_SOAK_MAX_DURATION_SECONDS = 180
_SOAK_MAX_LATENCY_SAMPLES = 2048
_EFFECTS_STRESS_PROFILES = (
    ("normal-1", (0,), (0.0, 0.0, 0.0, 0.0), "reference"),
    ("tint-1", (1,), (0.72, 0.88, 1.0, 1.0), "reference"),
    ("normal-tint-blur-3", (0, 1, 2), (
        0.0, 0.0, 0.0, 0.0,
        0.82, 0.68, 1.0, 1.0,
        20.0, 0.0, 0.0, 0.0,
    ), "reference"),
    ("mixed-chain-8", (0, 1, 0, 2, 1, 0, 2, 1), (
        0.0, 0.0, 0.0, 0.0,
        0.88, 0.72, 1.0, 1.0,
        0.0, 0.0, 0.0, 0.0,
        12.0, 0.0, 0.0, 0.0,
        1.0, 0.78, 0.62, 1.0,
        0.0, 0.0, 0.0, 0.0,
        20.0, 0.0, 0.0, 0.0,
        0.72, 0.90, 1.0, 1.0,
    ), "reference"),
)
_TEXTURE_STRESS_SIZES = ((64, 64), (96, 64), (128, 96), (160, 128))
_REQUIRED_API = (
    "create_renderer",
    "attach_surface",
    "create_texture",
    "upload_bitmap",
    "frame_begin",
    "draw_texture_tint",
    "frame_end",
    "delete_texture",
    "detach_surface",
    "destroy_renderer",
    "last_error",
)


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
    def __init__(self, session, generation):
        super().__init__()
        self.session = session
        self.generation = int(generation)

    def onSurfaceTextureAvailable(self, surface_texture, width, height):
        self.session.on_surface_available(surface_texture, width, height, self.generation)

    def onSurfaceTextureSizeChanged(self, surface_texture, width, height):
        self.session.on_surface_size_changed(width, height, self.generation)

    def onSurfaceTextureDestroyed(self, surface_texture):
        return self.session.on_surface_destroyed(surface_texture, self.generation)

    def onSurfaceTextureUpdated(self, surface_texture):
        self.session.on_surface_updated(self.generation)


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


class StressTestSession(object):
    """Owns one diagnostic Surface, renderer, texture, worker and run report."""

    def __init__(self, plugin, runtime, dialog):
        self.plugin = plugin
        self.runtime = runtime
        self.api = runtime["native_api"]
        self.dialog = dialog
        self.run_id = uuid.uuid4().hex[:10]
        self.renderer_id = 0
        self.session_id = 0
        self.surface_detach_confirmed = True
        self.texture_id = 0
        self.surface = None
        self.surface_texture = None
        self.pending_surface_textures = []
        self.surface_cleanup_queued = False
        self.bitmap = None
        self.texture_view = None
        self.status_view = None
        self.closed = False
        self.ready = False
        self.lock = threading.RLock()
        self.ops = queue.Queue()
        self.click_callbacks = []
        self.view_generation = 1
        self.texture_callback_refs = []
        self.texture_callbacks = _TextureCallbacks(self, self.view_generation)
        self.texture_callback_refs.append(self.texture_callbacks)
        self.dismiss_callback = _DialogDismiss(self)
        self.report_lines = []
        self.cleanup_errors = []
        self.shutdown_complete = False
        self.report_finalized = False
        self.texture_stress_queued = False
        self.texture_stress_active = False
        self.lifecycle_stress_queued = False
        self.lifecycle_stress_active = False
        self.lifecycle_soak_queued = False
        self.lifecycle_soak_active = False
        self.lifecycle_soak_started_at = 0.0
        self.lifecycle_soak_latency_samples = []
        self.lifecycle_soak_summaries = []
        self.surface_texture_stress_queued = False
        self.surface_texture_stress_active = False
        self.effects_stress_queued = False
        self.effects_stress_active = False
        self.multiconsumer_stress_queued = False
        self.multiconsumer_stress_active = False
        self.soak_stress_queued = False
        self.soak_stress_active = False
        self.soak_started_at = 0.0
        self.soak_failures = 0
        self.soak_latency_samples = []
        self.soak_heap_samples = []
        self.soak_texture_created = 0
        self.soak_texture_uploads = 0
        self.soak_texture_draws = 0
        self.soak_texture_deleted = 0
        self.soak_render_targets_created = 0
        self.soak_render_targets_deleted = 0
        self.soak_effect_chains = 0
        self.soak_effect_passes = 0
        self.egl_recovery_queued = False
        self.egl_recovery_active = False
        self.egl_recovery_started_at = 0.0
        self.egl_recovery_summaries = []
        self.egl_recovery_events = []
        self.egl_context_recreate_queued = False
        self.egl_context_recreate_active = False
        self.egl_context_recreate_started_at = 0.0
        self.egl_context_recreate_last_finished_at = 0.0
        self.egl_context_recreate_summaries = []
        self.surface_recreation_waiting = False
        self.surface_recreation_event = None
        self.surface_recreation_dimensions = None
        self.surface_recreation_old_generation = None
        self.surface_recreation_destroyed_event = None
        self.activity = None
        self.texture_parent = None
        self.texture_layout_params = None
        self.visual_event = threading.Event()
        self.visual_armed = False
        self.visual_expected = None
        self.visual_cycle = 0
        self.visual_result = None
        self.visual_mode = "match"
        self.suites_run = ["Engine API / GLES Smoke"]
        self.started_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.worker = threading.Thread(
            target=self._worker_loop,
            name="ChatWallStress-" + self.run_id,
            daemon=True,
        )
        self.worker.start()
        self.log("RUN", "Создан диагностический прогон; run_id=" + self.run_id)
        self.log("ENGINE", "Engine plugin=" + str(runtime.get("plugin_version", "unknown"))
                 + "; Native Core=" + str(runtime.get("version", "unknown"))
                 + "; API=" + str(runtime.get("api_version", "unknown")))

    def log(self, stage, message):
        self.plugin.log_event(self.run_id, stage, message)

    def report(self, status, message):
        line = "%s | %s | %s" % (
            datetime.datetime.now().strftime("%H:%M:%S"),
            str(status),
            str(message),
        )
        self.report_lines.append(line)
        self.log("RESULT", line)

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

    def set_egl_progress(self, completed, total, frames, context_losses, surface_losses, recoveries, state):
        total = max(1, int(total))
        completed = max(0, min(int(completed), total))
        percent = int((completed * 100) / total)
        filled = int((completed * 20) / total)
        bar = "[" + ("#" * filled) + ("." * (20 - filled)) + "]"
        value = (
            "EGL LOSS RECOVERY · %s\n%s %d/%d · %d%%\n"
            "Кадры: %d · Потери контекста: %d · Потери Surface: %d · Восстановления: %d"
        ) % (
            str(state), bar, completed, total, percent,
            int(frames), int(context_losses), int(surface_losses), int(recoveries),
        )
        self.set_status(value)

    def enqueue(self, function, *args):
        with self.lock:
            if not self.closed:
                self.ops.put((function, args))
            else:
                self.log("QUEUE", "Операция пропущена: прогон уже закрывается.")

    def _worker_loop(self):
        while True:
            item = self.ops.get()
            if item is None:
                return
            function, args = item
            try:
                function(*args)
            except Exception as error:
                if "ChatWallEngine disappeared" in str(error):
                    self.log("ENGINE_GONE", str(error))
                    self.report("INTERRUPTED", "Engine plugin disappeared; queued work cancelled.")
                else:
                    self.log("ERROR", str(error))
                    self.report("FAIL", "worker: " + str(error))
                self.plugin.log_exception("Worker operation failed", error, self.run_id)
                self.set_status("Ошибка: " + str(error))
                with self.lock:
                    if not self.closed:
                        self.closed = True
                        while True:
                            try:
                                self.ops.get_nowait()
                            except queue.Empty:
                                break
                        self.ops.put((self._finalize_failure, ()))

    def _invoke(self, name, *args):
        # Teardown and frame-end remain best-effort callable through the captured
        # API snapshot after Engine unload; new work requires the same live instance.
        cleanup_methods = ("frame_end", "delete_texture", "detach_surface", "destroy_renderer", "last_error")
        if name not in cleanup_methods and not self.plugin.engine_is_current(self.runtime):
            raise RuntimeError("ChatWallEngine disappeared during the run; new operations were stopped.")
        method = self.api.get(name)
        if method is None:
            raise RuntimeError("ChatWallEngine API method is missing: " + name)
        return method.invoke(None, *args)

    def _future(self, name, *args):
        started = time.time()
        cleanup_methods = ("frame_end", "delete_texture", "detach_surface", "destroy_renderer")
        if self.soak_stress_active and name not in cleanup_methods:
            remaining = _SOAK_MAX_DURATION_SECONDS - (started - self.soak_started_at)
            if remaining <= _FUTURE_TIMEOUT_SECONDS:
                raise RuntimeError("Soak work deadline reached; refusing new work while preserving cleanup operations.")
        if self.lifecycle_soak_active and name not in cleanup_methods:
            remaining = _LIFECYCLE_SOAK_MAX_DURATION_SECONDS - (started - self.lifecycle_soak_started_at)
            if remaining <= _FUTURE_TIMEOUT_SECONDS:
                raise RuntimeError("Lifecycle Soak work deadline reached; refusing new work while preserving cleanup operations.")
        future = self._invoke(name, *args)
        if future is None:
            raise RuntimeError("Engine returned no Future for " + name)
        TimeUnit = _J("java.util.concurrent.TimeUnit")
        try:
            result = future.get(int(_FUTURE_TIMEOUT_SECONDS), TimeUnit.SECONDS)
        except Exception as error:
            detail = str(error)
            if "TimeoutException" in detail or "timed out" in detail.lower():
                self.log("WARN", "%s Future exceeded %d-second safety timeout." % (name, _FUTURE_TIMEOUT_SECONDS))
                raise RuntimeError("Engine Future %s exceeded %d seconds; operation may still be completing." % (
                    name, _FUTURE_TIMEOUT_SECONDS,
                ))
            raise
        elapsed = (time.time() - started) * 1000.0
        self.log("TIMING", "%s Future wall time: %.2f ms" % (name, elapsed))
        if self.lifecycle_soak_active and len(self.lifecycle_soak_latency_samples) < _LIFECYCLE_SOAK_MAX_LATENCY_SAMPLES:
            self.lifecycle_soak_latency_samples.append(float(elapsed))
        if self.soak_stress_active and len(self.soak_latency_samples) < _SOAK_MAX_LATENCY_SAMPLES:
            self.soak_latency_samples.append((str(name), float(elapsed)))
        return result

    def _native_error(self):
        try:
            value = str(self._invoke("last_error"))
            return value if value else "<native last_error empty>"
        except Exception as error:
            return "last_error unavailable: " + str(error)

    def _make_test_bitmap(self, width=128, height=128, variant=0):
        Bitmap = _J("android.graphics.Bitmap")
        Config = _J("android.graphics.Bitmap$Config")
        Canvas = _J("android.graphics.Canvas")
        Paint = _J("android.graphics.Paint")
        width = int(width)
        height = int(height)
        bitmap = Bitmap.createBitmap(width, height, Config.ARGB_8888)
        canvas = Canvas(bitmap)
        paint = Paint()

        # Asymmetric calibration pattern; variant changes colors without changing dimensions.
        colors = (
            ((255, 48, 48), (20, 20, 20), (48, 255, 48), (20, 20, 20)),
            ((20, 20, 20), (48, 48, 255), (20, 20, 20), (255, 255, 48)),
            ((48, 255, 255), (20, 20, 20), (255, 48, 255), (20, 20, 20)),
            ((20, 20, 20), (255, 255, 255), (20, 20, 20), (32, 32, 32)),
        )
        variant = int(variant)
        cell_width = float(width) / 4.0
        cell_height = float(height) / 4.0
        for y in range(4):
            for x in range(4):
                color = colors[(y + variant) % 4][(x + variant * 3) % 4]
                paint.setARGB(255, color[0], color[1], color[2])
                canvas.drawRect(
                    float(x) * cell_width, float(y) * cell_height,
                    float(x + 1) * cell_width, float(y + 1) * cell_height, paint,
                )
        paint.setARGB(255, 255, 255, 255)
        canvas.drawRect(width * 0.04, height * 0.04, width * 0.16, height * 0.16, paint)
        paint.setARGB(255, 0, 0, 0)
        canvas.drawRect(width * 0.84, height * 0.84, width * 0.96, height * 0.96, paint)
        return bitmap

    def on_surface_available(self, surface_texture, width, height, generation):
        with self.lock:
            if int(generation) != self.view_generation:
                self.log("SURFACE", "Ignoring stale TextureView available callback; generation=%d current=%d" % (int(generation), self.view_generation))
                return
            self.surface_texture = surface_texture
            waiting = self.surface_recreation_waiting
            event = self.surface_recreation_event
            if waiting:
                self.surface_recreation_waiting = False
                self.surface_recreation_dimensions = (int(width), int(height))
        self.log("SURFACE", "Surface available: %dx%d generation=%d" % (int(width), int(height), int(generation)))
        if waiting:
            self.log("LIFECYCLE", "New TextureView SurfaceTexture became available.")
            if event is not None:
                event.set()
            return
        self.enqueue(self._attach_and_smoke, surface_texture, int(width), int(height))

    def on_surface_size_changed(self, width, height, generation):
        with self.lock:
            if int(generation) != self.view_generation:
                return
        self.log("SURFACE", "Surface size changed: %dx%d" % (int(width), int(height)))
        self.enqueue(self._run_frame, "surface-size-change")

    @staticmethod
    def _visual_pixel_key(pixel):
        value = int(pixel)
        return ((value >> 19) & 31, (value >> 11) & 31, (value >> 3) & 31)

    @classmethod
    def _visual_sample_grid(cls, bitmap):
        width = int(bitmap.getWidth())
        height = int(bitmap.getHeight())
        if width < 4 or height < 4:
            raise RuntimeError("Visual verification bitmap is smaller than 4x4.")
        return [
            [
                cls._visual_pixel_key(bitmap.getPixel(
                    min(width - 1, int((x + 0.5) * width / 4.0)),
                    min(height - 1, int((y + 0.5) * height / 4.0)),
                ))
                for x in range(4)
            ]
            for y in range(4)
        ]

    @staticmethod
    def _reference_quantize(value):
        return max(0, min(255, int(float(value) + 0.5)))

    @staticmethod
    def _reference_sample_linear(image, x, y):
        height = len(image)
        width = len(image[0])
        x = max(0.0, min(float(width - 1), float(x)))
        y = max(0.0, min(float(height - 1), float(y)))
        x0 = int(math.floor(x))
        y0 = int(math.floor(y))
        x1 = min(width - 1, x0 + 1)
        y1 = min(height - 1, y0 + 1)
        tx = x - float(x0)
        ty = y - float(y0)
        p00 = image[y0][x0]
        p10 = image[y0][x1]
        p01 = image[y1][x0]
        p11 = image[y1][x1]
        result = []
        for channel in range(4):
            top = float(p00[channel]) * (1.0 - tx) + float(p10[channel]) * tx
            bottom = float(p01[channel]) * (1.0 - tx) + float(p11[channel]) * tx
            result.append(top * (1.0 - ty) + bottom * ty)
        return result

    def _reference_bitmap_pixels(self, bitmap):
        width = int(bitmap.getWidth())
        height = int(bitmap.getHeight())
        Array = _J("java.lang.reflect.Array")
        pixels = Array.newInstance(Integer.TYPE, width * height)
        bitmap.getPixels(pixels, 0, width, 0, 0, width, height)
        image = []
        for y in range(height):
            if y % 4 == 0:
                time.sleep(0)
            row = []
            for x in range(width):
                value = int(Array.getInt(pixels, y * width + x))
                row.append((
                    (value >> 16) & 255,
                    (value >> 8) & 255,
                    value & 255,
                    (value >> 24) & 255,
                ))
            image.append(row)
        return image

    def _reference_blur(self, source, radius):
        width = len(source[0])
        height = len(source)
        iterations = 2 if int(radius) > 8 else 1
        iteration_scale = math.sqrt(float(iterations))
        sigma = max(0.65, float(radius) / (3.0 * iteration_scale))
        sample_step = max(0.75, float(radius) / (6.0 * iteration_scale))
        weights = []
        weight_sum = 0.0
        for tap in range(7):
            distance = float(tap) * sample_step
            weight = math.exp(-(distance * distance) / (2.0 * sigma * sigma))
            weights.append(weight)
            weight_sum += (1.0 if tap == 0 else 2.0) * weight
        weights = [weight / weight_sum for weight in weights]

        # Precompute the exact bilinear coordinate pairs used by the separable
        # kernel. Horizontal samples interpolate only within one source row;
        # vertical samples interpolate only within one source column.
        x_samples = []
        for x in range(width):
            samples = []
            for tap in range(-6, 7):
                coordinate = max(
                    0.0,
                    min(float(width - 1), float(x) + float(tap) * sample_step),
                )
                x0 = int(math.floor(coordinate))
                x1 = min(width - 1, x0 + 1)
                samples.append((
                    x0, x1, coordinate - float(x0), weights[abs(tap)],
                ))
            x_samples.append(samples)

        y_samples = []
        for y in range(height):
            samples = []
            for tap in range(-6, 7):
                coordinate = max(
                    0.0,
                    min(float(height - 1), float(y) + float(tap) * sample_step),
                )
                y0 = int(math.floor(coordinate))
                y1 = min(height - 1, y0 + 1)
                samples.append((
                    y0, y1, coordinate - float(y0), weights[abs(tap)],
                ))
            y_samples.append(samples)

        def convolve(image, horizontal):
            output = []
            if horizontal:
                for y in range(height):
                    if y % 4 == 0:
                        time.sleep(0)
                    source_row = image[y]
                    row = []
                    for x in range(width):
                        red = green = blue = alpha = 0.0
                        for x0, x1, fraction, weight in x_samples[x]:
                            pixel0 = source_row[x0]
                            pixel1 = source_row[x1]
                            inverse = 1.0 - fraction
                            sample_red = float(pixel0[0]) * inverse + float(pixel1[0]) * fraction
                            sample_green = float(pixel0[1]) * inverse + float(pixel1[1]) * fraction
                            sample_blue = float(pixel0[2]) * inverse + float(pixel1[2]) * fraction
                            sample_alpha = float(pixel0[3]) * inverse + float(pixel1[3]) * fraction
                            red += sample_red * sample_alpha * weight
                            green += sample_green * sample_alpha * weight
                            blue += sample_blue * sample_alpha * weight
                            alpha += sample_alpha * weight
                        if alpha > 0.0001:
                            pixel = (
                                self._reference_quantize(red / alpha),
                                self._reference_quantize(green / alpha),
                                self._reference_quantize(blue / alpha),
                                self._reference_quantize(alpha),
                            )
                        else:
                            pixel = (0, 0, 0, 0)
                        row.append(pixel)
                    output.append(row)
            else:
                for y in range(height):
                    if y % 4 == 0:
                        time.sleep(0)
                    row = []
                    for x in range(width):
                        red = green = blue = alpha = 0.0
                        for y0, y1, fraction, weight in y_samples[y]:
                            pixel0 = image[y0][x]
                            pixel1 = image[y1][x]
                            inverse = 1.0 - fraction
                            sample_red = float(pixel0[0]) * inverse + float(pixel1[0]) * fraction
                            sample_green = float(pixel0[1]) * inverse + float(pixel1[1]) * fraction
                            sample_blue = float(pixel0[2]) * inverse + float(pixel1[2]) * fraction
                            sample_alpha = float(pixel0[3]) * inverse + float(pixel1[3]) * fraction
                            red += sample_red * sample_alpha * weight
                            green += sample_green * sample_alpha * weight
                            blue += sample_blue * sample_alpha * weight
                            alpha += sample_alpha * weight
                        if alpha > 0.0001:
                            pixel = (
                                self._reference_quantize(red / alpha),
                                self._reference_quantize(green / alpha),
                                self._reference_quantize(blue / alpha),
                                self._reference_quantize(alpha),
                            )
                        else:
                            pixel = (0, 0, 0, 0)
                        row.append(pixel)
                    output.append(row)
            return output

        # Match the established Gaussian Blur iteration policy: radius > 8
        # requires two horizontal/vertical pairs. The destination-preserving
        # Effects path must preserve this same output contract without mutating
        # the caller's source texture.
        result = source
        for _ in range(iterations):
            scratch = convolve(result, True)
            result = convolve(scratch, False)
        return result

    def _effects_reference_grid(self, pass_types, parameters):
        if self.bitmap is None:
            raise RuntimeError("CPU Effects reference requires the uploaded calibration Bitmap.")
        expected_parameter_count = len(pass_types) * 4
        if len(parameters) != expected_parameter_count:
            raise RuntimeError(
                "CPU reference expected exactly four floats per pass: passes=%d parameters=%d."
                % (len(pass_types), len(parameters))
            )
        image = self._reference_bitmap_pixels(self.bitmap)
        for pass_index, pass_type in enumerate(pass_types):
            pass_type = int(pass_type)
            parameter_offset = pass_index * 4
            pass_parameters = tuple(
                float(value) for value in parameters[parameter_offset:parameter_offset + 4]
            )
            if pass_type == 0:
                # Normal has a four-float reserved block, even though it does
                # not currently consume any values semantically.
                image = [[tuple(pixel) for pixel in row] for row in image]
            elif pass_type == 1:
                tint = pass_parameters
                tinted = []
                for row in image:
                    tinted_row = []
                    for pixel in row:
                        tinted_row.append(tuple(
                            self._reference_quantize(float(pixel[channel]) * tint[channel])
                            for channel in range(4)
                        ))
                    tinted.append(tinted_row)
                image = tinted
            elif pass_type == 2:
                # Gaussian Blur currently reads radius from the first value;
                # the remaining three floats are reserved by the API contract.
                radius = int(pass_parameters[0])
                if radius < 1 or radius > 24:
                    raise RuntimeError("CPU reference: Gaussian Blur radius is outside Engine limits.")
                image = self._reference_blur(image, radius)
            else:
                raise RuntimeError("CPU reference: unsupported Effects pass type %d." % pass_type)

        view = self.texture_view
        view_width = int(view.getWidth()) if view is not None else int(self.bitmap.getWidth())
        view_height = int(view.getHeight()) if view is not None else int(self.bitmap.getHeight())
        if view_width <= 0 or view_height <= 0:
            raise RuntimeError("CPU reference cannot resolve TextureView dimensions.")
        image_width = len(image[0])
        image_height = len(image)
        expected = []
        for grid_y in range(4):
            screen_y = int((float(grid_y) + 0.5) * float(view_height) / 4.0)
            texture_y = ((float(screen_y) + 0.5) / float(view_height)) * float(image_height) - 0.5
            row = []
            for grid_x in range(4):
                screen_x = int((float(grid_x) + 0.5) * float(view_width) / 4.0)
                texture_x = ((float(screen_x) + 0.5) / float(view_width)) * float(image_width) - 0.5
                pixel = self._reference_sample_linear(image, texture_x, texture_y)
                row.append(tuple(
                    max(0, min(31, int(float(pixel[channel]) * 31.0 / 255.0 + 0.5)))
                    for channel in range(3)
                ))
            expected.append(row)
        return expected

    def _arm_visual_expected_grid(self, expected, cycle, visual_label, visual_mode):
        with self.lock:
            self.visual_event.clear()
            self.visual_expected = expected
            self.visual_cycle = int(cycle)
            self.visual_result = None
            self.visual_mode = str(visual_mode)
            self.visual_armed = True
        self.log("VISUAL", "Armed TextureView pixel verification: suite=%s mode=%s cycle=%d generation=%d." % (
            str(visual_label), str(visual_mode), int(cycle), self.view_generation,
        ))

    def _arm_visual_reference_verification(self, expected_grid, cycle, visual_label):
        if not expected_grid or len(expected_grid) != 4:
            raise RuntimeError("CPU Effects reference grid is not a 4x4 sample set.")
        self._arm_visual_expected_grid(expected_grid, cycle, visual_label, "reference")

    def _arm_visual_verification(self, expected_bitmap, cycle, visual_label="lifecycle", visual_mode="match"):
        expected = self._visual_sample_grid(expected_bitmap)
        self._arm_visual_expected_grid(expected, cycle, visual_label, visual_mode)

    def on_surface_updated(self, generation):
        with self.lock:
            if int(generation) != self.view_generation or not self.visual_armed:
                return
            self.visual_armed = False
            event = self.visual_event
            expected = self.visual_expected
            cycle = self.visual_cycle
            visual_mode = self.visual_mode
        result = None
        captured = None
        try:
            view = self.texture_view
            if view is None:
                raise RuntimeError("TextureView disappeared before visual capture.")
            captured = view.getBitmap()
            if captured is None:
                raise RuntimeError("TextureView.getBitmap() returned null.")
            observed = self._visual_sample_grid(captured)
            matches = 0
            for flip_y in (False, True):
                for flip_x in (False, True):
                    count = 0
                    for y in range(4):
                        for x in range(4):
                            expected_y = 3 - y if flip_y else y
                            expected_x = 3 - x if flip_x else x
                            if observed[y][x] == expected[expected_y][expected_x]:
                                count += 1
                    matches = max(matches, count)
            unique_colors = len(set(pixel for row in observed for pixel in row))
            if visual_mode == "reference":
                best_matches = -1
                best_max_error = 999
                best_total_error = 999999
                for flip_y in (False, True):
                    for flip_x in (False, True):
                        candidate_matches = 0
                        candidate_max_error = 0
                        candidate_total_error = 0
                        for y in range(4):
                            for x in range(4):
                                expected_y = 3 - y if flip_y else y
                                expected_x = 3 - x if flip_x else x
                                target = expected[expected_y][expected_x]
                                actual = observed[y][x]
                                deltas = [abs(int(actual[channel]) - int(target[channel])) for channel in range(3)]
                                pixel_error = max(deltas)
                                candidate_max_error = max(candidate_max_error, pixel_error)
                                candidate_total_error += sum(deltas)
                                if pixel_error <= 2:
                                    candidate_matches += 1
                        if (candidate_matches > best_matches
                                or (candidate_matches == best_matches and candidate_total_error < best_total_error)):
                            best_matches = candidate_matches
                            best_max_error = candidate_max_error
                            best_total_error = candidate_total_error
                matches = best_matches
                mean_error = float(best_total_error) / 48.0
                passed = matches >= 14 and unique_colors >= 4
                result = {
                    "passed": passed,
                    "matches": matches,
                    "unique_colors": unique_colors,
                    "cycle": cycle,
                    "mode": visual_mode,
                    "max_channel_error": best_max_error,
                    "mean_channel_error": mean_error,
                    "tolerance": 2,
                }
            elif visual_mode == "different":
                passed = matches <= 8 and unique_colors >= 6
                result = {"passed": passed, "matches": matches, "unique_colors": unique_colors,
                          "cycle": cycle, "mode": visual_mode}
            else:
                passed = matches >= 12 and unique_colors >= 6
                result = {"passed": passed, "matches": matches, "unique_colors": unique_colors,
                          "cycle": cycle, "mode": visual_mode}
            if not result.get("passed"):
                result["expected_grid"] = expected
                result["observed_grid"] = observed
                result["view_size"] = [int(view.getWidth()), int(view.getHeight())]
                result["capture_size"] = [int(captured.getWidth()), int(captured.getHeight())]
        except Exception as error:
            result = {"passed": False, "error": str(error), "cycle": cycle}
        finally:
            if captured is not None:
                try:
                    captured.recycle()
                except Exception:
                    pass
        with self.lock:
            self.visual_result = result
        event.set()
        if result.get("passed"):
            if visual_mode == "reference":
                self.log("VISUAL", "TextureView output matched CPU reference: cycle=%d matches=%d/16 tolerance=%d/31 max_error=%d/31 mean_error=%.2f/31 unique_colors=%d." % (
                    cycle, result["matches"], result["tolerance"], result["max_channel_error"],
                    result["mean_channel_error"], result["unique_colors"],
                ))
            else:
                self.log("VISUAL", "TextureView updated; pixel pattern verified: cycle=%d mode=%s matches=%d/16 unique_colors=%d." % (
                    cycle, visual_mode, result["matches"], result["unique_colors"],
                ))
        else:
            self.log("VISUAL", "TextureView pixel verification failed: " + str(result))

    def _wait_visual_verification(self, cycle, timeout_seconds=3.0, visual_label="lifecycle", retry_count=0):
        with self.lock:
            expected = self.visual_expected
            visual_mode = self.visual_mode
        retries_used = 0
        while True:
            if not self.visual_event.wait(float(timeout_seconds)):
                with self.lock:
                    self.visual_armed = False
                    self.visual_expected = None
                detail = "TextureView did not report a new frame within %.1f seconds (retries=%d)." % (
                    float(timeout_seconds), retries_used,
                )
                self.report("FAIL", "VISUAL FAIL: %s cycle %d: %s" % (str(visual_label), int(cycle), detail))
                raise RuntimeError(detail)
            with self.lock:
                result = self.visual_result
                expected = self.visual_expected if self.visual_expected is not None else expected
                visual_mode = self.visual_mode
                self.visual_expected = None
            if result and result.get("passed"):
                break
            if retries_used < int(retry_count) and expected is not None:
                retries_used += 1
                self.report("INFO", "VISUAL RETRY: %s cycle %d received a non-matching TextureView update; issuing fresh frame %d/%d. Previous sample=%s" % (
                    str(visual_label), int(cycle), retries_used, int(retry_count), str(result),
                ))
                self._arm_visual_expected_grid(expected, cycle, visual_label, visual_mode)
                self._run_frame("visual-retry-%s-%d" % (str(visual_label).replace(" ", "-"), retries_used))
                continue
            detail = str(result) if result else "TextureView callback returned no verification result."
            self.report("FAIL", "VISUAL FAIL: %s cycle %d after %d redraw retries: %s" % (
                str(visual_label), int(cycle), retries_used, detail,
            ))
            raise RuntimeError("Visual verification failed for %s cycle %d: %s" % (
                str(visual_label), int(cycle), detail,
            ))
        if result.get("mode") == "reference":
            self.report("PASS", "VISUAL PASS: %s cycle %d; reference_matches=%d/16 tolerance=%d/31 max_error=%d/31 mean_error=%.2f/31 retries=%d" % (
                str(visual_label), int(cycle), result["matches"], result["tolerance"],
                result["max_channel_error"], result["mean_channel_error"], retries_used,
            ))
        else:
            self.report("PASS", "VISUAL PASS: %s cycle %d; pixel_matches=%d/16 unique_colors=%d retries=%d" % (
                str(visual_label), int(cycle), result["matches"], result["unique_colors"], retries_used,
            ))

    def request_effects_stress(self):
        with self.lock:
            if self.egl_recovery_queued or self.egl_recovery_active:
                self.log("EGL_RECOVERY", "request_effects_stress: request ignored while EGL Recovery Stress is queued/running.")
                return
            if self.soak_stress_queued or self.soak_stress_active or self.lifecycle_soak_queued or self.lifecycle_soak_active:
                self.log("SOAK", "request_effects_stress: request ignored while Combined Soak Stress is queued/running.")
                return
            if self.multiconsumer_stress_queued or self.multiconsumer_stress_active:
                self.log("INTEGRATION", "request_effects_stress: request ignored while Multi-consumer Integration Stress is queued/running.")
                return
            if self.closed:
                self.log("EFFECTS", "Effects Stress request ignored: run is closing.")
                return
            if not self.ready or self.session_id <= 0 or self.renderer_id <= 0 or self.texture_id <= 0:
                self.log("EFFECTS", "Effects Stress unavailable: complete the initial Smoke first.")
                self.set_status("Сначала дождись завершения Smoke")
                return
            required = ("create_render_target", "execute_effects", "frame_begin",
                        "draw_texture_tint", "frame_end", "delete_texture")
            missing = [name for name in required if name not in self.api]
            if missing:
                self.log("EFFECTS", "Effects Stress unavailable; Engine API methods missing: " + ", ".join(missing))
                self.set_status("Effects API недоступен: " + ", ".join(missing))
                return
            if (self.texture_stress_queued or self.texture_stress_active
                    or self.lifecycle_stress_queued or self.lifecycle_stress_active
                    or self.surface_texture_stress_queued or self.surface_texture_stress_active
                    or self.effects_stress_queued or self.effects_stress_active
                    or self.soak_stress_queued or self.soak_stress_active or self.lifecycle_soak_queued or self.lifecycle_soak_active):
                self.log("EFFECTS", "Effects Stress ignored: another stress suite is queued/running.")
                return
            self.effects_stress_queued = True
            self.ops.put((self._run_effects_stress, ()))

    def _effect_java_arrays(self, pass_types, parameters):
        Array = _J("java.lang.reflect.Array")
        int_values = Array.newInstance(Integer.TYPE, len(pass_types))
        float_values = Array.newInstance(Float.TYPE, len(parameters))
        for index, value in enumerate(pass_types):
            Array.setInt(int_values, int(index), int(value))
        for index, value in enumerate(parameters):
            Array.setFloat(float_values, int(index), float(value))
        return int_values, float_values

    def _present_effect_target(self, target_id, cycle, profile_name, expected_grid):
        renderer = Integer(self.renderer_id)
        self._arm_visual_reference_verification(
            expected_grid, cycle,
            visual_label="Effects " + str(profile_name),
        )
        begun = bool(self._future(
            "frame_begin", renderer,
            Float(0.035), Float(0.045), Float(0.065), Float(1.0),
        ))
        if not begun:
            with self.lock:
                self.visual_armed = False
                self.visual_expected = None
            raise RuntimeError("Effects presentation frame_begin failed: " + self._native_error())
        drawn = False
        draw_error = None
        try:
            drawn = bool(self._future(
                "draw_texture_tint", renderer, Long(target_id),
                Float(0.0), Float(0.0), Float(1.0), Float(1.0),
                Float(0.0), Float(1.0),
                Float(1.0), Float(1.0), Float(1.0), Float(1.0),
            ))
            if not drawn:
                draw_error = self._native_error()
        finally:
            presented = bool(self._future("frame_end", renderer))
        if not drawn:
            raise RuntimeError("Effects output draw failed for %s: %s" % (str(profile_name), str(draw_error)))
        if not presented:
            raise RuntimeError("Effects output frame_end failed for %s: %s" % (str(profile_name), self._native_error()))
        self._wait_visual_verification(cycle, visual_label="Effects " + str(profile_name))

    def _run_effects_stress(self):
        with self.lock:
            self.effects_stress_queued = False
            if self.closed:
                return
            self.effects_stress_active = True
        if "Effects Stress" not in self.suites_run:
            self.suites_run.append("Effects Stress")
        renderer_id = self.renderer_id
        output_target = 0
        chains_completed = 0
        passes_completed = 0
        primary_error = None
        self.log("STAGE", "Effects Stress started: cycles=%d profiles=%d max_passes=8" % (
            _EFFECTS_STRESS_CYCLES, len(_EFFECTS_STRESS_PROFILES),
        ))
        self.set_status("Effects Stress · цепочки 1–8 проходов")
        try:
            output_target = int(self._future(
                "create_render_target", Integer(renderer_id), Integer(128), Integer(128),
            ))
            if output_target <= 0:
                raise RuntimeError("Effects output Render Target creation failed: " + self._native_error())
            if self.soak_stress_active:
                self.soak_render_targets_created += 1
            self.report("PASS", "Effects output Render Target created -> handle %d (128x128)" % output_target)
            # Build each independent CPU oracle only when its profile is first
            # reached. The cached 4x4 grid is reused by the second stress cycle.
            expected_grids = {}
            for cycle in range(1, _EFFECTS_STRESS_CYCLES + 1):
                if self.closed:
                    raise RuntimeError("Effects Stress cancelled by window close")
                for profile_name, pass_types, parameters, _visual_mode in _EFFECTS_STRESS_PROFILES:
                    if self.closed:
                        raise RuntimeError("Effects Stress cancelled by window close")
                    expected_grid = expected_grids.get(profile_name)
                    if expected_grid is None:
                        self.set_status("Effects Stress · подготовка " + str(profile_name))
                        reference_started = time.time()
                        self.log("REFERENCE", "CPU oracle started for %s; lazy preparation; cooperative row yields enabled." % str(profile_name))
                        expected_grid = self._effects_reference_grid(pass_types, parameters)
                        expected_grids[profile_name] = expected_grid
                        self.log("REFERENCE", "CPU oracle generated for %s in %.2f ms: 4x4 samples from uploaded Bitmap and Engine pass parameters." % (
                            str(profile_name), (time.time() - reference_started) * 1000.0,
                        ))
                    int_array, float_array = self._effect_java_arrays(pass_types, parameters)
                    executed = bool(self._future(
                        "execute_effects",
                        Integer(renderer_id), Long(self.texture_id), Long(output_target),
                        int_array, float_array,
                    ))
                    if not executed:
                        raise RuntimeError("Effects chain %s (%d passes) failed: %s" % (
                            str(profile_name), len(pass_types), self._native_error(),
                        ))
                    passes_completed += len(pass_types)
                    if self.soak_stress_active:
                        self.soak_effect_passes += len(pass_types)
                    self._present_effect_target(output_target, cycle, profile_name, expected_grid)
                    chains_completed += 1
                    if self.soak_stress_active:
                        self.soak_effect_chains += 1
                    self.report("PASS", "Effects chain %s completed; cycle=%d/%d passes=%d output_target=%d" % (
                        str(profile_name), cycle, _EFFECTS_STRESS_CYCLES,
                        len(pass_types), output_target,
                    ))
            self.report("PASS", "Effects Stress completed: chains=%d passes=%d output_target_reused=1" % (
                chains_completed, passes_completed,
            ))
            self.set_status("Effects Stress завершён · цепочки 1–8 проходов")
        except Exception as error:
            primary_error = error
            self.report("FAIL", "Effects Stress failed: " + str(error))
            self.set_status("Effects Stress: ошибка — " + str(error))
        finally:
            if output_target > 0:
                try:
                    deleted = bool(self._future(
                        "delete_texture", Integer(renderer_id), Long(output_target),
                    ))
                    if not deleted:
                        raise RuntimeError("delete_texture returned false for Effects output target %d: %s" % (
                            output_target, self._native_error(),
                        ))
                    if self.soak_stress_active:
                        self.soak_render_targets_deleted += 1
                    self.report("PASS", "Effects output Render Target deleted -> handle %d" % output_target)
                except Exception as cleanup_error:
                    self.report("FAIL", "Effects Render Target cleanup failed: " + str(cleanup_error))
                    if primary_error is None:
                        primary_error = cleanup_error
            with self.lock:
                self.effects_stress_active = False
        if primary_error is not None:
            raise primary_error

    def request_multiconsumer_stress(self):
        with self.lock:
            if self.egl_recovery_queued or self.egl_recovery_active:
                self.log("EGL_RECOVERY", "request_multiconsumer_stress: request ignored while EGL Recovery Stress is queued/running.")
                return
            if self.closed:
                self.log("INTEGRATION", "Multi-consumer request ignored: run is closing.")
                return
            if not self.ready or self.session_id <= 0 or self.renderer_id <= 0:
                self.log("INTEGRATION", "Multi-consumer Stress unavailable: complete the initial Smoke first.")
                self.set_status("Сначала дождись завершения Smoke")
                return
            if (self.soak_stress_queued or self.soak_stress_active or self.lifecycle_soak_queued or self.lifecycle_soak_active
                    or self.multiconsumer_stress_queued or self.multiconsumer_stress_active
                    or self.texture_stress_queued or self.texture_stress_active
                    or self.lifecycle_stress_queued or self.lifecycle_stress_active
                    or self.surface_texture_stress_queued or self.surface_texture_stress_active
                    or self.effects_stress_queued or self.effects_stress_active):
                self.log("INTEGRATION", "Multi-consumer Stress ignored: another suite is queued/running.")
                return
            self.multiconsumer_stress_queued = True
            self.ops.put((self._run_multiconsumer_stress, ()))

    def _run_multiconsumer_stress(self):
        with self.lock:
            self.multiconsumer_stress_queued = False
            if self.closed:
                return
            self.multiconsumer_stress_active = True
        if "Multi-consumer Integration Stress" not in self.suites_run:
            self.suites_run.append("Multi-consumer Integration Stress")
        self.log("STAGE", "Multi-consumer Integration Stress started: existing consumer coexistence; bounded Texture + Effects workload.")
        self.log("INTEGRATION", "Keep ChatLiveWallpapers enabled with an active wallpaper. Keep Shader Lab active too if available. Do not unload or reload any plugin during this run.")
        self.report("MANUAL", "Precondition: ChatLiveWallpapers must remain active with a wallpaper assigned; Shader Lab is optional.")
        self.set_status("Multi-consumer · проверка совместной работы плагинов")
        primary_error = None
        try:
            if not self.plugin.engine_is_current(self.runtime):
                raise RuntimeError("Engine Runtime API instance changed before integration workload.")
            self.report("PASS", "StressTest resolved the currently active ChatWallEngine Runtime API instance.")
            self._run_texture_stress()
            if self.closed:
                raise RuntimeError("Multi-consumer Stress cancelled after Texture workload.")
            if not self.plugin.engine_is_current(self.runtime):
                raise RuntimeError("Engine Runtime API instance changed after Texture workload.")
            self._run_effects_stress()
            if self.closed:
                raise RuntimeError("Multi-consumer Stress cancelled after Effects workload.")
            if not self.plugin.engine_is_current(self.runtime):
                raise RuntimeError("Engine Runtime API instance changed after Effects workload.")
            self.report("PASS", "StressTest-owned renderer/session remained usable through the bounded Texture + Effects workload; Engine API identity remained stable.")
            self.report("MANUAL", "After closing this diagnostic window, confirm ChatLiveWallpapers wallpaper playback and any active Shader Lab preview continue normally. External renderer handles are not exposed by the public API and were not introspected.")
            self.set_status("Multi-consumer workload завершён · нужна ручная проверка внешних плагинов")
            self.log("STAGE", "Multi-consumer Integration Stress workload completed; external consumer continuity remains a manual device assertion.")
        except Exception as error:
            primary_error = error
            self.report("FAIL", "Multi-consumer Integration Stress failed: " + str(error))
            self.set_status("Multi-consumer Stress: ошибка — " + str(error))
        finally:
            with self.lock:
                self.multiconsumer_stress_active = False
        if primary_error is not None:
            raise primary_error


    def _soak_heap_sample(self):
        try:
            Runtime = _J("java.lang.Runtime")
            runtime = Runtime.getRuntime()
            total = int(runtime.totalMemory())
            free = int(runtime.freeMemory())
            maximum = int(runtime.maxMemory())
            sample = {
                "used": max(0, total - free),
                "total": total,
                "max": maximum,
            }
            self.soak_heap_samples.append(sample)
            return sample
        except Exception as error:
            self.log("METRIC", "Java heap sample unavailable: " + str(error))
            return None

    def _soak_latency_summary(self):
        values = [sample[1] for sample in self.soak_latency_samples]
        if not values:
            return None
        ordered = sorted(values)
        p95_index = max(0, int(math.ceil(len(ordered) * 0.95)) - 1)
        return {
            "count": len(ordered),
            "min": ordered[0],
            "avg": sum(ordered) / float(len(ordered)),
            "p95": ordered[p95_index],
            "max": ordered[-1],
        }

    def request_soak_stress(self):
        with self.lock:
            if self.egl_recovery_queued or self.egl_recovery_active:
                self.log("EGL_RECOVERY", "request_soak_stress: request ignored while EGL Recovery Stress is queued/running.")
                return
            if self.closed:
                self.log("SOAK", "Soak Stress request ignored: run is closing.")
                return
            if not self.ready or self.session_id <= 0 or self.renderer_id <= 0 or self.texture_id <= 0:
                self.log("SOAK", "Soak Stress unavailable: complete the initial Smoke first.")
                self.set_status("Сначала дождись завершения Smoke")
                return
            required = ("create_render_target", "execute_effects", "frame_begin",
                        "draw_texture_tint", "frame_end", "delete_texture")
            missing = [name for name in required if name not in self.api]
            if missing:
                self.log("SOAK", "Soak Stress unavailable; Engine API methods missing: " + ", ".join(missing))
                self.set_status("Effects API недоступен: " + ", ".join(missing))
                return
            if (self.soak_stress_queued or self.soak_stress_active or self.lifecycle_soak_queued or self.lifecycle_soak_active
                    or self.multiconsumer_stress_queued or self.multiconsumer_stress_active
                    or self.texture_stress_queued or self.texture_stress_active
                    or self.lifecycle_stress_queued or self.lifecycle_stress_active
                    or self.surface_texture_stress_queued or self.surface_texture_stress_active
                    or self.effects_stress_queued or self.effects_stress_active):
                self.log("SOAK", "Soak Stress ignored: another stress suite is queued/running.")
                return
            self.soak_stress_queued = True
            self.ops.put((self._run_soak_stress, ()))

    def _run_soak_stress(self):
        with self.lock:
            self.soak_stress_queued = False
            if self.closed:
                return
            self.soak_stress_active = True
            self.soak_started_at = time.time()
            self.soak_failures = 0
        if "Combined Soak Stress" not in self.suites_run:
            self.suites_run.append("Combined Soak Stress")
        self.soak_latency_samples = []
        self.soak_heap_samples = []
        self.soak_texture_created = 0
        self.soak_texture_uploads = 0
        self.soak_texture_draws = 0
        self.soak_texture_deleted = 0
        self.soak_render_targets_created = 0
        self.soak_render_targets_deleted = 0
        self.soak_effect_chains = 0
        self.soak_effect_passes = 0
        started = time.time()
        baseline = (self.renderer_id, self.session_id, self.texture_id)
        primary_error = None
        self.log("STAGE", "Combined Soak Stress started: rounds=%d interval=%.1fs hard_limit=%ds." % (
            _SOAK_ROUNDS, _SOAK_INTERVAL_SECONDS, _SOAK_MAX_DURATION_SECONDS,
        ))
        self.report("MANUAL", "Soak workload admission is bounded by %d rounds and a %d-second limit; cleanup operations may finish afterward. Close the window to cancel." % (
            _SOAK_ROUNDS, _SOAK_MAX_DURATION_SECONDS,
        ))
        self.report("MANUAL", "Memory metrics are Java heap only. Native/GPU memory and Engine-global resource counters are not exposed by the current public Runtime API.")
        self.set_status("Soak Stress · 4 ограниченных раунда")
        first_heap = self._soak_heap_sample()
        try:
            if not self.plugin.engine_is_current(self.runtime):
                raise RuntimeError("Engine Runtime API instance changed before Soak Stress.")
            self.report("PASS", "Soak baseline captured: renderer=%d session=%d persistent_texture=%d." % baseline)
            for round_index in range(1, _SOAK_ROUNDS + 1):
                if self.closed:
                    raise RuntimeError("Soak Stress cancelled by diagnostic window close.")
                elapsed = time.time() - started
                if elapsed >= _SOAK_MAX_DURATION_SECONDS:
                    raise RuntimeError("Soak Stress reached its %d-second hard duration limit." % _SOAK_MAX_DURATION_SECONDS)
                if not self.plugin.engine_is_current(self.runtime):
                    raise RuntimeError("Engine Runtime API instance changed before soak round %d." % round_index)
                self.set_status("Soak Stress · раунд %d/%d" % (round_index, _SOAK_ROUNDS))
                self.report("PASS", "Soak round %d/%d started; elapsed=%.1fs." % (
                    round_index, _SOAK_ROUNDS, elapsed,
                ))
                self._run_texture_stress()
                if self.closed:
                    raise RuntimeError("Soak Stress cancelled after Texture workload in round %d." % round_index)
                self._run_effects_stress()
                if self.closed:
                    raise RuntimeError("Soak Stress cancelled after Effects workload in round %d." % round_index)
                self._run_frame("soak-checkpoint-%d" % round_index)
                current = (self.renderer_id, self.session_id, self.texture_id)
                if current != baseline:
                    raise RuntimeError("Persistent renderer/session/texture identity changed in soak round %d: %s != %s." % (
                        round_index, str(current), str(baseline),
                    ))
                if not self.plugin.engine_is_current(self.runtime):
                    raise RuntimeError("Engine Runtime API instance changed after soak round %d." % round_index)
                heap = self._soak_heap_sample()
                heap_text = "unavailable"
                if heap is not None:
                    heap_text = "%.2f MiB used" % (heap["used"] / 1048576.0)
                self.report("PASS", "Soak round %d/%d completed; persistent handles stable; Java heap=%s." % (
                    round_index, _SOAK_ROUNDS, heap_text,
                ))
                if round_index < _SOAK_ROUNDS:
                    if self.closed:
                        raise RuntimeError("Soak Stress cancelled before inter-round cooldown.")
                    time.sleep(_SOAK_INTERVAL_SECONDS)
            duration = time.time() - started
            if duration > _SOAK_MAX_DURATION_SECONDS:
                raise RuntimeError("Soak Stress exceeded the hard duration limit (%.1fs)." % duration)
            if self.soak_texture_created != self.soak_texture_deleted:
                raise RuntimeError("Soak texture ownership ledger did not return to zero: created=%d deleted=%d." % (
                    self.soak_texture_created, self.soak_texture_deleted,
                ))
            if self.soak_render_targets_created != self.soak_render_targets_deleted:
                raise RuntimeError("Soak Render Target ownership ledger did not return to zero: created=%d deleted=%d." % (
                    self.soak_render_targets_created, self.soak_render_targets_deleted,
                ))
            if (self.renderer_id, self.session_id, self.texture_id) != baseline:
                raise RuntimeError("Persistent diagnostic handles changed before Soak completion.")
            summary = self._soak_latency_summary()
            if summary is None:
                raise RuntimeError("Soak Stress collected no Engine Future latency samples.")
            self.report("PASS", "Soak transient-resource baseline PASS: textures=%d/%d created/deleted; Render Targets=%d/%d created/deleted." % (
                self.soak_texture_created, self.soak_texture_deleted,
                self.soak_render_targets_created, self.soak_render_targets_deleted,
            ))
            self.report("PASS", "Soak workload totals: uploads=%d texture_draws=%d effects_chains=%d effects_passes=%d API_Futures=%d failures=%d." % (
                self.soak_texture_uploads, self.soak_texture_draws,
                self.soak_effect_chains, self.soak_effect_passes, summary["count"], self.soak_failures,
            ))
            self.report("PASS", "Engine API/Future wall-time ms (not pure GPU time): min=%.2f avg=%.2f p95=%.2f max=%.2f." % (
                summary["min"], summary["avg"], summary["p95"], summary["max"],
            ))
            if first_heap is not None and self.soak_heap_samples:
                last_heap = self.soak_heap_samples[-1]
                peak_used = max(sample["used"] for sample in self.soak_heap_samples)
                self.report("PASS", "Java heap observations MiB: start=%.2f peak=%.2f end=%.2f delta=%.2f; max_heap=%.2f." % (
                    first_heap["used"] / 1048576.0,
                    peak_used / 1048576.0,
                    last_heap["used"] / 1048576.0,
                    (last_heap["used"] - first_heap["used"]) / 1048576.0,
                    last_heap["max"] / 1048576.0,
                ))
            else:
                self.report("MANUAL", "Java heap observations unavailable on this runtime.")
            self.report("MANUAL", "Engine-global/native/GPU resource baseline is unavailable; the PASS above covers only StressTest-owned transient handle accounting.")
            self.report("PASS", "Combined Soak Stress completed in %.1fs; persistent renderer/session/texture identity remained stable." % duration)
            self.set_status("Soak Stress завершён · ресурсный учёт и стабильность PASS")
            self.log("STAGE", "Combined Soak Stress completed; all transient test-owned handles were released.")
        except Exception as error:
            primary_error = error
            self.soak_failures += 1
            self.report("FAIL", "Combined Soak Stress failed (failures=%d): %s" % (self.soak_failures, str(error)))
            self.set_status("Soak Stress: ошибка — " + str(error))
        finally:
            with self.lock:
                self.soak_stress_active = False
        if primary_error is not None:
            raise primary_error

    def request_texture_stress(self):
        with self.lock:
            if self.egl_recovery_queued or self.egl_recovery_active:
                self.log("EGL_RECOVERY", "request_texture_stress: request ignored while EGL Recovery Stress is queued/running.")
                return
            if self.soak_stress_queued or self.soak_stress_active or self.lifecycle_soak_queued or self.lifecycle_soak_active:
                self.log("SOAK", "request_texture_stress: request ignored while Combined Soak Stress is queued/running.")
                return
            if self.multiconsumer_stress_queued or self.multiconsumer_stress_active:
                self.log("INTEGRATION", "request_texture_stress: request ignored while Multi-consumer Integration Stress is queued/running.")
                return
            if self.closed:
                self.log("TEXTURE", "Texture Stress request ignored: run is closing.")
                return
            if not self.ready or self.session_id <= 0 or self.renderer_id <= 0:
                self.log("TEXTURE", "Texture Stress unavailable: complete the initial Smoke first.")
                self.set_status("Сначала дождись завершения Smoke")
                return
            if self.texture_stress_queued or self.texture_stress_active:
                self.log("TEXTURE", "Texture Stress request ignored: suite is already queued/running.")
                return
            if (self.lifecycle_stress_queued or self.lifecycle_stress_active
                    or self.surface_texture_stress_queued or self.surface_texture_stress_active
                    or self.effects_stress_queued or self.effects_stress_active
                    or self.soak_stress_queued or self.soak_stress_active or self.lifecycle_soak_queued or self.lifecycle_soak_active):
                self.log("TEXTURE", "Texture Stress request ignored: another stress suite is active.")
                return
            self.texture_stress_queued = True
            self.ops.put((self._run_texture_stress, ()))

    def request_lifecycle_stress(self):
        with self.lock:
            if self.egl_recovery_queued or self.egl_recovery_active:
                self.log("EGL_RECOVERY", "request_lifecycle_stress: request ignored while EGL Recovery Stress is queued/running.")
                return
            if self.soak_stress_queued or self.soak_stress_active or self.lifecycle_soak_queued or self.lifecycle_soak_active:
                self.log("SOAK", "request_lifecycle_stress: request ignored while Combined Soak Stress is queued/running.")
                return
            if self.multiconsumer_stress_queued or self.multiconsumer_stress_active:
                self.log("INTEGRATION", "request_lifecycle_stress: request ignored while Multi-consumer Integration Stress is queued/running.")
                return
            if self.closed:
                self.log("LIFECYCLE", "Lifecycle Stress request ignored: run is closing.")
                return
            if not self.ready or self.session_id <= 0 or self.renderer_id <= 0:
                self.log("LIFECYCLE", "Lifecycle Stress unavailable: complete the initial Smoke first.")
                self.set_status("Сначала дождись завершения Smoke")
                return
            if self.texture_stress_queued or self.texture_stress_active:
                self.log("LIFECYCLE", "Lifecycle Stress request ignored: Texture Stress is active.")
                return
            if (self.lifecycle_stress_queued or self.lifecycle_stress_active
                    or self.surface_texture_stress_queued or self.surface_texture_stress_active
                    or self.effects_stress_queued or self.effects_stress_active
                    or self.soak_stress_queued or self.soak_stress_active or self.lifecycle_soak_queued or self.lifecycle_soak_active):
                self.log("LIFECYCLE", "Lifecycle Stress request ignored: another stress suite is queued/running.")
                return
            if self.surface_texture is None:
                self.log("LIFECYCLE", "Lifecycle Stress unavailable: TextureView SurfaceTexture is absent.")
                self.set_status("SurfaceTexture недоступна")
                return
            self.lifecycle_stress_queued = True
            self.ops.put((self._run_lifecycle_stress, ()))

    def _run_lifecycle_stress(self):
        with self.lock:
            self.lifecycle_stress_queued = False
            if self.closed:
                return
            self.lifecycle_stress_active = True
            surface_texture = self.surface_texture
        if "Lifecycle Stress" not in self.suites_run:
            self.suites_run.append("Lifecycle Stress")
        if surface_texture is None:
            self.lifecycle_stress_active = False
            raise RuntimeError("Lifecycle Stress cancelled: SurfaceTexture is unavailable.")
        completed_rebinds = 0
        completed_renderer_restarts = 0
        self.log(
            "STAGE",
            "Lifecycle Stress started: surface_rebind_cycles=%d; renderer_recreate_cycles=%d"
            % (_LIFECYCLE_STRESS_CYCLES, _LIFECYCLE_RENDERER_CYCLES),
        )
        self.set_status("Lifecycle Stress · Surface и Renderer")
        try:
            # Phase 1: retain the renderer while repeatedly detaching and reattaching
            # the diagnostic Surface. This remains distinct from TextureView replacement.
            for cycle in range(1, _LIFECYCLE_STRESS_CYCLES + 1):
                with self.lock:
                    if self.closed or self.surface_texture is None:
                        raise RuntimeError("Lifecycle Stress interrupted: TextureView SurfaceTexture was destroyed.")
                    surface_texture = self.surface_texture
                renderer = self.renderer_id
                if renderer <= 0 or self.session_id <= 0:
                    raise RuntimeError("Lifecycle Stress lost its renderer/session before Surface rebind cycle %d." % cycle)
                self.log("LIFECYCLE", "Surface rebind cycle %d/%d: detaching session %d" % (
                    cycle, _LIFECYCLE_STRESS_CYCLES, self.session_id,
                ))
                self._detach_surface_worker()
                if self.session_id != 0 or self.surface is not None or self.texture_id != 0:
                    raise RuntimeError("Lifecycle Stress detach invariant failed after Surface cycle %d." % cycle)
                self.report("PASS", "Surface cycle %d detached; renderer %d retained" % (cycle, renderer))
                with self.lock:
                    if self.closed or self.surface_texture is None:
                        raise RuntimeError("Lifecycle Stress interrupted before Surface reattach.")
                    surface_texture = self.surface_texture
                self._attach_and_smoke(
                    surface_texture, int(self.texture_view.getWidth()),
                    int(self.texture_view.getHeight()), "lifecycle-rebind-%d" % cycle,
                    visual_cycle=cycle,
                )
                if self.renderer_id != renderer or self.session_id <= 0 or self.texture_id <= 0:
                    raise RuntimeError("Lifecycle Stress reattach invariant failed after Surface cycle %d." % cycle)
                completed_rebinds += 1
                self.report("PASS", "Surface cycle %d/%d reattached and rendered; renderer=%d session=%d" % (
                    cycle, _LIFECYCLE_STRESS_CYCLES, self.renderer_id, self.session_id,
                ))

            # Phase 2: fully destroy and recreate the run-owned renderer while
            # keeping the diagnostic TextureView/SurfaceTexture alive.
            for cycle in range(1, _LIFECYCLE_RENDERER_CYCLES + 1):
                with self.lock:
                    if self.closed or self.surface_texture is None:
                        raise RuntimeError("Lifecycle Stress interrupted before renderer recreation.")
                    surface_texture = self.surface_texture
                previous_renderer = self.renderer_id
                if previous_renderer <= 0 or self.session_id <= 0:
                    raise RuntimeError("Lifecycle Stress has no attached renderer before recreation cycle %d." % cycle)
                self.log("LIFECYCLE", "Renderer recreation cycle %d/%d: detach session %d; destroy renderer %d." % (
                    cycle, _LIFECYCLE_RENDERER_CYCLES, self.session_id, previous_renderer,
                ))
                self._detach_surface_worker()
                if self.session_id != 0 or self.surface is not None or self.texture_id != 0:
                    raise RuntimeError("Renderer recreation detach invariant failed at cycle %d." % cycle)
                self._invoke("destroy_renderer", Integer(previous_renderer))
                self.renderer_id = 0
                self.report("PASS", "renderer %d destroyed after confirmed Surface detach" % previous_renderer)

                if self.closed or not self.plugin.engine_is_current(self.runtime):
                    raise RuntimeError("Lifecycle Stress stopped: active Engine instance changed before renderer recreation.")
                recreated_renderer = int(self._invoke("create_renderer"))
                if recreated_renderer <= 0:
                    raise RuntimeError("Engine returned invalid renderer handle during recreation cycle %d." % cycle)
                self.renderer_id = recreated_renderer
                self.report("PASS", "renderer recreated: old=%d new=%d" % (
                    previous_renderer, recreated_renderer,
                ))
                self._attach_and_smoke(
                    surface_texture, int(self.texture_view.getWidth()),
                    int(self.texture_view.getHeight()), "lifecycle-renderer-recreate-%d" % cycle,
                    visual_cycle=cycle + _LIFECYCLE_STRESS_CYCLES,
                    visual_label="renderer recreation",
                )
                if self.renderer_id <= 0 or self.session_id <= 0 or self.texture_id <= 0:
                    raise RuntimeError("Renderer recreation attach invariant failed at cycle %d." % cycle)
                completed_renderer_restarts += 1
                self.report("PASS", "renderer recreation cycle %d/%d attached and rendered; renderer=%d session=%d" % (
                    cycle, _LIFECYCLE_RENDERER_CYCLES, self.renderer_id, self.session_id,
                ))

            self.report(
                "PASS",
                "Lifecycle Stress completed: surface_rebinds=%d renderer_recreations=%d"
                % (completed_rebinds, completed_renderer_restarts),
            )
            self.log("STAGE", "Lifecycle Stress completed; diagnostic Surface remains attached until close.")
            self.set_status("Lifecycle Stress завершён · Surface и Renderer проверены")
        except Exception as error:
            self.report("FAIL", "Lifecycle Stress failed: " + str(error))
            self.set_status("Lifecycle Stress: ошибка — " + str(error))
            raise
        finally:
            with self.lock:
                self.lifecycle_stress_active = False

    def _check_lifecycle_soak_deadline(self, stage):
        if self.closed:
            raise RuntimeError("Lifecycle Soak cancelled by window close before " + str(stage) + ".")
        elapsed = time.time() - self.lifecycle_soak_started_at
        remaining = _LIFECYCLE_SOAK_MAX_DURATION_SECONDS - elapsed
        if remaining <= _FUTURE_TIMEOUT_SECONDS:
            raise RuntimeError("Lifecycle Soak work deadline reached before %s; cleanup remains enabled." % str(stage))
        if not self.plugin.engine_is_current(self.runtime):
            raise RuntimeError("Lifecycle Soak stopped: active Engine Runtime API instance changed.")
        with self.lock:
            if self.surface_texture is None:
                raise RuntimeError("Lifecycle Soak interrupted: diagnostic SurfaceTexture was destroyed.")


    def _check_egl_context_recreate(self, stage):
        if self.closed:
            raise RuntimeError("EGL Context Recreate cancelled before " + str(stage) + ".")
        if time.time() - self.egl_context_recreate_started_at >= _EGL_CONTEXT_RECREATE_MAX_DURATION_SECONDS:
            raise RuntimeError("EGL Context Recreate reached its 90-second deadline before " + str(stage) + ".")
        if not self.plugin.engine_is_current(self.runtime):
            raise RuntimeError("EGL Context Recreate stopped: active Engine Runtime API instance changed.")
        with self.lock:
            if self.surface_texture is None:
                raise RuntimeError("EGL Context Recreate interrupted: diagnostic SurfaceTexture was destroyed.")

    def request_egl_context_recreate(self):
        with self.lock:
            if self.closed:
                return
            if not self.ready or self.renderer_id <= 0 or self.session_id <= 0:
                self.set_status("Сначала дождись завершения Smoke")
                return
            flags = (
                self.texture_stress_queued, self.texture_stress_active,
                self.lifecycle_stress_queued, self.lifecycle_stress_active,
                self.lifecycle_soak_queued, self.lifecycle_soak_active,
                self.surface_texture_stress_queued, self.surface_texture_stress_active,
                self.effects_stress_queued, self.effects_stress_active,
                self.multiconsumer_stress_queued, self.multiconsumer_stress_active,
                self.soak_stress_queued, self.soak_stress_active,
                self.egl_recovery_queued, self.egl_recovery_active,
                self.egl_context_recreate_queued, self.egl_context_recreate_active,
            )
            if any(flags):
                self.set_status("Сначала дождись завершения текущего теста")
                self.log("CONTEXT_RECREATE", "Request ignored: another diagnostic suite is queued/running.")
                return
            if self.surface_texture is None:
                self.set_status("SurfaceTexture недоступна")
                return
            now = time.time()
            if (self.egl_context_recreate_last_finished_at > 0.0
                    and now - self.egl_context_recreate_last_finished_at < 3.0):
                self.log("CONTEXT_RECREATE", "Request ignored: duplicate tap debounce (3-second post-run cooldown).")
                self.set_status("EGL Context Recreate уже завершён · подожди 3 секунды перед повторным запуском")
                return
            self.egl_context_recreate_queued = True
            self.ops.put((self._run_egl_context_recreate, ()))

    def _run_egl_context_recreate(self):
        with self.lock:
            self.egl_context_recreate_queued = False
            if self.closed:
                return
            self.egl_context_recreate_active = True
            self.egl_context_recreate_started_at = time.time()
            original_surface_texture = self.surface_texture
        if "EGL Context Recreate" not in self.suites_run:
            self.suites_run.append("EGL Context Recreate")
        completed = 0
        guard_completed = 0
        suite_status = "RUNNING"
        failure_message = ""
        self.report("INFO", "CONTEXT_RECREATE uses the real Android EGL driver path; no EGL_CONTEXT_LOST is injected or claimed.")
        self.report("MANUAL", "Keep this diagnostic window open. Each cycle destroys the old renderer and creates a fresh EGL session on the same live SurfaceTexture.")
        self.set_status("EGL CONTEXT RECREATE\n[.............] 0/%d" % _EGL_CONTEXT_RECREATE_CYCLES)
        try:
            self._check_egl_context_recreate("healthy-session recovery API guard")
            guard_completed = self._run_egl_recovery_api_guard(_EGL_RECOVERY_API_GUARD_ITERATIONS)
            for cycle in range(1, _EGL_CONTEXT_RECREATE_CYCLES + 1):
                self._check_egl_context_recreate("cycle %d" % cycle)
                if self.surface_texture is not original_surface_texture:
                    raise RuntimeError("Diagnostic SurfaceTexture changed during cycle %d." % cycle)
                previous_renderer = self.renderer_id
                previous_session = self.session_id
                if previous_renderer <= 0 or previous_session <= 0:
                    raise RuntimeError("Missing renderer/session before cycle %d." % cycle)
                self.set_status("EGL CONTEXT RECREATE\n[%s%s] %d/%d\nОтсоединение и уничтожение старого renderer" % (
                    "#" * (cycle - 1), "." * (_EGL_CONTEXT_RECREATE_CYCLES - cycle + 1),
                    cycle - 1, _EGL_CONTEXT_RECREATE_CYCLES,
                ))
                self.report("CONTEXT_RECREATE", "cycle %d/%d: detach session=%d renderer=%d" % (
                    cycle, _EGL_CONTEXT_RECREATE_CYCLES, previous_session, previous_renderer,
                ))
                self._detach_surface_worker()
                if self.session_id != 0 or self.surface is not None or self.texture_id != 0 or not self.surface_detach_confirmed:
                    raise RuntimeError("Old EGL session/resources not fully detached at cycle %d." % cycle)
                self._check_egl_context_recreate("destroy renderer %d" % cycle)
                self._invoke("destroy_renderer", Integer(previous_renderer))
                self.renderer_id = 0
                self.report("PASS", "CONTEXT_RECREATE cycle %d: renderer %d destroyed after confirmed detach." % (cycle, previous_renderer))
                self._check_egl_context_recreate("create renderer %d" % cycle)
                new_renderer = int(self._invoke("create_renderer"))
                if new_renderer <= 0:
                    raise RuntimeError("Engine returned invalid renderer at cycle %d." % cycle)
                self.renderer_id = new_renderer
                self.report("CONTEXT_RECREATE", "cycle %d: new renderer=%d; attaching same Android SurfaceTexture." % (cycle, new_renderer))
                self.set_status("EGL CONTEXT RECREATE\n[%s%s] %d/%d\nСоздание EGL context, upload и draw" % (
                    "#" * (cycle - 1), "." * (_EGL_CONTEXT_RECREATE_CYCLES - cycle + 1),
                    cycle - 1, _EGL_CONTEXT_RECREATE_CYCLES,
                ))
                self._attach_and_smoke(
                    original_surface_texture, int(self.texture_view.getWidth()),
                    int(self.texture_view.getHeight()), "egl-context-recreate-%d" % cycle,
                    visual_cycle=40 + cycle, visual_label="EGL context recreation",
                    visual_retry_count=2,
                )
                if self.renderer_id != new_renderer or self.session_id <= 0 or self.texture_id <= 0:
                    raise RuntimeError("New renderer/session/texture invariant failed at cycle %d." % cycle)
                if self.api.get("session_state") is not None:
                    state = self._read_egl_session_state()
                    if state != _EGL_SESSION_READY:
                        raise RuntimeError("New EGL session is not READY at cycle %d; state=%d." % (cycle, state))
                completed += 1
                self.report("PASS", "CONTEXT_RECREATE cycle %d/%d: renderer=%d session=%d texture=%d; calibration frame presented and visually verified." % (
                    cycle, _EGL_CONTEXT_RECREATE_CYCLES, self.renderer_id, self.session_id, self.texture_id,
                ))
                self.set_status("EGL CONTEXT RECREATE\n[%s] %d/%d · %d%%\nRenderer=%d · Session=%d\nКадр выведен и проверен" % (
                    "#" * cycle + "." * (_EGL_CONTEXT_RECREATE_CYCLES - cycle),
                    cycle, _EGL_CONTEXT_RECREATE_CYCLES, int(cycle * 100 / _EGL_CONTEXT_RECREATE_CYCLES),
                    self.renderer_id, self.session_id,
                ))
            self.report("PASS", "CONTEXT_RECREATE completed: %d/%d new renderer/EGL session cycles and visual checks passed." % (completed, _EGL_CONTEXT_RECREATE_CYCLES))
            self.report("INFO", "This validates normal EGL context destruction/recreation through the real Android driver; it does NOT simulate or validate recovery from EGL_CONTEXT_LOST.")
            suite_status = "PASS"
            self.set_status("EGL CONTEXT RECREATE завершён · %d/%d циклов PASS" % (completed, _EGL_CONTEXT_RECREATE_CYCLES))
        except Exception as error:
            failure_message = str(error)
            if self.closed:
                suite_status = "CANCELLED"
                self.report("CANCELLED", "EGL Context Recreate cancelled after %d/%d cycles: %s" % (completed, _EGL_CONTEXT_RECREATE_CYCLES, str(error)))
                self.set_status("EGL Context Recreate отменён · %d/%d" % (completed, _EGL_CONTEXT_RECREATE_CYCLES))
            else:
                suite_status = "FAIL"
                self.report("FAIL", "EGL Context Recreate failed after %d/%d cycles: %s" % (completed, _EGL_CONTEXT_RECREATE_CYCLES, str(error)))
                self.set_status("EGL Context Recreate: ошибка — " + str(error))
                raise
        finally:
            finished_at = time.time()
            self.egl_context_recreate_summaries.append({
                "suite_status": suite_status,
                "guard_completed": guard_completed,
                "guard_limit": _EGL_RECOVERY_API_GUARD_ITERATIONS,
                "cycles_completed": completed,
                "cycle_limit": _EGL_CONTEXT_RECREATE_CYCLES,
                "elapsed_seconds": max(0.0, finished_at - self.egl_context_recreate_started_at),
                "failure_message": failure_message,
            })
            with self.lock:
                self.egl_context_recreate_active = False
                self.egl_context_recreate_last_finished_at = finished_at

    def _run_egl_recovery_api_guard(self, iterations=_EGL_RECOVERY_API_GUARD_ITERATIONS):
        # Exercise the real Java Future/JNI state-read path repeatedly without
        # manufacturing a context-loss event. A healthy READY session must refuse
        # recovery and retain its renderer, session, texture and presented output.
        if self.api.get("session_state") is None or self.api.get("recover_surface") is None:
            self.report("UNSUPPORTED", "EGL_RECOVERY_API_GUARD skipped: session_state/recover_surface is unavailable.")
            return 0
        iterations = max(1, int(iterations))
        surface = self.surface
        if surface is None or not bool(surface.isValid()):
            raise RuntimeError("EGL_RECOVERY_API_GUARD requires the same live diagnostic Surface.")
        if self.bitmap is None or self.renderer_id <= 0 or self.session_id <= 0 or self.texture_id <= 0:
            raise RuntimeError("EGL_RECOVERY_API_GUARD requires the completed Smoke renderer/session/texture/Bitmap.")
        original_renderer = self.renderer_id
        original_session = self.session_id
        original_texture = self.texture_id
        completed = 0
        self.report("INFO", "Healthy-session recovery guard: %d repeated recover_surface calls; each must return 0 without changing ownership." % iterations)
        for iteration in range(1, iterations + 1):
            self._check_egl_context_recreate("healthy-session recovery guard %d/%d" % (iteration, iterations))
            if (self.surface is not surface or not bool(surface.isValid())
                    or self.renderer_id != original_renderer
                    or self.session_id != original_session
                    or self.texture_id != original_texture):
                raise RuntimeError("EGL_RECOVERY_API_GUARD ownership/Surface changed before iteration %d." % iteration)
            before_state = self._read_egl_session_state()
            if before_state != _EGL_SESSION_READY:
                raise RuntimeError("EGL_RECOVERY_API_GUARD expected READY before iteration %d; state=%d." % (iteration, before_state))
            self.report("INFO", "Guard iteration %d/%d: recover_surface on READY; expected result=0." % (iteration, iterations))
            recovered_session = int(self._future(
                "recover_surface", Integer(self.renderer_id), surface
            ))
            if recovered_session > 0:
                # Defensive ownership update: if the Engine unexpectedly replaces
                # a READY session, rebuild its GPU texture from the retained CPU
                # Bitmap before failing so normal cleanup still owns live resources.
                self.session_id = recovered_session
                self.surface_detach_confirmed = False
                self.texture_id = 0
                texture = int(self._future("create_texture", Integer(self.renderer_id)))
                if texture <= 0:
                    raise RuntimeError("Unexpected READY-session replacement; new texture creation failed.")
                self.texture_id = texture
                if not bool(self._future(
                        "upload_bitmap", Integer(self.renderer_id), Long(texture), self.bitmap)):
                    raise RuntimeError("Unexpected READY-session replacement; CPU Bitmap re-upload failed.")
                replacement_state = self._read_egl_session_state()
                if replacement_state != _EGL_SESSION_READY:
                    raise RuntimeError("Unexpected replacement session is not READY; state=%d." % replacement_state)
                self._arm_visual_verification(self.bitmap, 100 + iteration, "EGL recovery API guard")
                self._run_frame("egl-recovery-api-guard-unexpected-replacement")
                self._wait_visual_verification(100 + iteration, visual_label="EGL recovery API guard")
                raise RuntimeError("recover_surface unexpectedly replaced a healthy READY session; resources were rebuilt for safe cleanup.")
            if recovered_session != 0:
                raise RuntimeError("EGL_RECOVERY_API_GUARD expected recover_surface=0 for READY; got %d." % recovered_session)
            if (self.renderer_id != original_renderer or self.session_id != original_session
                    or self.texture_id != original_texture):
                raise RuntimeError("EGL_RECOVERY_API_GUARD changed renderer/session/texture ownership on READY.")
            if self.surface is not surface or not bool(surface.isValid()):
                raise RuntimeError("Diagnostic Surface changed or became invalid during guard iteration %d." % iteration)
            after_state = self._read_egl_session_state()
            if after_state != _EGL_SESSION_READY:
                raise RuntimeError("EGL_RECOVERY_API_GUARD changed session state after iteration %d; expected READY, got %d." % (iteration, after_state))
            self._arm_visual_verification(self.bitmap, 100 + iteration, "EGL recovery API guard")
            self._run_frame("egl-recovery-api-guard-%d" % iteration)
            self._wait_visual_verification(100 + iteration, visual_label="EGL recovery API guard")
            final_state = self._read_egl_session_state()
            if (final_state != _EGL_SESSION_READY or self.renderer_id != original_renderer
                    or self.session_id != original_session or self.texture_id != original_texture):
                raise RuntimeError("EGL_RECOVERY_API_GUARD post-frame invariant failed at iteration %d." % iteration)
            completed += 1
            self.report("PASS", "EGL_RECOVERY_API_GUARD iteration %d/%d: result=0; READY/session/renderer/texture unchanged; frame visually verified." % (iteration, iterations))
            self.set_status("EGL RECOVERY API GUARD\n[%s%s] %d/%d · %d%%\nREADY · кадр проверен" % (
                "#" * completed, "." * (iterations - completed),
                completed, iterations, int(completed * 100 / iterations),
            ))
        self.report("PASS", "EGL_RECOVERY_API_GUARD completed: %d/%d repeated READY-state calls and visual checks passed." % (completed, iterations))
        self.report("INFO", "Positive recovery from SESSION_SURFACE_LOST/SESSION_CONTEXT_LOST remains NOT_EXERCISED unless the real driver reports a terminal loss.")
        return completed

    def request_lifecycle_soak(self):
        self._queue_lifecycle_soak(False)

    def request_lifecycle_texture_soak(self):
        self._queue_lifecycle_soak(True)

    def _queue_lifecycle_soak(self, with_texture_stress):
        with self.lock:
            if self.egl_recovery_queued or self.egl_recovery_active:
                self.log("EGL_RECOVERY", "request_lifecycle_soak: request ignored while EGL Recovery Stress is queued/running.")
                return
            if self.closed:
                self.log("LIFECYCLE", "Lifecycle Soak request ignored: run is closing.")
                return
            if not self.ready or self.session_id <= 0 or self.renderer_id <= 0:
                self.log("LIFECYCLE", "Lifecycle Soak unavailable: complete the initial Smoke first.")
                self.set_status("Сначала дождись завершения Smoke")
                return
            if (self.texture_stress_queued or self.texture_stress_active
                    or self.lifecycle_stress_queued or self.lifecycle_stress_active
                    or self.lifecycle_soak_queued or self.lifecycle_soak_active
                    or self.surface_texture_stress_queued or self.surface_texture_stress_active
                    or self.effects_stress_queued or self.effects_stress_active
                    or self.multiconsumer_stress_queued or self.multiconsumer_stress_active
                    or self.soak_stress_queued or self.soak_stress_active):
                self.log("LIFECYCLE", "Lifecycle Soak ignored: another stress suite is queued/running.")
                return
            if self.surface_texture is None:
                self.log("LIFECYCLE", "Lifecycle Soak unavailable: SurfaceTexture is absent.")
                self.set_status("SurfaceTexture недоступна")
                return
            self.lifecycle_soak_queued = True
            self.ops.put((self._run_lifecycle_soak, (bool(with_texture_stress),)))

    def _run_lifecycle_soak(self, with_texture_stress=False):
        with self.lock:
            self.lifecycle_soak_queued = False
            if self.closed:
                return
            self.lifecycle_soak_active = True
            self.lifecycle_soak_started_at = time.time()
            self.lifecycle_soak_latency_samples = []
            surface_texture = self.surface_texture
        suite_name = "Lifecycle + Texture Soak" if with_texture_stress else "Lifecycle Soak"
        if suite_name not in self.suites_run:
            self.suites_run.append(suite_name)
        if surface_texture is None:
            self.lifecycle_soak_active = False
            raise RuntimeError("Lifecycle Soak cancelled: SurfaceTexture is unavailable.")

        completed_rebinds = 0
        completed_renderer_restarts = 0
        visual_checks = 0
        completed_rounds = 0
        suite_status = "PASS"
        failure_message = ""
        texture_totals = {"created": 0, "uploads": 0, "draws": 0, "deleted": 0}
        cleanup_errors_at_start = len(self.cleanup_errors)
        self.log(
            "STAGE",
            "Lifecycle Soak started: rounds=%d; surface_rebinds/round=1; renderer_recreations/round=1; texture_stress=%s; max_duration=%ds"
            % (_LIFECYCLE_SOAK_ROUNDS, "enabled" if with_texture_stress else "disabled", _LIFECYCLE_SOAK_MAX_DURATION_SECONDS),
        )
        self.set_status("Lifecycle + Texture Soak · 12 раундов" if with_texture_stress else "Lifecycle Soak · 12 раундов")
        try:
            for round_index in range(1, _LIFECYCLE_SOAK_ROUNDS + 1):
                self._check_lifecycle_soak_deadline("round %d" % round_index)
                with self.lock:
                    surface_texture = self.surface_texture
                if surface_texture is None:
                    raise RuntimeError("Lifecycle Soak SurfaceTexture disappeared at round %d." % round_index)

                # Phase A: detach and reattach the same diagnostic Surface while
                # retaining the renderer. This is not TextureView replacement.
                retained_renderer = self.renderer_id
                if retained_renderer <= 0 or self.session_id <= 0:
                    raise RuntimeError("Lifecycle Soak lost renderer/session before Surface rebind round %d." % round_index)
                self._detach_surface_worker()
                if self.session_id != 0 or self.surface is not None or self.texture_id != 0:
                    raise RuntimeError("Lifecycle Soak Surface detach invariant failed at round %d." % round_index)
                if self.renderer_id != retained_renderer:
                    raise RuntimeError("Lifecycle Soak unexpectedly replaced renderer during Surface rebind round %d." % round_index)
                self._check_lifecycle_soak_deadline("Surface reattach round %d" % round_index)
                self._attach_and_smoke(
                    surface_texture, int(self.texture_view.getWidth()),
                    int(self.texture_view.getHeight()),
                    "lifecycle-soak-rebind-%d" % round_index,
                    visual_cycle=round_index * 2 - 1,
                    visual_label="lifecycle soak rebind",
                    visual_retry_count=2,
                )
                if self.renderer_id != retained_renderer or self.session_id <= 0 or self.texture_id <= 0:
                    raise RuntimeError("Lifecycle Soak Surface rebind invariant failed at round %d." % round_index)
                completed_rebinds += 1
                visual_checks += 1
                if with_texture_stress:
                    self._check_lifecycle_soak_deadline("texture stress after Surface rebind round %d" % round_index)
                    stats = self._run_texture_stress(nested=True)
                    for key in texture_totals:
                        texture_totals[key] += stats[key]

                # Phase B: detach, destroy the renderer, create a fresh renderer,
                # and verify a new session plus a presented calibration frame.
                self._check_lifecycle_soak_deadline("renderer recreation round %d" % round_index)
                previous_renderer = self.renderer_id
                if previous_renderer <= 0 or self.session_id <= 0:
                    raise RuntimeError("Lifecycle Soak has no active renderer before recreation round %d." % round_index)
                self._detach_surface_worker()
                if self.session_id != 0 or self.surface is not None or self.texture_id != 0:
                    raise RuntimeError("Lifecycle Soak renderer detach invariant failed at round %d." % round_index)
                self._invoke("destroy_renderer", Integer(previous_renderer))
                self.renderer_id = 0
                self.report("PASS", "Lifecycle Soak round %d: renderer %d destroyed after confirmed Surface detach." % (
                    round_index, previous_renderer,
                ))
                self._check_lifecycle_soak_deadline("create renderer round %d" % round_index)
                recreated_renderer = int(self._invoke("create_renderer"))
                if recreated_renderer <= 0:
                    raise RuntimeError("Engine returned invalid renderer handle during Lifecycle Soak round %d." % round_index)
                self.renderer_id = recreated_renderer
                self._attach_and_smoke(
                    surface_texture, int(self.texture_view.getWidth()),
                    int(self.texture_view.getHeight()),
                    "lifecycle-soak-renderer-%d" % round_index,
                    visual_cycle=round_index * 2,
                    visual_label="lifecycle soak renderer recreation",
                    visual_retry_count=2,
                )
                if self.renderer_id <= 0 or self.session_id <= 0 or self.texture_id <= 0:
                    raise RuntimeError("Lifecycle Soak renderer recreation invariant failed at round %d." % round_index)
                completed_renderer_restarts += 1
                visual_checks += 1
                if with_texture_stress:
                    self._check_lifecycle_soak_deadline("texture stress after renderer recreation round %d" % round_index)
                    stats = self._run_texture_stress(nested=True)
                    for key in texture_totals:
                        texture_totals[key] += stats[key]

                if with_texture_stress and len(self.cleanup_errors) != cleanup_errors_at_start:
                    raise RuntimeError("Lifecycle Soak detected new resource cleanup errors: %s" % "; ".join(self.cleanup_errors[cleanup_errors_at_start:]))
                self.report("PASS", "Lifecycle Soak checkpoint %d/%d: surface_rebinds=%d renderer_recreations=%d renderer=%d session=%d texture=%d" % (
                    round_index, _LIFECYCLE_SOAK_ROUNDS, completed_rebinds,
                    completed_renderer_restarts, self.renderer_id, self.session_id, self.texture_id,
                ))
                completed_rounds = round_index
                if round_index < _LIFECYCLE_SOAK_ROUNDS:
                    if self.closed:
                        raise RuntimeError("Lifecycle Soak cancelled during inter-round cooldown.")
                    time.sleep(_LIFECYCLE_SOAK_INTERVAL_SECONDS)

            elapsed = time.time() - self.lifecycle_soak_started_at
            samples = sorted(self.lifecycle_soak_latency_samples)
            if samples:
                p95_index = max(0, int(math.ceil(len(samples) * 0.95)) - 1)
                self.report("INFO", "Lifecycle Soak Engine API/Future wall-time ms: samples=%d min=%.2f avg=%.2f p95=%.2f max=%.2f" % (
                    len(samples), samples[0], sum(samples) / float(len(samples)),
                    samples[p95_index], samples[-1],
                ))
            else:
                self.report("INFO", "Lifecycle Soak Engine API/Future wall-time: unavailable")
            self.report("PASS", "%s completed: rounds=%d/%d surface_rebinds=%d renderer_recreations=%d visual_checks=%d elapsed=%.2fs" % (
                suite_name,
                round_index, _LIFECYCLE_SOAK_ROUNDS, completed_rebinds,
                completed_renderer_restarts, visual_checks, elapsed,
            ))
            if with_texture_stress:
                if texture_totals["created"] != texture_totals["deleted"]:
                    raise RuntimeError("Lifecycle + Texture Soak transient texture ledger mismatch: created=%d deleted=%d." % (texture_totals["created"], texture_totals["deleted"]))
                if len(self.cleanup_errors) != cleanup_errors_at_start:
                    raise RuntimeError("Lifecycle + Texture Soak completed with resource cleanup errors.")
                self.report("PASS", "Lifecycle + Texture Soak texture ledger: created=%d uploads=%d draws=%d deleted=%d; transient ownership returned to zero." % (
                    texture_totals["created"], texture_totals["uploads"], texture_totals["draws"], texture_totals["deleted"],
                ))
                self.report("INFO", "Resource accounting covers StressTest-owned transient texture handles and detach cleanup; Engine-global/native/GPU counters are not exposed by the public Runtime API.")
            self.report("INFO", "EGL context-loss recovery is not exercised by this suite; Engine-global/native/GPU resource counters are unavailable through the public Runtime API.")
            self.set_status("Lifecycle + Texture Soak завершён · 12 раундов" if with_texture_stress else "Lifecycle Soak завершён · 12 раундов")
            self.log("STAGE", "Lifecycle Soak completed; diagnostic Surface remains attached until close.")
        except Exception as error:
            suite_status = "FAIL"
            failure_message = str(error)
            self.report("FAIL", suite_name + " failed: " + failure_message)
            self.set_status(suite_name + ": ошибка — " + failure_message)
            raise
        finally:
            self.lifecycle_soak_summaries.append({
                "suite": suite_name,
                "suite_status": suite_status,
                "texture_enabled": bool(with_texture_stress),
                "rounds_completed": completed_rounds,
                "round_limit": _LIFECYCLE_SOAK_ROUNDS,
                "surface_rebinds": completed_rebinds,
                "renderer_recreations": completed_renderer_restarts,
                "visual_checks": visual_checks,
                "textures_created": texture_totals["created"],
                "texture_uploads": texture_totals["uploads"],
                "texture_draws": texture_totals["draws"],
                "textures_deleted": texture_totals["deleted"],
                "texture_ledger_balanced": texture_totals["created"] == texture_totals["deleted"],
                "cleanup_errors": max(0, len(self.cleanup_errors) - cleanup_errors_at_start),
                "elapsed_seconds": max(0.0, time.time() - self.lifecycle_soak_started_at),
                "failure_message": failure_message,
            })
            with self.lock:
                self.lifecycle_soak_active = False


    def _read_egl_session_state(self):
        state = int(self._future("session_state", Integer(self.renderer_id)))
        self.log("EGL_RECOVERY", "Engine session state=%d" % state)
        return state

    def _recover_egl_session(self, recovery_index, state):
        if state == _EGL_SESSION_CONTEXT_LOST:
            loss_name = "context-lost"
        elif state == _EGL_SESSION_SURFACE_LOST:
            loss_name = "surface-lost"
        else:
            raise RuntimeError("Recovery requested for non-terminal Engine session state %d." % state)

        surface = self.surface
        if surface is None or not bool(surface.isValid()):
            raise RuntimeError(
                "Engine reported %s, but the diagnostic Android Surface is no longer valid; "
                "same-Surface recovery is not possible." % loss_name
            )
        if self.renderer_id <= 0 or self.session_id <= 0:
            raise RuntimeError("Cannot recover %s without the current renderer/session." % loss_name)
        if self.bitmap is None:
            raise RuntimeError("CPU calibration Bitmap is unavailable for GPU resource rebuild.")

        previous_session = self.session_id
        previous_texture = self.texture_id
        event = {
            "index": int(recovery_index),
            "loss": loss_name,
            "old_session": int(previous_session),
            "old_texture": int(previous_texture),
            "recover_result": None,
            "new_session": 0,
            "new_texture": 0,
            "stage": "discard-stale-texture",
            "status": "RUNNING",
            "upload": "NOT_STARTED",
            "ready_state": None,
            "visual": "NOT_STARTED",
            "visual_result": None,
            "failure": "",
            "cleanup": "PENDING",
            "cleanup_errors": [],
            "surface_detach_confirmed": False,
        }
        self.egl_recovery_events.append(event)

        # A stale texture belongs to the lost context; never delete it through that session.
        self.texture_id = 0
        self.ready = False
        self.report("INFO", "Recovery event %d: observed real Engine %s; renderer=%d old_session=%d stale_texture=%d Surface_valid=true." % (
            recovery_index, loss_name, self.renderer_id, previous_session, previous_texture,
        ))
        self.log("EGL_RECOVERY", "event=%d stage=discard-stale-texture result=discarded old_texture=%d" % (
            recovery_index, previous_texture,
        ))

        try:
            event["stage"] = "recover_surface"
            recovered_session = int(self._future(
                "recover_surface", Integer(self.renderer_id), surface
            ))
            event["recover_result"] = recovered_session
            event["new_session"] = recovered_session
            self.report("INFO", "Recovery event %d: recover_surface returned %d (old_session=%d)." % (
                recovery_index, recovered_session, previous_session,
            ))
            self.log("EGL_RECOVERY", "event=%d stage=recover_surface result=%d old_session=%d" % (
                recovery_index, recovered_session, previous_session,
            ))
            if recovered_session <= 0:
                post_failure_state = None
                try:
                    post_failure_state = self._read_egl_session_state()
                    event["ready_state"] = int(post_failure_state)
                except Exception as state_error:
                    self.log("CLEANUP_WARN", "Could not confirm session state after recover_surface failure: " + str(state_error))
                if post_failure_state == _EGL_SESSION_UNKNOWN:
                    self.session_id = 0
                    self.surface_detach_confirmed = True
                else:
                    self.log("CLEANUP_WARN", "recover_surface failed without confirmed detach; retaining Surface until cleanup can prove release.")
                raise RuntimeError("Engine recover_surface returned no replacement session for %s; post-failure state=%s." % (
                    loss_name, str(post_failure_state),
                ))

            self.session_id = recovered_session
            self.surface_detach_confirmed = False
            event["stage"] = "create_texture"
            texture = int(self._future("create_texture", Integer(self.renderer_id)))
            if texture <= 0:
                raise RuntimeError("GPU texture recreation failed after %s: %s" % (
                    loss_name, self._native_error(),
                ))
            self.texture_id = texture
            event["new_texture"] = texture
            self.report("INFO", "Recovery event %d: replacement session=%d; create_texture returned %d." % (
                recovery_index, recovered_session, texture,
            ))
            self.log("EGL_RECOVERY", "event=%d stage=create_texture result=%d session=%d" % (
                recovery_index, texture, recovered_session,
            ))

            event["stage"] = "upload_bitmap"
            uploaded = bool(self._future(
                "upload_bitmap", Integer(self.renderer_id), Long(texture), self.bitmap,
            ))
            event["upload"] = "PASS" if uploaded else "FAIL"
            self.report("INFO", "Recovery event %d: retained CPU Bitmap upload=%s (texture=%d)." % (
                recovery_index, event["upload"], texture,
            ))
            self.log("EGL_RECOVERY", "event=%d stage=upload_bitmap result=%s texture=%d" % (
                recovery_index, event["upload"], texture,
            ))
            if not uploaded:
                raise RuntimeError("CPU Bitmap re-upload failed after %s: %s" % (
                    loss_name, self._native_error(),
                ))

            event["stage"] = "verify_ready"
            recovered_state = self._read_egl_session_state()
            event["ready_state"] = int(recovered_state)
            self.report("INFO", "Recovery event %d: replacement session state=%d (expected READY=%d)." % (
                recovery_index, recovered_state, _EGL_SESSION_READY,
            ))
            self.log("EGL_RECOVERY", "event=%d stage=verify_ready state=%d expected=%d" % (
                recovery_index, recovered_state, _EGL_SESSION_READY,
            ))
            if recovered_state != _EGL_SESSION_READY:
                raise RuntimeError("Replacement session did not return to READY; state=%d." % recovered_state)

            self.ready = True
            event["stage"] = "render_frame"
            self._arm_visual_verification(
                self.bitmap, recovery_index, "EGL recovery",
            )
            self._run_frame("egl-recovery-%d" % recovery_index)
            self.report("INFO", "Recovery event %d: calibration frame submitted on replacement session=%d." % (
                recovery_index, recovered_session,
            ))

            event["stage"] = "visual_verification"
            self._wait_visual_verification(
                recovery_index, visual_label="EGL recovery",
            )
            with self.lock:
                visual_result = self.visual_result
            event["visual"] = "PASS"
            event["visual_result"] = dict(visual_result) if isinstance(visual_result, dict) else str(visual_result)
            event["stage"] = "complete"
            event["status"] = "PASS"
            self.report("PASS", "Recovery event %d: %s PASS; session %d -> %d; stale texture %d discarded; new texture %d uploaded; READY and visual verification PASS." % (
                recovery_index, loss_name, previous_session, recovered_session, previous_texture, texture,
            ))
            self.log("EGL_RECOVERY", "event=%d stage=visual_verification result=PASS details=%s" % (
                recovery_index, str(event["visual_result"]),
            ))
            return loss_name
        except Exception as error:
            event["status"] = "FAIL"
            event["failure"] = str(error)
            self.log("EGL_RECOVERY", "event=%d stage=%s result=FAIL error=%s" % (
                recovery_index, event["stage"], str(error),
            ))
            raise

    def request_egl_recovery_stress(self):
        self._queue_egl_recovery_stress(
            _EGL_RECOVERY_PROBES, _EGL_RECOVERY_MAX_DURATION_SECONDS, "standard",
        )

    def request_egl_recovery_extended_stress(self):
        self._queue_egl_recovery_stress(
            _EGL_RECOVERY_EXTENDED_PROBES,
            _EGL_RECOVERY_EXTENDED_MAX_DURATION_SECONDS,
            "extended",
        )

    def _queue_egl_recovery_stress(self, probes, max_duration, profile):
        with self.lock:
            if self.egl_recovery_queued or self.egl_recovery_active:
                self.log("EGL_RECOVERY", "EGL Recovery Stress ignored: suite is already queued/running.")
                return
            if self.closed:
                self.log("EGL_RECOVERY", "EGL Recovery Stress ignored: run is closing.")
                return
            if not self.ready or self.renderer_id <= 0 or self.session_id <= 0 or self.surface is None:
                self.log("EGL_RECOVERY", "EGL Recovery Stress unavailable: complete the initial Smoke first.")
                self.set_status("Сначала дождись завершения Smoke")
                return
            if self.api.get("session_state") is None or self.api.get("recover_surface") is None:
                self.report("UNSUPPORTED", "Installed ChatWallEngine Runtime API does not expose session_state/recover_surface; existing suites remain available.")
                self.set_status("EGL Recovery недоступен · обнови Engine")
                return
            if (self.texture_stress_queued or self.texture_stress_active
                    or self.lifecycle_stress_queued or self.lifecycle_stress_active
                    or self.lifecycle_soak_queued or self.lifecycle_soak_active
                    or self.surface_texture_stress_queued or self.surface_texture_stress_active
                    or self.effects_stress_queued or self.effects_stress_active
                    or self.multiconsumer_stress_queued or self.multiconsumer_stress_active
                    or self.soak_stress_queued or self.soak_stress_active):
                self.log("EGL_RECOVERY", "EGL Recovery Stress ignored: another stress suite is queued/running.")
                return
            if not bool(self.surface.isValid()):
                self.report("UNSUPPORTED", "Diagnostic Surface is invalid; EGL Recovery Stress requires a live Surface.")
                self.set_status("EGL Recovery недоступен · Surface невалидна")
                return
            self.egl_recovery_queued = True
            self.ops.put((self._run_egl_recovery_stress, (int(probes), int(max_duration), str(profile))))

    def _run_egl_recovery_stress(self, probe_limit=_EGL_RECOVERY_PROBES,
                                 duration_limit=_EGL_RECOVERY_MAX_DURATION_SECONDS,
                                 profile="standard"):
        probe_limit = max(1, int(probe_limit))
        duration_limit = max(1, int(duration_limit))
        profile_label = "EGL Loss Recovery Extended" if str(profile) == "extended" else "EGL Loss Recovery Stress"
        with self.lock:
            self.egl_recovery_queued = False
            if self.closed:
                return
            self.egl_recovery_active = True
            self.egl_recovery_started_at = time.time()

        if profile_label not in self.suites_run:
            self.suites_run.append(profile_label)
        self.log("STAGE", "%s started: probes=%d interval=%.1fs max_duration=%ds max_recoveries=%d" % (
            profile_label, probe_limit, _EGL_RECOVERY_INTERVAL_SECONDS,
            duration_limit, _EGL_RECOVERY_MAX_RECOVERIES,
        ))
        self.report("INFO", "Passive event-driven test: no synthetic EGL/GL context loss is injected. Only Engine-reported terminal session states count.")
        self.report("MANUAL", "Keep the diagnostic window open. A Surface detach/recreate alone is not counted as EGL_CONTEXT_LOST.")
        probes_completed = 0
        frames_presented = 0
        context_losses = 0
        surface_losses = 0
        recoveries = 0
        recovery_attempts = 0
        recovery_successes = 0
        recovery_failures = 0
        probe_frames_presented = 0
        suite_status = "RUNNING"
        failure_message = ""
        started = self.egl_recovery_started_at
        self.set_egl_progress(0, probe_limit, 0, 0, 0, 0, "STARTING · ожидание событий Engine")

        def recover_if_lost(state, stage):
            nonlocal context_losses, surface_losses, recoveries, frames_presented
            nonlocal recovery_attempts, recovery_successes, recovery_failures
            if state == _EGL_SESSION_CONTEXT_LOST:
                context_losses += 1
            elif state == _EGL_SESSION_SURFACE_LOST:
                surface_losses += 1
            else:
                raise RuntimeError("Unexpected recovery state %d at %s." % (state, stage))
            recoveries += 1
            recovery_attempts += 1
            self.set_egl_progress(probes_completed, probe_limit, frames_presented,
                                  context_losses, surface_losses, recoveries, "RECOVERING · " + ("EGL_CONTEXT_LOST" if state == _EGL_SESSION_CONTEXT_LOST else "EGL_SURFACE_LOST"))
            try:
                loss_name = self._recover_egl_session(recoveries, state)
            except Exception:
                recovery_failures += 1
                raise
            recovery_successes += 1
            frames_presented += 1
            self.report("PASS", "Recovery event %d: %s recovered at %s." % (
                recoveries, loss_name, stage,
            ))
            self.set_egl_progress(probes_completed, probe_limit, frames_presented,
                                  context_losses, surface_losses, recoveries, "READY · восстановление завершено")
            if recoveries > _EGL_RECOVERY_MAX_RECOVERIES:
                raise RuntimeError("Recovery event ceiling exceeded (%d); last event was recovered before stopping." % _EGL_RECOVERY_MAX_RECOVERIES)

        try:
            for probe_index in range(1, probe_limit + 1):
                if self.closed:
                    raise RuntimeError("EGL Recovery Stress cancelled by window close.")
                elapsed = time.time() - started
                if elapsed >= duration_limit:
                    break

                self.set_egl_progress(probes_completed, probe_limit, frames_presented,
                                      context_losses, surface_losses, recoveries,
                                      "CHECKING · проверка сессии перед кадром")
                state = self._read_egl_session_state()
                if state in (_EGL_SESSION_SURFACE_LOST, _EGL_SESSION_CONTEXT_LOST):
                    recover_if_lost(state, "pre-frame probe %d" % probe_index)
                elif state != _EGL_SESSION_READY:
                    raise RuntimeError("Engine returned unknown session state %d before probe %d." % (
                        state, probe_index,
                    ))

                frame_error = None
                try:
                    self._run_frame("egl-recovery-probe-%d" % probe_index)
                    frames_presented += 1
                    probe_frames_presented += 1
                except Exception as error:
                    frame_error = error

                state = self._read_egl_session_state()
                if state in (_EGL_SESSION_SURFACE_LOST, _EGL_SESSION_CONTEXT_LOST):
                    recover_if_lost(state, "post-frame probe %d" % probe_index)
                elif state != _EGL_SESSION_READY:
                    raise RuntimeError("Engine returned unknown session state %d after probe %d." % (
                        state, probe_index,
                    ))
                elif frame_error is not None:
                    raise RuntimeError("Frame failed while Engine session remained READY: " + str(frame_error))

                probes_completed += 1
                self.set_egl_progress(probes_completed, probe_limit, frames_presented,
                                      context_losses, surface_losses, recoveries, "READY · кадр успешно представлен")
                if probes_completed % 20 == 0:
                    self.report("PASS", "EGL probe checkpoint %d/%d; frames_presented=%d context_losses=%d surface_losses=%d recoveries=%d." % (
                        probes_completed, probe_limit, frames_presented,
                        context_losses, surface_losses, recoveries,
                    ))
                if probe_index < probe_limit:
                    if self.closed:
                        raise RuntimeError("EGL Recovery Stress cancelled before cooldown.")
                    time.sleep(_EGL_RECOVERY_INTERVAL_SECONDS)

            elapsed = time.time() - started
            suite_status = "PASS"
            self.report("INFO", "EGL Recovery probe summary: probes=%d/%d frames_presented=%d context_loss_events=%d surface_loss_events=%d recoveries=%d elapsed=%.2fs." % (
                probes_completed, probe_limit, frames_presented,
                context_losses, surface_losses, recoveries, elapsed,
            ))
            if context_losses > 0:
                self.report("PASS", "Real EGL context-loss recovery observed and validated: %d event(s)." % context_losses)
            else:
                self.report("NOT_EXERCISED", "No EGL_CONTEXT_LOST event was observed. Recovery behavior is NOT validated by this run.")
            if surface_losses > 0:
                self.report("INFO", "Surface-loss events were tracked separately (%d); they are not counted as EGL context-loss events." % surface_losses)
            if recoveries == 0:
                self.report("PASS", "All observed Engine session states remained READY and %d probe frames were presented." % frames_presented)
            self.set_egl_progress(probes_completed, probe_limit, frames_presented,
                                  context_losses, surface_losses, recoveries,
                                  "COMPLETED · NOT EXERCISED" if context_losses == 0 else "COMPLETED · RECOVERY PASS")
            self.log("STAGE", "%s completed; only real Engine-reported loss events were counted." % profile_label)
        except Exception as error:
            if self.closed and "cancelled" in str(error).lower():
                suite_status = "CANCELLED"
                failure_message = str(error)
                elapsed = time.time() - started
                self.report("CANCELLED", "Window closed by user; probes=%d/%d frames_presented=%d context_losses=%d surface_losses=%d recoveries=%d elapsed=%.2fs." % (
                    probes_completed, probe_limit, frames_presented,
                    context_losses, surface_losses, recoveries, elapsed,
                ))
                self.log("STAGE", "EGL Loss Recovery Stress cancelled by window close; this is not an Engine failure.")
            else:
                suite_status = "FAIL"
                failure_message = str(error)
                self.report("FAIL", profile_label + " failed: " + str(error))
                self.set_status("EGL Recovery Stress: ошибка — " + str(error))
                raise
        finally:
            elapsed = time.time() - started
            context_loss_validation = (
                "NOT_EXERCISED" if context_losses == 0 else
                "PASS" if recovery_failures == 0 else "FAIL"
            )
            summary = {
                "profile": profile_label,
                "suite_status": suite_status,
                "probes_completed": probes_completed,
                "probe_limit": probe_limit,
                "probe_frames_presented": probe_frames_presented,
                "frames_presented": frames_presented,
                "context_losses": context_losses,
                "surface_losses": surface_losses,
                "recovery_attempts": recovery_attempts,
                "recovery_successes": recovery_successes,
                "recovery_failures": recovery_failures,
                "context_loss_validation": context_loss_validation,
                "elapsed_seconds": elapsed,
                "failure_message": failure_message,
                "failures": 1 if suite_status == "FAIL" else 0,
            }
            self.egl_recovery_summaries.append(summary)
            self.report("SUMMARY", "EGL_RECOVERY_SUMMARY profile=%s suite=%s checks=%d/%d probe_frames=%d total_frames=%d context_losses=%d surface_losses=%d recovery_attempts=%d recovery_successes=%d recovery_failures=%d failures=%d context_loss_validation=%s elapsed=%.2fs" % (
                profile_label, suite_status, probes_completed, probe_limit,
                probe_frames_presented, frames_presented, context_losses,
                surface_losses, recovery_attempts, recovery_successes,
                recovery_failures, 1 if suite_status == "FAIL" else 0,
                context_loss_validation, elapsed,
            ))
            with self.lock:
                self.egl_recovery_active = False

    def request_surface_texture_recreation_stress(self):
        with self.lock:
            if self.egl_recovery_queued or self.egl_recovery_active:
                self.log("EGL_RECOVERY", "request_surface_texture_recreation_stress: request ignored while EGL Recovery Stress is queued/running.")
                return
            if self.soak_stress_queued or self.soak_stress_active or self.lifecycle_soak_queued or self.lifecycle_soak_active:
                self.log("SOAK", "request_surface_texture_recreation_stress: request ignored while Combined Soak Stress is queued/running.")
                return
            if self.multiconsumer_stress_queued or self.multiconsumer_stress_active:
                self.log("INTEGRATION", "request_surface_texture_recreation_stress: request ignored while Multi-consumer Integration Stress is queued/running.")
                return
            if self.closed:
                self.log("LIFECYCLE", "SurfaceTexture Recreation request ignored: run is closing.")
                return
            if not self.ready or self.session_id <= 0 or self.renderer_id <= 0:
                self.log("LIFECYCLE", "SurfaceTexture Recreation unavailable: complete the initial Smoke first.")
                self.set_status("Сначала дождись завершения Smoke")
                return
            if (self.texture_stress_queued or self.texture_stress_active
                    or self.lifecycle_stress_queued or self.lifecycle_stress_active
                    or self.surface_texture_stress_queued or self.surface_texture_stress_active
                    or self.effects_stress_queued or self.effects_stress_active
                    or self.soak_stress_queued or self.soak_stress_active or self.lifecycle_soak_queued or self.lifecycle_soak_active):
                self.log("LIFECYCLE", "SurfaceTexture Recreation ignored: another stress suite is queued/running.")
                return
            if self.surface_texture is None or self.texture_view is None:
                self.log("LIFECYCLE", "SurfaceTexture Recreation unavailable: TextureView/SurfaceTexture is absent.")
                return
            self.surface_texture_stress_queued = True
            self.ops.put((self._run_surface_texture_recreation_stress, ()))

    def _replace_texture_view_worker(self, previous_surface_texture, cycle):
        available = threading.Event()
        destroyed = threading.Event()
        ui_error = []
        with self.lock:
            self.surface_recreation_waiting = True
            self.surface_recreation_event = available
            self.surface_recreation_dimensions = None
            self.surface_recreation_destroyed_event = destroyed
            old_view = self.texture_view
            self.surface_recreation_old_generation = self.view_generation
            self.view_generation += 1
            generation = self.view_generation

        def replace_view():
            try:
                parent = self.texture_parent
                if parent is None or old_view.getParent() is None:
                    raise RuntimeError("Old TextureView is detached from its diagnostic container.")
                layout_params = old_view.getLayoutParams()
                parent.removeView(old_view)
                TextureView = _J("android.view.TextureView")
                new_view = TextureView(self.activity)
                new_view.setOpaque(True)
                callbacks = _TextureCallbacks(self, generation)
                self.texture_callback_refs.append(callbacks)
                self.texture_callbacks = callbacks
                self.texture_view = new_view
                new_view.setSurfaceTextureListener(callbacks)
                parent.addView(new_view, layout_params)
                self.log("LIFECYCLE", "Replaced TextureView instance for recreation cycle %d." % int(cycle))
            except Exception as error:
                ui_error.append(str(error))
                available.set()

        run_on_ui_thread(replace_view)
        if not available.wait(8.0):
            with self.lock:
                self.surface_recreation_waiting = False
                self.surface_recreation_event = None
                self.surface_recreation_destroyed_event = None
                self.surface_recreation_old_generation = None
            raise RuntimeError("New TextureView did not produce SurfaceTexture within 8 seconds.")
        if ui_error:
            with self.lock:
                self.surface_recreation_waiting = False
                self.surface_recreation_event = None
                self.surface_recreation_destroyed_event = None
                self.surface_recreation_old_generation = None
            raise RuntimeError("TextureView replacement failed: " + ui_error[0])
        if not destroyed.wait(8.0):
            with self.lock:
                self.surface_recreation_waiting = False
                self.surface_recreation_event = None
                self.surface_recreation_destroyed_event = None
                self.surface_recreation_old_generation = None
            raise RuntimeError("Old TextureView did not report SurfaceTexture destruction within 8 seconds.")
        # The Engine Surface was detached before replacing the TextureView.
        # The callback returned False, so release the retained SurfaceTexture here.
        try:
            previous_surface_texture.release()
            self.log("CLEANUP", "Previous SurfaceTexture released after confirmed Engine detach.")
        except Exception as release_error:
            self.log("CLEANUP_ERROR", "Previous SurfaceTexture release failed: " + str(release_error))
            raise
        with self.lock:
            new_surface_texture = self.surface_texture
            dimensions = self.surface_recreation_dimensions
            self.surface_recreation_event = None
            self.surface_recreation_destroyed_event = None
            self.surface_recreation_old_generation = None
        if new_surface_texture is None or dimensions is None:
            raise RuntimeError("TextureView recreation callback completed without a SurfaceTexture.")
        try:
            same_object = bool(previous_surface_texture.equals(new_surface_texture))
        except Exception:
            same_object = previous_surface_texture is new_surface_texture
        if same_object:
            raise RuntimeError("TextureView recreation returned the previous SurfaceTexture object.")
        self.report("PASS", "cycle %d created a distinct SurfaceTexture; generation=%d size=%dx%d" % (
            int(cycle), generation, int(dimensions[0]), int(dimensions[1]),
        ))
        return new_surface_texture, dimensions

    def _run_surface_texture_recreation_stress(self):
        with self.lock:
            self.surface_texture_stress_queued = False
            if self.closed:
                return
            self.surface_texture_stress_active = True
        if "SurfaceTexture Recreation Stress" not in self.suites_run:
            self.suites_run.append("SurfaceTexture Recreation Stress")
        renderer = self.renderer_id
        completed = 0
        self.log("STAGE", "SurfaceTexture Recreation Stress started: cycles=3; replace TextureView and SurfaceTexture; retain Renderer.")
        self.set_status("SurfaceTexture Recreation Stress · пересоздание TextureView")
        try:
            for cycle in range(1, 4):
                if self.closed:
                    raise RuntimeError("SurfaceTexture Recreation Stress cancelled by window close.")
                previous_surface_texture = self.surface_texture
                if previous_surface_texture is None:
                    raise RuntimeError("Current SurfaceTexture is unavailable before recreation cycle %d." % cycle)
                self.log("LIFECYCLE", "Recreation cycle %d/3: detach Engine session %d before replacing TextureView." % (cycle, self.session_id))
                self._detach_surface_worker()
                if self.session_id != 0 or self.surface is not None or self.texture_id != 0:
                    raise RuntimeError("Engine detach invariant failed before TextureView recreation cycle %d." % cycle)
                new_surface_texture, dimensions = self._replace_texture_view_worker(previous_surface_texture, cycle)
                if self.renderer_id != renderer:
                    raise RuntimeError("Renderer changed during TextureView recreation cycle %d." % cycle)
                self._attach_and_smoke(
                    new_surface_texture, dimensions[0], dimensions[1],
                    "textureview-recreate-%d" % cycle,
                    visual_cycle=cycle,
                    visual_label="SurfaceTexture recreation",
                )
                if self.renderer_id != renderer or self.session_id <= 0 or self.texture_id <= 0:
                    raise RuntimeError("Engine reattach invariant failed after TextureView recreation cycle %d." % cycle)
                completed += 1
                self.report("PASS", "SurfaceTexture recreation cycle %d/3 completed; renderer=%d session=%d" % (cycle, self.renderer_id, self.session_id))
            self.report("PASS", "SurfaceTexture Recreation Stress completed: recreated=%d renderer_recreated=0" % completed)
            self.set_status("SurfaceTexture Recreation Stress завершён · Renderer сохранён")
        except Exception as error:
            self.report("FAIL", "SurfaceTexture Recreation Stress failed: " + str(error))
            self.set_status("SurfaceTexture Recreation Stress: ошибка — " + str(error))
            raise
        finally:
            with self.lock:
                self.surface_texture_stress_active = False

    def on_surface_destroyed(self, surface_texture, generation):
        queue_cleanup = False
        with self.lock:
            if int(generation) != self.view_generation:
                if int(generation) == self.surface_recreation_old_generation:
                    self.log("LIFECYCLE", "Old TextureView SurfaceTexture destruction confirmed; generation=%d" % int(generation))
                    destroyed_event = self.surface_recreation_destroyed_event
                    if destroyed_event is not None:
                        destroyed_event.set()
                    # Recreation worker detached the Engine before replacing this view.
                    # Returning False transfers release responsibility to this plugin.
                    return False
                self.log("LIFECYCLE", "Stale TextureView SurfaceTexture destruction; generation=%d current=%d" % (
                    int(generation), self.view_generation,
                ))
            else:
                self.log("LIFECYCLE", "TextureView Surface destroyed callback; generation=%d" % int(generation))
                self.surface_texture = None
            if surface_texture is not None:
                self.pending_surface_textures.append(surface_texture)
            # This callback runs on Android's UI thread. Never wait here.
            if self.closed and self.shutdown_complete:
                if surface_texture is not None and self.surface_detach_confirmed:
                    self.pending_surface_textures.remove(surface_texture)
                    threading.Thread(
                            target=self._release_surface_texture,
                        args=(surface_texture,),
                        name="ChatWallSurfaceRelease-" + self.run_id,
                        daemon=True,
                    ).start()
                elif surface_texture is not None:
                    self.log("CLEANUP_WARN", "Late SurfaceTexture retained: Engine detach was not confirmed.")
            elif not self.surface_recreation_waiting and not self.surface_cleanup_queued:
                self.surface_cleanup_queued = True
                self.ops.put((self._detach_surface_worker, ()))
                queue_cleanup = True
        if queue_cleanup:
            self.log("LIFECYCLE", "Surface cleanup queued asynchronously; UI callback returned without waiting.")
        return False

    def _release_surface_texture(self, surface_texture):
        if not self.surface_detach_confirmed:
            self.log("CLEANUP_WARN", "SurfaceTexture retained: Engine detach has not been confirmed.")
            return
        try:
            surface_texture.release()
            self.log("CLEANUP", "Retained SurfaceTexture released after Engine detach.")
        except Exception as error:
            self.cleanup_errors.append("SurfaceTexture release: " + str(error))
            self.log("CLEANUP_ERROR", "SurfaceTexture release failed: " + str(error))

    def _attach_and_smoke(self, surface_texture, width, height, reason="initial-smoke", visual_cycle=None, visual_label="lifecycle", visual_retry_count=0):
        if self.closed:
            return
        Surface = _J("android.view.Surface")
        surface = Surface(surface_texture)
        replacement_bitmap = None
        try:
            if self.session_id > 0 or self.surface is not None:
                self._detach_surface_worker()
            if self.renderer_id <= 0:
                self.log("STAGE", "01/05 Create renderer")
                renderer = int(self._invoke("create_renderer"))
                if renderer <= 0:
                    raise RuntimeError("Engine returned invalid renderer handle")
                self.renderer_id = renderer
                self.report("PASS", "create_renderer -> " + str(renderer))
            else:
                self.log("STAGE", "01/05 Reuse renderer after Surface recreation")
                self.report("PASS", "reusing renderer -> " + str(self.renderer_id))

            self.log("STAGE", "02/05 Attach diagnostic Surface")
            attached = int(self._future(
                "attach_surface", Integer(self.renderer_id), surface
            ))
            if attached <= 0:
                raise RuntimeError("EGL Surface attach failed: " + self._native_error())
            self.surface = surface
            self.session_id = attached
            self.surface_detach_confirmed = False
            self.report("PASS", "attach_surface -> session " + str(attached))

            self.log("STAGE", "03/05 Allocate and upload calibration texture")
            texture = int(self._future("create_texture", Integer(self.renderer_id)))
            if texture <= 0:
                raise RuntimeError("GPU texture allocation failed: " + self._native_error())
            self.texture_id = texture
            bitmap = self.bitmap
            if visual_cycle is not None:
                replacement_bitmap = self._make_test_bitmap(128, 128, int(visual_cycle))
                bitmap = replacement_bitmap
            elif bitmap is None:
                bitmap = self._make_test_bitmap()
            uploaded = bool(self._future(
                "upload_bitmap", Integer(self.renderer_id),
                Long(self.texture_id), bitmap,
            ))
            if not uploaded:
                raise RuntimeError("Bitmap upload failed: " + self._native_error())
            if replacement_bitmap is not None:
                previous_bitmap = self.bitmap
                self.bitmap = replacement_bitmap
                if previous_bitmap is not None:
                    try:
                        previous_bitmap.recycle()
                    except Exception as recycle_error:
                        self.log("CLEANUP_WARN", "Previous calibration Bitmap recycle: " + str(recycle_error))
            elif self.bitmap is None:
                self.bitmap = bitmap
            self.report("PASS", "upload_bitmap -> texture %d, 128x128" % texture)

            self.ready = True
            self.set_status("Engine подключён · Surface готов · запускаю кадр")
            if visual_cycle is not None:
                self._arm_visual_verification(self.bitmap, visual_cycle, visual_label)
            self._run_frame(reason)
            if visual_cycle is not None:
                self._wait_visual_verification(visual_cycle, visual_label=visual_label, retry_count=visual_retry_count)
        except Exception:
            with self.lock:
                self.visual_armed = False
                self.visual_expected = None
                self.visual_event.set()
            if replacement_bitmap is not None and self.bitmap is not replacement_bitmap:
                try:
                    replacement_bitmap.recycle()
                except Exception:
                    pass
            self.report("FAIL", "Surface attach/frame verification failed")
            try:
                self._detach_surface_worker()
            except Exception as cleanup_error:
                self.log("CLEANUP_ERROR", "Attach rollback: " + str(cleanup_error))
            if self.surface is None:
                try:
                    surface.release()
                except Exception:
                    pass
            raise

    def _run_frame(self, source="manual-repeat"):
        if self.closed or not self.ready or self.session_id <= 0 or self.texture_id <= 0:
            self.log("FRAME", "Frame skipped: renderer/session/texture is not ready.")
            return
        renderer = Integer(self.renderer_id)
        if source == "initial-smoke":
            self.log("STAGE", "04/05 Frame begin -> textured draw -> frame end")
        else:
            self.log("FRAME", "Rendering frame requested by " + str(source))
        begun = bool(self._future(
            "frame_begin", renderer,
            Float(0.035), Float(0.045), Float(0.065), Float(1.0),
        ))
        if not begun:
            raise RuntimeError("frame_begin failed: " + self._native_error())

        drawn = False
        draw_error = None
        try:
            drawn = bool(self._future(
                "draw_texture_tint",
                renderer, Long(self.texture_id),
                Float(0.0), Float(0.0), Float(1.0), Float(1.0),
                Float(0.0), Float(1.0),
                Float(1.0), Float(1.0), Float(1.0), Float(1.0),
            ))
            if not drawn:
                # frame_end may clear the native error slot; snapshot it first.
                draw_error = self._native_error()
        finally:
            presented = bool(self._future("frame_end", renderer))

        if not drawn:
            raise RuntimeError("draw_texture_tint failed: " + str(draw_error))
        if not presented:
            raise RuntimeError("frame_end/presentation failed: " + self._native_error())

        if str(source).startswith("lifecycle-"):
            self.report("PASS", "API PASS: frame_begin + draw_texture_tint + frame_end; source=" + str(source))
        else:
            self.report("PASS", "frame_begin + draw_texture_tint + frame_end")
        if source == "initial-smoke":
            self.log("STAGE", "05/05 Basic Engine GLES smoke completed.")
            self.set_status("Smoke успешно завершён · доступны Texture и Lifecycle Stress")
        else:
            self.log("FRAME", "Frame presented; source=" + str(source))

    def _run_texture_stress(self, nested=False):
        with self.lock:
            self.texture_stress_queued = False
            if self.closed:
                return
            self.texture_stress_active = True
        if not nested and "Texture Stress" not in self.suites_run:
            self.suites_run.append("Texture Stress")

        created_total = 0
        uploads_total = 0
        draws_total = 0
        deleted_total = 0
        self.log("STAGE", "Texture Stress started: cycles=%d textures/cycle=%d" % (
            _TEXTURE_STRESS_CYCLES, len(_TEXTURE_STRESS_SIZES),
        ))
        self.set_status("Texture Stress · ограниченный прогон")
        try:
            for cycle in range(1, _TEXTURE_STRESS_CYCLES + 1):
                if self.closed:
                    raise RuntimeError("Texture Stress cancelled by window close")
                handles = []
                cycle_cleanup_errors = []
                cycle_error = None
                try:
                    for index, dimensions in enumerate(_TEXTURE_STRESS_SIZES):
                        if self.closed:
                            raise RuntimeError("Texture Stress cancelled by window close")
                        width, height = dimensions
                        texture = int(self._future("create_texture", Integer(self.renderer_id)))
                        if texture <= 0:
                            raise RuntimeError("create_texture failed: " + self._native_error())
                        handles.append((texture, index))
                        created_total += 1
                        if self.soak_stress_active:
                            self.soak_texture_created += 1
                        self.report("PASS", "cycle %d texture %d created -> handle %d" % (
                            cycle, index + 1, texture,
                        ))

                        upload_steps = (
                            ("initial upload", width, height, cycle * 11 + index),
                            ("same-size update", width, height, cycle * 11 + index + 1),
                            ("dimension-change update", width + 32, height + 16, cycle * 11 + index + 2),
                        )
                        for label, upload_width, upload_height, variant in upload_steps:
                            if self.closed:
                                raise RuntimeError("Texture Stress cancelled by window close")
                            bitmap = self._make_test_bitmap(upload_width, upload_height, variant)
                            try:
                                uploaded = bool(self._future(
                                    "upload_bitmap", Integer(self.renderer_id),
                                    Long(texture), bitmap,
                                ))
                            finally:
                                try:
                                    bitmap.recycle()
                                except Exception as recycle_error:
                                    self.log("CLEANUP_WARN", "Temporary Bitmap recycle: " + str(recycle_error))
                            if not uploaded:
                                raise RuntimeError("%s failed for texture %d (%dx%d): %s" % (
                                    label, texture, upload_width, upload_height, self._native_error(),
                                ))
                            uploads_total += 1
                            if self.soak_stress_active:
                                self.soak_texture_uploads += 1
                            self.report("PASS", "cycle %d texture %d %s accepted (%dx%d)" % (
                                cycle, texture, label, upload_width, upload_height,
                            ))

                    if self.closed:
                        raise RuntimeError("Texture Stress cancelled before draw")
                    begun = bool(self._future(
                        "frame_begin", Integer(self.renderer_id),
                        Float(0.025), Float(0.035), Float(0.055), Float(1.0),
                    ))
                    if not begun:
                        raise RuntimeError("Texture Stress frame_begin failed: " + self._native_error())

                    draw_error = None
                    positions = ((0.0, 0.0), (0.5, 0.0), (0.0, 0.5), (0.5, 0.5))
                    try:
                        for texture, index in handles:
                            if self.closed:
                                draw_error = "cancelled while drawing textures"
                                break
                            x, y = positions[index]
                            drawn = bool(self._future(
                                "draw_texture_tint",
                                Integer(self.renderer_id), Long(texture),
                                Float(x), Float(y), Float(0.48), Float(0.48),
                                Float(0.0), Float(1.0),
                                Float(1.0), Float(1.0), Float(1.0), Float(1.0),
                            ))
                            if not drawn:
                                draw_error = "draw_texture_tint failed for handle %d: %s" % (
                                    texture, self._native_error(),
                                )
                                break
                            draws_total += 1
                            if self.soak_stress_active:
                                self.soak_texture_draws += 1
                    finally:
                        presented = bool(self._future("frame_end", Integer(self.renderer_id)))
                    if draw_error:
                        raise RuntimeError(draw_error)
                    if not presented:
                        raise RuntimeError("Texture Stress frame_end failed: " + self._native_error())
                    self.report("PASS", "cycle %d presented %d independently updated textures" % (
                        cycle, len(handles),
                    ))
                except Exception as error:
                    cycle_error = error
                finally:
                    for texture, index in reversed(handles):
                        try:
                            deleted = bool(self._future(
                                "delete_texture", Integer(self.renderer_id), Long(texture)
                            ))
                            if not deleted:
                                raise RuntimeError(self._native_error())
                            deleted_total += 1
                            if self.soak_stress_active:
                                self.soak_texture_deleted += 1
                            self.report("PASS", "cycle %d texture %d deleted -> handle %d" % (
                                cycle, index + 1, texture,
                            ))
                        except Exception as cleanup_error:
                            detail = "Texture Stress delete handle %d: %s" % (texture, cleanup_error)
                            cycle_cleanup_errors.append(detail)
                            self.cleanup_errors.append(detail)
                            self.log("CLEANUP_ERROR", detail)
                if cycle_error is not None:
                    raise cycle_error
                if cycle_cleanup_errors:
                    raise RuntimeError("Texture Stress resource cleanup failed: " + "; ".join(cycle_cleanup_errors))
                self.report("PASS", "Texture Stress cycle %d/%d completed" % (
                    cycle, _TEXTURE_STRESS_CYCLES,
                ))

            self.report("PASS", "Texture Stress completed: created=%d uploads=%d draws=%d deleted=%d" % (
                created_total, uploads_total, draws_total, deleted_total,
            ))
            self.set_status("Texture Stress завершён · ресурсы цикла освобождены")
            self.log("STAGE", "Texture Stress completed; final Engine cleanup remains pending until close.")
            return {"created": created_total, "uploads": uploads_total, "draws": draws_total, "deleted": deleted_total}
        except Exception as error:
            self.report("FAIL", "Texture Stress failed: " + str(error))
            self.set_status("Texture Stress: ошибка — " + str(error))
            raise
        finally:
            with self.lock:
                self.texture_stress_active = False

    def _finalize_failure(self):
        self.log("LIFECYCLE", "Failure finalizer started; releasing run-owned resources.")
        self._shutdown_worker()

    def _delete_texture_worker(self):
        texture = self.texture_id
        self.texture_id = 0
        if self.session_id > 0 and texture > 0:
            try:
                deleted = bool(self._future(
                    "delete_texture", Integer(self.renderer_id), Long(texture)
                ))
                if not deleted:
                    raise RuntimeError(self._native_error())
                self.log("CLEANUP", "Texture released: " + str(texture))
            except Exception as error:
                self.cleanup_errors.append("texture release: " + str(error))
                self.log("CLEANUP_ERROR", "Texture release failed: " + str(error))

    def _detach_surface_worker(self, completed=None):
        detached_safely = self.session_id <= 0 or self.surface_detach_confirmed
        try:
            self.ready = False
            self._delete_texture_worker()
            if self.session_id > 0 and self.renderer_id > 0:
                try:
                    detached = bool(self._future(
                        "detach_surface", Integer(self.renderer_id)
                    ))
                    if not detached:
                        detail = "detach_surface returned false: " + self._native_error()
                        self.cleanup_errors.append(detail)
                        self.log("CLEANUP_ERROR", detail)
                    else:
                        detached_safely = True
                        self.surface_detach_confirmed = True
                        self.session_id = 0
                        self.log("CLEANUP", "Engine Surface detached.")
                except Exception as error:
                    self.cleanup_errors.append("Surface detach: " + str(error))
                    self.log("CLEANUP_ERROR", "Surface detach failed: " + str(error))
            if detached_safely:
                if self.surface is not None:
                    try:
                        self.surface.release()
                    except Exception as error:
                        self.log("CLEANUP_WARN", "Surface release: " + str(error))
                    self.surface = None
                while True:
                    with self.lock:
                        pending = self.pending_surface_textures
                        self.pending_surface_textures = []
                        if not pending:
                            self.surface_cleanup_queued = False
                            break
                    for retained_surface_texture in pending:
                        self._release_surface_texture(retained_surface_texture)
            else:
                self.log("WARN", "SurfaceTexture release deferred because Engine detach was not confirmed.")
                with self.lock:
                    self.surface_cleanup_queued = False
        finally:
            if completed is not None:
                completed.set()

    def _shutdown_worker(self):
        self.log("LIFECYCLE", "Shutdown worker started.")
        self._detach_surface_worker()
        if self.renderer_id > 0:
            renderer = self.renderer_id
            self.renderer_id = 0
            try:
                self._invoke("destroy_renderer", Integer(renderer))
                self.log("CLEANUP", "Renderer destroyed: " + str(renderer))
            except Exception as error:
                self.cleanup_errors.append("renderer destroy: " + str(error))
                self.log("CLEANUP_ERROR", "Renderer destroy failed: " + str(error))
        if self.bitmap is not None:
            try:
                self.bitmap.recycle()
            except Exception as error:
                self.log("CLEANUP_WARN", "Bitmap recycle: " + str(error))
            self.bitmap = None
        if self.pending_surface_textures and not self.surface_detach_confirmed:
            self.cleanup_errors.append("SurfaceTexture retained because Engine detach was not confirmed.")
        for event in self.egl_recovery_events:
            event["cleanup"] = "PASS" if not self.cleanup_errors and self.surface_detach_confirmed else "FAIL"
            event["cleanup_errors"] = list(self.cleanup_errors)
            event["surface_detach_confirmed"] = bool(self.surface_detach_confirmed)
            event["remaining_session"] = int(self.session_id)
            event["remaining_texture"] = int(self.texture_id)
            event["remaining_renderer"] = int(self.renderer_id)
            self.log("EGL_RECOVERY", "event=%d stage=cleanup result=%s detach_confirmed=%s remaining_session=%d remaining_texture=%d remaining_renderer=%d errors=%d" % (
                event["index"], event["cleanup"], str(event["surface_detach_confirmed"]),
                event["remaining_session"], event["remaining_texture"],
                event["remaining_renderer"], len(event["cleanup_errors"]),
            ))
        self.shutdown_complete = True
        if self.cleanup_errors:
            self.report("FAIL", "cleanup: " + "; ".join(self.cleanup_errors))
        else:
            self.report("PASS", "cleanup completed; run-owned objects released")
        self.log("LIFECYCLE", "Shutdown worker completed.")
        try:
            self.plugin.finish_report(self)
        finally:
            # Keep the worker alive until shutdown is complete so a late
            # TextureView destruction callback can still enqueue its cleanup.
            self.ops.put(None)

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            self.log("LIFECYCLE", "Close requested; queueing resource cleanup.")
            self.ops.put((self._shutdown_worker, ()))


class ChatWallStressTestPlugin(BasePlugin):
    def __init__(self):
        super().__init__()
        self.ctx = None
        self.session = None
        self._log_lock = threading.RLock()
        self._log_lines = []
        self._log_view = None
        self._log_scroll = None
        self._log_view_refresh_pending = False
        self._log_view_refresh_force_pending = False
        self._log_view_last_refresh_at = 0.0
        self._logs_dialog = None
        self._logs_listeners = []
        self._last_report = ""
        self._last_summary = ""
        self._last_run_id = None

    def log(self, message):
        line = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + " " + str(message)
        try:
            super().log(line)
        except Exception:
            pass
        try:
            with self._log_lock:
                self._log_lines.append(line)
                if len(self._log_lines) > _LOG_LIMIT:
                    self._log_lines = self._log_lines[-_LOG_LIMIT:]
            self._refresh_log_view()
        except Exception:
            pass

    def log_event(self, run_id, stage, message):
        self.log("[run:%s] [%s] %s" % (run_id, stage, str(message)))

    def log_exception(self, message, error, run_id=None):
        prefix = "[run:%s] " % run_id if run_id else ""
        self.log(prefix + "ERROR: " + str(message) + ": " + str(error))
        details = traceback.format_exc()
        if details and details.strip() != "NoneType: None":
            for line in details.rstrip().splitlines():
                self.log(prefix + "TRACE: " + line)

    def finish_report(self, session):
        with session.lock:
            if session.report_finalized:
                self.log_event(session.run_id, "REPORT", "Duplicate finalization ignored.")
                return
            session.report_finalized = True
        lines = [
            "ChatWallStressTest report",
            "Plugin version: " + str(__version__),
            "Build marker: " + str(__build_marker__),
            "Run ID: " + str(session.run_id),
            "Started: " + str(session.started_at),
            "Finished: " + datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "Engine plugin: " + str(session.runtime.get("plugin_version", "unknown")),
            "Native Core: " + str(session.runtime.get("version", "unknown")),
            "Engine API: " + str(session.runtime.get("api_version", "unknown")),
            "Suites: " + ", ".join(session.suites_run),
            "Cleanup: " + ("complete" if session.shutdown_complete else "pending until test window closes"),
            "",
        ] + list(session.report_lines)
        summaries = list(session.egl_recovery_summaries)
        summary_lines = [
            "QUICK SUMMARY",
            "Plugin: %s | Build: %s" % (__version__, __build_marker__),
            "Run ID: %s" % session.run_id,
            "Engine: %s | Native Core: %s | API: %s" % (
                session.runtime.get("plugin_version", "unknown"),
                session.runtime.get("version", "unknown"),
                session.runtime.get("api_version", "unknown"),
            ),
            "Run cleanup: %s" % ("complete" if session.shutdown_complete else "pending until test window closes"),
        ]
        if summaries:
            for item in summaries:
                summary_lines.extend((
                    "Profile: %s | Suite: %s" % (item["profile"], item["suite_status"]),
                    "Checks: %d/%d | Probe frames: %d | Total frames: %d" % (
                        item["probes_completed"], item["probe_limit"],
                        item["probe_frames_presented"], item["frames_presented"],
                    ),
                    "Context losses: %d | Surface losses: %d" % (
                        item["context_losses"], item["surface_losses"],
                    ),
                    "Recovery attempts: %d | Successful: %d | Failed: %d" % (
                        item["recovery_attempts"], item["recovery_successes"],
                        item["recovery_failures"],
                    ),
                    "Failures: %d" % item["failures"],
                    "EGL_CONTEXT_LOST validation: %s | Elapsed: %.2fs" % (
                        item["context_loss_validation"], item["elapsed_seconds"],
                    ),
                ))
                if item["failure_message"]:
                    summary_lines.append("Failure: " + str(item["failure_message"]))
        else:
            summary_lines.append("EGL Recovery: not run in this session.")
        for event in session.egl_recovery_events:
            visual = event["visual_result"]
            if isinstance(visual, dict):
                visual_text = "matches=%s/16 unique_colors=%s" % (
                    str(visual.get("matches", "?")), str(visual.get("unique_colors", "?")),
                )
            else:
                visual_text = str(visual)
            summary_lines.extend((
                "Recovery event %d: %s | %s | stage=%s" % (
                    event["index"], event["loss"], event["status"], event["stage"],
                ),
                "Session: %d -> %d | recover_surface=%s | Texture: %d | Bitmap upload=%s | READY state=%s" % (
                    event["old_session"], event["new_session"], str(event["recover_result"]),
                    event["new_texture"], event["upload"], str(event["ready_state"]),
                ),
                "Visual verification: %s | %s" % (event["visual"], visual_text),
                "Recovery cleanup: %s | detach_confirmed=%s | remaining session/texture/renderer=%d/%d/%d" % (
                    event["cleanup"], str(event["surface_detach_confirmed"]),
                    event["remaining_session"], event["remaining_texture"], event["remaining_renderer"],
                ),
            ))
            if event["failure"]:
                summary_lines.append("Recovery event %d failure: %s" % (event["index"], event["failure"]))
            if event["cleanup_errors"]:
                summary_lines.append("Recovery cleanup errors: " + "; ".join(event["cleanup_errors"]))
        for index, item in enumerate(session.egl_context_recreate_summaries, 1):
            guard_status = "PASS" if item["guard_completed"] == item["guard_limit"] else "UNSUPPORTED/INCOMPLETE"
            summary_lines.extend((
                "EGL Context Recreate run %d: %s" % (index, item["suite_status"]),
                "Recovery API guard: %d/%d | %s" % (
                    item["guard_completed"], item["guard_limit"], guard_status,
                ),
                "Renderer/EGL recreation: %d/%d | Elapsed: %.2fs" % (
                    item["cycles_completed"], item["cycle_limit"], item["elapsed_seconds"],
                ),
            ))
            if item["failure_message"]:
                summary_lines.append("EGL Context Recreate failure: " + str(item["failure_message"]))
        for index, item in enumerate(session.lifecycle_soak_summaries, 1):
            summary_lines.extend((
                "%s run %d: %s" % (item["suite"], index, item["suite_status"]),
                "Rounds: %d/%d | Surface rebinds: %d | Renderer recreations: %d | Visual checks: %d" % (
                    item["rounds_completed"], item["round_limit"], item["surface_rebinds"],
                    item["renderer_recreations"], item["visual_checks"],
                ),
            ))
            if item["texture_enabled"]:
                summary_lines.append(
                    "Textures: created=%d uploads=%d draws=%d deleted=%d | Ledger: %s" % (
                        item["textures_created"], item["texture_uploads"], item["texture_draws"],
                        item["textures_deleted"], "BALANCED" if item["texture_ledger_balanced"] else "MISMATCH",
                    ),
                )
                summary_lines.append("Resource scope: StressTest-owned transient handles only; Engine/native/GPU memory counters unavailable.")
            else:
                summary_lines.append("Texture workload: not enabled (Lifecycle Soak only).")
            summary_lines.append("Suite cleanup errors: %d | Elapsed: %.2fs" % (
                item["cleanup_errors"], item["elapsed_seconds"],
            ))
            if item["failure_message"]:
                summary_lines.append(str(item["suite"]) + " failure: " + str(item["failure_message"]))
        summary = "\n".join(summary_lines)
        report = "\n".join(lines[:11] + [""] + summary_lines + [""] + list(session.report_lines))
        with self._log_lock:
            self._last_summary = summary
            self._last_report = report
            self._last_run_id = session.run_id
        self.log_event(session.run_id, "REPORT", "Run report finalized.")
        self._refresh_log_view(force=True)

    def _refresh_log_view(self, force=False):
        if self._log_view is None:
            return
        now = time.monotonic()
        with self._log_lock:
            if force:
                self._log_view_refresh_force_pending = True
            if self._log_view_refresh_pending:
                return
            if not force and now - self._log_view_last_refresh_at < _LOG_VIEW_REFRESH_INTERVAL_SECONDS:
                return
            self._log_view_refresh_pending = True

        def update():
            try:
                with self._log_lock:
                    content = "\n".join(self._log_lines)
                    view = self._log_view
                    scroll = self._log_scroll
                    self._log_view_refresh_force_pending = False
                if view is not None:
                    view.setText(String(content))
                    if scroll is not None:
                        scroll.post(lambda: scroll.fullScroll(130))
            except Exception:
                pass
            finally:
                with self._log_lock:
                    self._log_view_refresh_pending = False
                    self._log_view_last_refresh_at = time.monotonic()
                    refresh_again = self._log_view_refresh_force_pending
                if refresh_again:
                    self._refresh_log_view(force=True)

        try:
            run_on_ui_thread(update)
        except Exception:
            with self._log_lock:
                self._log_view_refresh_pending = False
                self._log_view_refresh_force_pending = False

    def _copy_text(self, context, label, content):
        try:
            if not content:
                content = "ChatWallStressTest: пока нечего копировать."
            clipboard = context.getSystemService(String("clipboard"))
            clipboard.setPrimaryClip(ClipData.newPlainText(String(label), String(content)))
            self.log("LOGS: copied %d characters to clipboard (%s)." % (len(content), label))
        except Exception as error:
            self.log_exception("Clipboard copy failed", error)

    def _copy_logs(self, context):
        with self._log_lock:
            content = "\n".join(self._log_lines)
        self._copy_text(context, "ChatWallStressTest logs", content)

    def _copy_report(self, context):
        with self._log_lock:
            content = self._last_report
        self._copy_text(context, "ChatWallStressTest report", content)

    def _copy_summary(self, context):
        with self._log_lock:
            content = self._last_summary
        if not content:
            content = "ChatWallStressTest: краткая сводка ещё не сформирована."
        self._copy_text(context, "ChatWallStressTest summary", content)

    def _save_logs(self):
        try:
            directory = os.path.join(
                str(self.ctx.getFilesDir().getAbsolutePath()),
                "chatwall_stress_test", "logs",
            )
            os.makedirs(directory, exist_ok=True)
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            with self._log_lock:
                content = "\n".join(self._log_lines)
            path = os.path.join(directory, "ChatWallStressTest-%s-%s.log" % (stamp, __build_marker__))
            with open(path, "w", encoding="utf-8") as output:
                output.write(content)
                output.write("\n")
            self.log("LOGS: saved " + path + " (" + str(os.path.getsize(path)) + " bytes)")
            return path
        except Exception as error:
            self.log_exception("Log file export failed", error)
            return None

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
        dialog.setTitle(String("ChatWall Stress Test — логи"))
        root = LinearLayout(context)
        root.setOrientation(LinearLayout.VERTICAL)
        heading = TextView(context)
        heading.setText(String("Технический журнал · последние %d строк" % _LOG_LIMIT))
        heading.setTextSize(16)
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
        copy_button.setText(String("Копировать логи"))
        copy_button.setAllCaps(False)
        save_button = Button(context)
        save_button.setText(String("Сохранить .log"))
        save_button.setAllCaps(False)
        buttons.addView(copy_button, LayoutParams(0, -2, 1.0))
        buttons.addView(save_button, LayoutParams(0, -2, 1.0))
        root.addView(buttons, LayoutParams(-1, -2))

        summary_buttons = LinearLayout(context)
        summary_buttons.setOrientation(LinearLayout.HORIZONTAL)
        summary_button = Button(context)
        summary_button.setText(String("Краткая сводка"))
        summary_button.setAllCaps(False)
        close_button = Button(context)
        close_button.setText(String("Закрыть"))
        close_button.setAllCaps(False)
        summary_buttons.addView(summary_button, LayoutParams(0, -2, 1.0))
        summary_buttons.addView(close_button, LayoutParams(0, -2, 1.0))
        root.addView(summary_buttons, LayoutParams(-1, -2))

        plugin = self

        class CopyClick(dynamic_proxy(_ClickListener)):
            def onClick(self, view):
                plugin._copy_logs(context)

        class SaveClick(dynamic_proxy(_ClickListener)):
            def onClick(self, view):
                path = plugin._save_logs()
                if path:
                    plugin.log("LOGS: file saved to app-private storage: " + path)

        class SummaryClick(dynamic_proxy(_ClickListener)):
            def onClick(self, view):
                plugin._copy_summary(context)

        class CloseClick(dynamic_proxy(_ClickListener)):
            def onClick(self, view):
                dialog.dismiss()

        listeners = [CopyClick(), SaveClick(), SummaryClick(), CloseClick()]
        copy_button.setOnClickListener(listeners[0])
        save_button.setOnClickListener(listeners[1])
        summary_button.setOnClickListener(listeners[2])
        close_button.setOnClickListener(listeners[3])
        dialog.setContentView(root)
        dialog.show()
        window = dialog.getWindow()
        if window is not None:
            window.setLayout(-1, -1)

        self._logs_dialog = dialog
        self._logs_listeners = listeners
        self._log_view = text_view
        self._log_scroll = scroll
        self._refresh_log_view()
        self.log("LOGS: viewer opened.")

    def _activity(self):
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
        except Exception:
            pass
        self.log("UI: resolved Activity from " + source)
        return activity

    def engine_is_current(self, runtime):
        module = sys.modules.get("chatwall_engine")
        active = getattr(module, "_ACTIVE_INSTANCE", None) if module is not None else None
        expected = runtime.get("_engine_instance")
        if active is None or expected is None or active is not expected:
            return False
        getter = getattr(active, "get_runtime_api", None)
        try:
            return callable(getter) and getter() is not None
        except Exception:
            return False

    def _runtime_api(self):
        module = sys.modules.get("chatwall_engine")
        engine = getattr(module, "_ACTIVE_INSTANCE", None) if module is not None else None
        getter = getattr(engine, "get_runtime_api", None) if engine is not None else None
        runtime = getter() if callable(getter) else None
        if not isinstance(runtime, dict):
            raise RuntimeError("ChatWallEngine не загружен или Native Core не готов.")
        api_version = int(runtime.get("api_version", 0))
        if api_version != 1:
            raise RuntimeError("Неподдерживаемая версия Engine API: " + str(api_version))
        api = runtime.get("native_api")
        if not isinstance(api, dict):
            raise RuntimeError("ChatWallEngine native_api недоступен.")
        missing = [name for name in _REQUIRED_API if name not in api]
        if missing:
            raise RuntimeError("Engine API неполон; отсутствуют: " + ", ".join(missing))
        runtime = dict(runtime)
        runtime["_engine_instance"] = engine
        runtime["plugin_version"] = getattr(module, "__version__", "unknown")
        self.log("ENGINE: handshake OK; plugin=%s native=%s api=%s" % (
            runtime["plugin_version"], runtime.get("version", "unknown"), api_version
        ))
        return runtime

    def open_test(self):
        current = self.session
        if current is not None:
            try:
                if current.dialog.isShowing():
                    return
            except Exception:
                pass
            current.close()
            self.session = None

        session = None
        activity = None
        try:
            activity = self._activity()
            runtime = self._runtime_api()
            Dialog = _J("android.app.Dialog")
            LinearLayout = _J("android.widget.LinearLayout")
            Button = _J("android.widget.Button")
            TextView = _J("android.widget.TextView")
            TextureView = _J("android.view.TextureView")
            LayoutParams = _J("android.widget.LinearLayout$LayoutParams")

            dialog = Dialog(activity)
            dialog.setTitle(String("ChatWall Stress Test"))
            root = LinearLayout(activity)
            root.setOrientation(LinearLayout.VERTICAL)
            root.setPadding(16, 12, 16, 12)

            session = StressTestSession(self, runtime, dialog)
            session.status_view = TextView(activity)
            session.status_view.setTextSize(12)
            session.status_view.setText(String("Ожидание диагностической Surface…"))

            controls = LinearLayout(activity)
            controls.setOrientation(LinearLayout.HORIZONTAL)
            rerun = Button(activity)
            rerun.setText(String("Повторить Smoke"))
            rerun.setAllCaps(False)
            callback = _ButtonClick(lambda: session.enqueue(session._run_frame, "manual-repeat"))
            session.click_callbacks.append(callback)
            rerun.setOnClickListener(callback)
            texture_stress = Button(activity)
            texture_stress.setText(String("Texture Stress"))
            texture_stress.setAllCaps(False)
            texture_callback = _ButtonClick(session.request_texture_stress)
            session.click_callbacks.append(texture_callback)
            texture_stress.setOnClickListener(texture_callback)
            lifecycle_stress = Button(activity)
            lifecycle_stress.setText(String("Lifecycle Stress"))
            lifecycle_stress.setAllCaps(False)
            lifecycle_callback = _ButtonClick(session.request_lifecycle_stress)
            session.click_callbacks.append(lifecycle_callback)
            lifecycle_stress.setOnClickListener(lifecycle_callback)
            surface_recreate = Button(activity)
            surface_recreate.setText(String("SurfaceTexture Stress"))
            surface_recreate.setAllCaps(False)
            surface_recreate_callback = _ButtonClick(session.request_surface_texture_recreation_stress)
            session.click_callbacks.append(surface_recreate_callback)
            surface_recreate.setOnClickListener(surface_recreate_callback)
            controls.addView(rerun, LayoutParams(0, -2, 1.0))
            controls.addView(texture_stress, LayoutParams(0, -2, 1.0))
            controls.addView(lifecycle_stress, LayoutParams(0, -2, 1.0))
            controls.addView(surface_recreate, LayoutParams(0, -2, 1.0))

            lifecycle_soak_controls = LinearLayout(activity)
            lifecycle_soak_controls.setOrientation(LinearLayout.HORIZONTAL)
            lifecycle_soak = Button(activity)
            lifecycle_soak.setText(String("Lifecycle Soak · 12 раундов / 180с лимит"))
            lifecycle_soak.setAllCaps(False)
            lifecycle_soak_callback = _ButtonClick(session.request_lifecycle_soak)
            session.click_callbacks.append(lifecycle_soak_callback)
            lifecycle_soak.setOnClickListener(lifecycle_soak_callback)
            lifecycle_soak_controls.addView(lifecycle_soak, LayoutParams(-1, -2))

            lifecycle_texture_soak_controls = LinearLayout(activity)
            lifecycle_texture_soak_controls.setOrientation(LinearLayout.HORIZONTAL)
            lifecycle_texture_soak = Button(activity)
            lifecycle_texture_soak.setText(String("Lifecycle + Texture Soak · 12 раундов"))
            lifecycle_texture_soak.setAllCaps(False)
            lifecycle_texture_soak_callback = _ButtonClick(session.request_lifecycle_texture_soak)
            session.click_callbacks.append(lifecycle_texture_soak_callback)
            lifecycle_texture_soak.setOnClickListener(lifecycle_texture_soak_callback)
            lifecycle_texture_soak_controls.addView(lifecycle_texture_soak, LayoutParams(-1, -2))

            effects_controls = LinearLayout(activity)
            effects_controls.setOrientation(LinearLayout.HORIZONTAL)
            effects_stress = Button(activity)
            effects_stress.setText(String("Effects Stress"))
            effects_stress.setAllCaps(False)
            effects_callback = _ButtonClick(session.request_effects_stress)
            session.click_callbacks.append(effects_callback)
            effects_stress.setOnClickListener(effects_callback)
            effects_controls.addView(effects_stress, LayoutParams(0, -2, 1.0))
            multiconsumer_stress = Button(activity)
            multiconsumer_stress.setText(String("Multi-plugin"))
            multiconsumer_stress.setAllCaps(False)
            multiconsumer_callback = _ButtonClick(session.request_multiconsumer_stress)
            session.click_callbacks.append(multiconsumer_callback)
            multiconsumer_stress.setOnClickListener(multiconsumer_callback)
            effects_controls.addView(multiconsumer_stress, LayoutParams(0, -2, 1.0))

            soak_controls = LinearLayout(activity)
            soak_controls.setOrientation(LinearLayout.HORIZONTAL)
            soak_stress = Button(activity)
            soak_stress.setText(String("Soak · 4 раунда / 180с лимит"))
            soak_stress.setAllCaps(False)
            soak_callback = _ButtonClick(session.request_soak_stress)
            session.click_callbacks.append(soak_callback)
            soak_stress.setOnClickListener(soak_callback)
            soak_controls.addView(soak_stress, LayoutParams(-1, -2))

            texture_view = TextureView(activity)
            texture_view.setOpaque(True)
            texture_view.setSurfaceTextureListener(session.texture_callbacks)
            session.texture_view = texture_view
            session.activity = activity
            session.texture_parent = root
            session.texture_layout_params = LayoutParams(-1, 0, 1.0)

            egl_recovery_controls = LinearLayout(activity)
            egl_recovery_controls.setOrientation(LinearLayout.HORIZONTAL)
            egl_recovery_stress = Button(activity)
            egl_recovery_stress.setText(String("EGL Recovery · 120 проверок / 180с"))
            egl_recovery_stress.setAllCaps(False)
            egl_recovery_callback = _ButtonClick(session.request_egl_recovery_stress)
            session.click_callbacks.append(egl_recovery_callback)
            egl_recovery_stress.setOnClickListener(egl_recovery_callback)
            egl_recovery_controls.addView(egl_recovery_stress, LayoutParams(-1, -2))

            egl_recovery_extended_controls = LinearLayout(activity)
            egl_recovery_extended_controls.setOrientation(LinearLayout.HORIZONTAL)
            egl_recovery_extended = Button(activity)
            egl_recovery_extended.setText(String("EGL Recovery Extended · 10 мин"))
            egl_recovery_extended.setAllCaps(False)
            egl_recovery_extended_callback = _ButtonClick(session.request_egl_recovery_extended_stress)
            session.click_callbacks.append(egl_recovery_extended_callback)
            egl_recovery_extended.setOnClickListener(egl_recovery_extended_callback)
            egl_recovery_extended_controls.addView(egl_recovery_extended, LayoutParams(-1, -2))

            root.addView(controls, LayoutParams(-1, -2))

            context_recreate_controls = LinearLayout(activity)
            context_recreate_controls.setOrientation(LinearLayout.HORIZONTAL)
            context_recreate = Button(activity)
            context_recreate.setText(String("EGL Context Recreate · 3 цикла"))
            context_recreate.setAllCaps(False)
            context_recreate_callback = _ButtonClick(session.request_egl_context_recreate)
            session.click_callbacks.append(context_recreate_callback)
            context_recreate.setOnClickListener(context_recreate_callback)
            context_recreate_controls.addView(context_recreate, LayoutParams(-1, -2))

            root.addView(context_recreate_controls, LayoutParams(-1, -2))
            root.addView(lifecycle_soak_controls, LayoutParams(-1, -2))
            root.addView(lifecycle_texture_soak_controls, LayoutParams(-1, -2))
            root.addView(egl_recovery_controls, LayoutParams(-1, -2))
            root.addView(egl_recovery_extended_controls, LayoutParams(-1, -2))
            root.addView(effects_controls, LayoutParams(-1, -2))
            root.addView(soak_controls, LayoutParams(-1, -2))
            root.addView(texture_view, session.texture_layout_params)
            root.addView(session.status_view, LayoutParams(-1, -2))
            dialog.setContentView(root)
            dialog.setOnDismissListener(session.dismiss_callback)
            session.dialog = dialog
            self.session = session
            dialog.show()
            self.log_event(session.run_id, "UI", "Diagnostic window opened.")
        except Exception as error:
            if session is not None:
                session.close()
            self.log_exception("Stress Test open failed", error)
            try:
                from android.widget import Toast
                Toast.makeText(
                    activity if activity is not None else self.ctx,
                    String(str(error)), Toast.LENGTH_LONG,
                ).show()
            except Exception:
                pass

    def _open_logs_from_settings(self):
        try:
            self._show_logs_dialog(self._activity())
        except Exception as error:
            self.log_exception("Could not open log viewer", error)

    def on_plugin_load(self):
        self.ctx = ApplicationLoader.applicationContext
        self.log("ChatWallStressTest loaded; version=%s build=%s" % (
            __version__, __build_marker__,
        ))

    def on_plugin_unload(self):
        self.log("Plugin unload requested.")
        session = self.session
        self.session = None
        if session is not None:
            try:
                run_on_ui_thread(session.dialog.dismiss)
            except Exception:
                pass
            session.close()
        self.log("ChatWallStressTest unloaded.")

    def create_settings(self):
        return [
            Header(text="ChatWall Stress Test"),
            Text(
                text="Запустить Engine API / GLES Smoke",
                subtext="Изолированная Surface: renderer → EGL attach → texture upload → draw → present → cleanup. Требуется ChatWallEngine.",
                on_click=lambda *args: run_on_ui_thread(self.open_test),
            ),
            Divider(),
            Text(
                text="Просмотр технических логов",
                icon="msg_info",
                on_click=lambda *args: self._open_logs_from_settings(),
            ),
            Text(
                text="Скопировать все логи",
                icon="msg_copy",
                on_click=lambda *args: self._copy_logs(ApplicationLoader.applicationContext),
            ),
            Text(
                text="Скопировать последний отчёт",
                icon="msg_copy",
                on_click=lambda *args: self._copy_report(ApplicationLoader.applicationContext),
            ),
            Text(
                text="Сохранить логи в .log",
                icon="msg_gallery",
                on_click=lambda *args: self._save_logs(),
            ),
            Divider(),
            Text(
                text="Версия %s · сборка %s" % (__version__, __build_marker__),
            ),
        ]
