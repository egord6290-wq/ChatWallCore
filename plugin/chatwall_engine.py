# -*- coding: utf-8 -*-
"""ChatWallEngine — отдельный графический движок и диагностическая среда для плагинов ExteraGram/AyuGram."""
import base64
import io
import hashlib
import lzma
import os
import sys
import zipfile
import threading
import time
import traceback
from android.app import Activity, Dialog
from android.content import ClipData, DialogInterface, Intent
from android.graphics import Bitmap
from android.os import Build
from android.util import Log
from android.view import Gravity, SurfaceHolder, SurfaceView, View
from android.widget import FrameLayout, Button, LinearLayout, ScrollView, TextView
from client_utils import get_last_fragment
from java import dynamic_proxy
from java.lang import Class, Double, Float, Integer, Long, Runnable, String, Thread
from java.nio import ByteBuffer
from org.telegram.ui import LaunchActivity
from android_utils import run_on_ui_thread

OBJECT_CLASS = Class.forName(String("java.lang.Object"))
RUNNABLE_CLASS = Class.forName(String("java.lang.Runnable"))
STRING_CLASS = String.getClass()
INT_CLASS = Integer.TYPE
FLOAT_CLASS = Float.TYPE
DOUBLE_CLASS = Double.TYPE
LONG_CLASS = Long.TYPE
BYTEBUFFER_CLASS = Class.forName(String("java.nio.ByteBuffer"))

def _s32(value):
    """Convert an unsigned 32-bit value to Java's signed int range."""
    value = int(value) & 0xFFFFFFFF
    return value if value < 0x80000000 else value - 0x100000000


def _build_compact_diagnostic_log(lines, engine_version, build_marker, max_chars=9000):
    """Build a bounded, shareable Engine diagnostic summary from the in-memory log ring."""
    raw = [str(line) for line in lines]
    if not raw:
        return "ChatWallEngine: диагностические логи пусты."

    noise_prefixes = (
        "video bridge resume sample:",
        "video bridge rebind sample:",
        "video bridge dedicated handlerthread sample:",
        "video bridge surfacetexture passive sample:",
        "video bridge mediaplayer decoder metrics:",
        "mediaplayer playback telemetry:",
        "video bridge rgba frame presented:",
        "video bridge surfacetexture callback telemetry:",
    )
    important_markers = (
        "diagnostics engine plugin version",
        "diagnostics native runtime version",
        "diagnostics bound",
        "diagnostic stage:",
        "diagnostic worker:",
        "video picker:",
        "video bridge stage:",
        "video bridge source copied:",
        "video bridge metadata:",
        "mediaplayer prepared:",
        "mediaplayer playback summary:",
        "video bridge frame pipeline stats:",
        "video bridge visual motion metrics:",
        "video bridge pause/resume telemetry:",
        "video bridge listener rebind experiment:",
        "video bridge listener rebind result:",
        "video bridge dedicated handlerthread experiment:",
        "video bridge dedicated handlerthread result:",
        "video bridge surfacetexture single-poll trigger:",
        "video bridge surfacetexture single-poll result:",
        "video bridge surfacetexture polling result:",
        "video_texture_bridge",
        "surface attach/render failed",
        "renderer cleanup",
        "native diagnostics:",
        "cleanup verified",
        "egl attach",
        "egl detach",
        "egl-сессий",
        "surface:",
        "ui:",
        "traceback",
        "runtimeerror:",
        "exception:",
        "error",
        "fail",
        "pass",
        "успех:",
        "ошибка",
        "не удалось",
        "быстрая проверка egl",
        "расширенная gpu-регрессия",
        "runtime_lease_lifecycle",
        "scene_command_buffer",
        "render target pool",
        "resourceManager".lower(),
    )
    noisy_fields = (
        "decoder_metrics", "metrics", "listener_snapshot",
        "resume_decoder_metrics_samples", "samples", "rebind_samples",
        "resume_samples", "distinct_frame_samples",
        "listener_identities_before_resume", "listener_identities_after_resume",
    )
    selected = []
    seen = set()
    for line in raw:
        stripped = line.strip()
        lower = stripped.lower()
        if not stripped or any(lower.startswith(prefix) for prefix in noise_prefixes):
            continue
        if lower.startswith("file ") or (line.startswith("    ") and not lower.startswith("runtimeerror")):
            continue
        if not any(marker in lower for marker in important_markers):
            continue
        parts = stripped.split("; ")
        compact_parts = [parts[0]]
        for part in parts[1:]:
            key = part.split("=", 1)[0].strip().lower()
            if key in noisy_fields:
                continue
            compact_parts.append(part)
        compact = "; ".join(compact_parts)
        if "content://" in compact:
            compact = compact.split("content://", 1)[0] + "<source-uri-redacted>"
        if len(compact) > 1400:
            compact = compact[:1360] + " …[строка сокращена]"
        if compact not in seen:
            selected.append(compact)
            seen.add(compact)

    if not selected:
        selected = [line.strip()[:500] for line in raw[-12:] if line.strip()]

    header = [
        "ChatWallEngine — краткая диагностика",
        "Engine: " + str(engine_version),
        "Build: " + str(build_marker),
    ]
    max_chars = max(1200, int(max_chars))
    critical_markers = (
        "fail", "error", "runtimeerror", "traceback", " pass",
        "single-poll result", "pause/resume telemetry",
        "frame pipeline stats", "playback summary",
        "renderer cleanup", "cleanup verified",
        "diagnostics engine plugin version", "diagnostics native runtime version",
    )

    def render():
        omitted = max(0, len(raw) - len(selected))
        footer = "Строк в буфере: " + str(len(raw)) + "; включено: " + str(len(selected)) + "; пропущено/объединено: " + str(omitted)
        return "\n".join(header + selected + [footer])

    while len(render()) > max_chars and len(selected) > 1:
        removable = next(
            (index for index, line in enumerate(selected)
             if not any(marker in line.lower() for marker in critical_markers)),
            0,
        )
        selected.pop(removable)
    result = render()
    if len(result) > max_chars:
        result = result[:max_chars - 24] + "\n…[отчёт ограничен]"
    return result



from base_plugin import BasePlugin
from java import jclass
from android.widget import TextView
from org.telegram.messenger import ApplicationLoader, AndroidUtilities
from ui.settings import Divider, Header, Text

__id__ = "chatwall_engine"
__name__ = "ChatWallEngine"
__description__ = "Нативный GLES-движок и GPU API для плагинов"
__author__ = "@DeathSpank17"
__version__ = "0.48.6-mediacodec-production-loop-backend-build1"
__build_marker__ = "20261215-engine-mediacodec-production-loop-backend-034"
__min_version__ = "13.1.1"
__category__ = "libraries"
__icon__ = "ChatWallCorePlugins/0"

LOG_TAG = __id__
DIAGNOSTIC_VISUAL_HOLD_MS = 500
IMAGE_PICKER_REQUEST = 62019
VIDEO_PICKER_REQUEST = 62020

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


class EngineRuntimeFacade(object):
    """Typed, lease-scoped API. Reflection objects remain private to ChatWallEngine."""

    API_VERSION = 1
    API_REVISION = 4
    CAPABILITIES = {
        "api.typed_facade": True,
        "api.capability_flags": True,
        "renderer.consumer_leases": True,
        "renderer.serial_executor": True,
        "renderer.atomic_scene": True,
        "renderer.surface_recovery": True,
        "texture.upload_and_composite": True,
        "scene.persistent_layers": True,
        "scene.groups": True,
        "effects.gpu_chain": True,
        "shader.custom": True,
        "mask.channel_sampling": True,
        "video.texture_bridge": True,
        "video.mediacodec_loop_backend": True,
        "video.texture_bridge.diagnostics": True,
        "video.texture_bridge.playback_position_diagnostics": True,
        "asset_cache.adaptive_cpu_budget": True,
    }

    def __init__(self, engine, consumer_id, lease_id):
        self._engine = engine
        self.consumer_id = consumer_id
        self._lease_id = int(lease_id)
        self._renderers = set()
        self._video_engines = set()
        self._video_engine_renderers = {}
        self._video_sources = {}
        self._closed = False

    @property
    def capabilities(self):
        return dict(self.CAPABILITIES)

    def supports(self, name):
        return bool(self.CAPABILITIES.get(str(name), False))

    def _open(self):
        if self._closed:
            raise RuntimeError("Engine runtime lease is closed")

    def _renderer(self, value):
        self._open()
        value = self._id(value, "renderer_id")
        if value not in self._renderers:
            raise ValueError("renderer_id is not owned by this Consumer lease")
        return value

    def _method(self, group, name, *args):
        self._open()
        methods = getattr(self._engine, group)
        method = methods.get(name)
        if method is None:
            raise RuntimeError("Runtime capability is unavailable: " + name)
        return method.invoke(None, *args)

    @staticmethod
    def _unit(value, name):
        value = float(value)
        if value != value or abs(value) == float("inf") or value < 0.0 or value > 1.0:
            raise ValueError(name + " must be finite and in [0, 1]")
        return value

    @staticmethod
    def _id(value, name):
        if isinstance(value, bool):
            raise TypeError(name + " must be a positive integer")
        original = value
        value = int(value)
        if value <= 0 or float(original) != value:
            raise ValueError(name + " must be a positive integer")
        return value

    def create_renderer(self):
        self._open()
        value = int(self._method("_native_api", "create_renderer_for_lease",
                                 Integer(self._lease_id)))
        if value <= 0:
            raise RuntimeError("Unable to create leased renderer")
        self._renderers.add(value)
        return value

    def destroy_renderer(self, renderer_id):
        renderer_id = self._renderer(renderer_id)
        result = bool(self._method("_native_api", "destroy_renderer_for_lease",
                                   Integer(self._lease_id), Integer(renderer_id)))
        if result:
            self._renderers.discard(renderer_id)
        return result

    def attach_surface(self, renderer_id, surface, diagnostic_gles2=False):
        renderer_id = self._renderer(renderer_id)
        if surface is None:
            raise ValueError("surface must not be null")
        key = "attach_surface_gles2_diagnostic" if diagnostic_gles2 else "attach_surface"
        return self._method("_native_api", key, Integer(renderer_id), surface)

    def detach_surface(self, renderer_id):
        return self._method("_native_api", "detach_surface", Integer(self._renderer(renderer_id)))

    def recover_surface(self, renderer_id, surface):
        renderer_id = self._renderer(renderer_id)
        if surface is None:
            raise ValueError("surface must not be null")
        return self._method("_native_api", "recover_surface", Integer(renderer_id), surface)

    def create_texture(self, renderer_id):
        return self._method("_native_api", "create_texture", Integer(self._renderer(renderer_id)))

    def create_textures(self, renderer_id, count):
        count = self._id(count, "count")
        if count > 16:
            raise ValueError("count exceeds the 16-texture session limit")
        return self._method("_native_api", "create_textures",
                            Integer(self._renderer(renderer_id)), Integer(count))

    def create_render_target(self, renderer_id, width, height):
        width, height = self._id(width, "width"), self._id(height, "height")
        if width > 4096 or height > 4096 or width * height * 4 > 64 * 1024 * 1024:
            raise ValueError("render target exceeds the 4096 px / 64 MiB GPU limit")
        return self._method("_native_api", "create_render_target",
                            Integer(self._renderer(renderer_id)), Integer(width), Integer(height))

    def delete_texture(self, renderer_id, texture_id):
        return self._method("_native_api", "delete_texture",
                            Integer(self._renderer(renderer_id)), Long(self._id(texture_id, "texture_id")))

    def upload_bitmap(self, renderer_id, texture_id, bitmap):
        if bitmap is None:
            raise ValueError("bitmap must not be null")
        return self._method("_native_api", "upload_bitmap",
                            Integer(self._renderer(renderer_id)), Long(self._id(texture_id, "texture_id")), bitmap)

    def upload_rgba(self, renderer_id, texture_id, pixels, width, height):
        renderer_id = self._renderer(renderer_id)
        texture_id = self._id(texture_id, "texture_id")
        width, height = self._id(width, "width"), self._id(height, "height")
        if pixels is None or not pixels.isDirect():
            raise TypeError("pixels must be a direct ByteBuffer")
        required = width * height * 4
        if width > 8192 or height > 8192 or required > 64 * 1024 * 1024:
            raise ValueError("RGBA upload exceeds the 64 MiB limit")
        if int(pixels.remaining()) < required:
            raise ValueError("RGBA ByteBuffer is smaller than width * height * 4")
        return self._method("_native_api", "upload_texture", Integer(renderer_id),
                            Long(texture_id), pixels, Integer(width), Integer(height))

    def draw_fit(self, renderer_id, texture_id, x, y, width, height,
                 rotation=0.0, opacity=1.0, fit_mode=2):
        renderer_id = self._renderer(renderer_id)
        texture_id = self._id(texture_id, "texture_id")
        x, y, width, height, rotation = map(float, (x, y, width, height, rotation))
        opacity = self._unit(opacity, "opacity")
        fit_mode = int(fit_mode)
        if (fit_mode not in (0, 1, 2) or width <= 0 or height <= 0
                or x < 0 or y < 0 or x + width > 1 or y + height > 1
                or any(v != v or abs(v) == float("inf") for v in (x, y, width, height, rotation))):
            raise ValueError("invalid normalized layer geometry or fit_mode")
        return self._method("_native_api", "draw_fit", Integer(renderer_id), Long(texture_id),
                            Float(x), Float(y), Float(width), Float(height),
                            Float(rotation), Float(opacity), Integer(fit_mode))

    def graphics_available(self):
        return bool(self._method("_native_api", "graphics_available"))

    def graphics_version(self):
        return str(self._method("_native_api", "graphics_version"))

    def graphics_last_error(self):
        return str(self._method("_native_api", "graphics_last_error"))

    def session_state(self, renderer_id):
        return self._method("_native_api", "session_state", Integer(self._renderer(renderer_id)))

    def gles_context_info(self, renderer_id):
        return self._method("_native_api", "gles_context_info", Integer(self._renderer(renderer_id)))

    def draw_texture(self, renderer_id, texture_id):
        return self._method("_native_api", "draw_texture", Integer(self._renderer(renderer_id)),
                            Long(self._id(texture_id, "texture_id")))

    def draw_texture_tint(self, renderer_id, texture_id, rect, rotation, opacity, tint_rgba):
        renderer_id = self._renderer(renderer_id)
        texture_id = self._id(texture_id, "texture_id")
        if rect is None or len(rect) != 4 or tint_rgba is None or len(tint_rgba) != 4:
            raise ValueError("rect and tint_rgba must each contain four values")
        x, y, width, height = [float(v) for v in rect]
        rotation = float(rotation)
        opacity = self._unit(opacity, "opacity")
        tint = [self._unit(v, "tint channel") for v in tint_rgba]
        if (width <= 0 or height <= 0 or x < 0 or y < 0 or x + width > 1 or y + height > 1
                or any(v != v or abs(v) == float("inf") for v in (x, y, width, height, rotation))):
            raise ValueError("invalid normalized draw rectangle")
        return self._method("_native_api", "draw_texture_tint", Integer(renderer_id), Long(texture_id),
                            Float(x), Float(y), Float(width), Float(height), Float(rotation), Float(opacity),
                            Float(tint[0]), Float(tint[1]), Float(tint[2]), Float(tint[3]))

    def draw_texture_channels(self, renderer_id, texture_id, mask_texture_id,
                              channel_mode, mask_channel, rect, rotation, opacity, uv):
        renderer_id = self._renderer(renderer_id)
        texture_id = self._id(texture_id, "texture_id")
        mask_texture_id = int(mask_texture_id)
        if mask_texture_id < 0:
            raise ValueError("mask_texture_id must be zero or a positive integer")
        if rect is None or len(rect) != 4 or uv is None or len(uv) != 4:
            raise ValueError("rect and uv must each contain four values")
        x, y, width, height = [float(v) for v in rect]
        rotation = float(rotation)
        opacity = self._unit(opacity, "opacity")
        uv_values = [self._unit(v, "uv") for v in uv]
        if width <= 0 or height <= 0 or x < 0 or y < 0 or x + width > 1 or y + height > 1:
            raise ValueError("invalid normalized draw rectangle")
        if int(channel_mode) < 0 or int(mask_channel) < 0:
            raise ValueError("channel modes must be non-negative")
        return self._method("_native_api", "draw_channels", Integer(renderer_id), Long(texture_id),
                            Long(mask_texture_id), Integer(int(channel_mode)), Integer(int(mask_channel)),
                            Float(x), Float(y), Float(width), Float(height), Float(rotation), Float(opacity),
                            Float(uv_values[0]), Float(uv_values[1]), Float(uv_values[2]), Float(uv_values[3]))

    def blur_texture(self, renderer_id, texture_id, radius):
        radius = int(radius)
        if radius < 1 or radius > 24:
            raise ValueError("Gaussian blur radius must be 1..24")
        return self._method("_native_api", "blur_texture", Integer(self._renderer(renderer_id)),
                            Long(self._id(texture_id, "texture_id")), Integer(radius))

    def execute_effects(self, renderer_id, source_texture_id, output_texture_id,
                        pass_types, pass_parameters):
        renderer_id = self._renderer(renderer_id)
        source_texture_id = self._id(source_texture_id, "source_texture_id")
        output_texture_id = self._id(output_texture_id, "output_texture_id")
        if source_texture_id == output_texture_id or pass_types is None or pass_parameters is None:
            raise ValueError("effects require distinct textures and non-null pass arrays")
        if len(pass_types) < 1 or len(pass_types) > 8:
            raise ValueError("effects chain must contain 1..8 passes")
        return self._method("_native_api", "execute_effects", Integer(renderer_id),
                            Long(source_texture_id), Long(output_texture_id), pass_types, pass_parameters)

    def register_custom_shader(self, renderer_id, shader_id, revision, gles2_source,
                              gles3_source, parameter_names, parameter_types,
                              defaults, minimums, maximums, integer_defaults,
                              integer_minimums, integer_maximums, parameter_flags):
        renderer_id = self._renderer(renderer_id)
        if not shader_id or not gles2_source or not gles3_source:
            raise ValueError("shader ID and both GLES shader sources are required")
        revision = self._id(revision, "revision")
        arrays = (parameter_names, parameter_types, defaults, minimums, maximums,
                  integer_defaults, integer_minimums, integer_maximums, parameter_flags)
        if any(value is None for value in arrays) or len(parameter_names) > 32:
            raise ValueError("custom shader parameter arrays are invalid")
        count = len(parameter_names)
        if any(len(value) != count for value in arrays[1:]):
            raise ValueError("custom shader parameter arrays must have matching lengths")
        return self._method("_native_api", "register_custom_shader", Integer(renderer_id),
                            String(shader_id), Integer(revision), String(gles2_source), String(gles3_source),
                            parameter_names, parameter_types, defaults, minimums, maximums,
                            integer_defaults, integer_minimums, integer_maximums, parameter_flags)

    def has_custom_shader(self, renderer_id, shader_id, revision):
        return self._method("_native_api", "has_custom_shader", Integer(self._renderer(renderer_id)),
                            Long(self._id(shader_id, "shader_id")), Integer(self._id(revision, "revision")))

    def unregister_custom_shader(self, renderer_id, shader_id):
        return self._method("_native_api", "unregister_custom_shader", Integer(self._renderer(renderer_id)),
                            Long(self._id(shader_id, "shader_id")))

    def execute_custom_shader(self, renderer_id, source_texture_id, output_texture_id,
                              shader_id, revision, parameter_types, float_values, integer_values):
        renderer_id = self._renderer(renderer_id)
        source_texture_id = self._id(source_texture_id, "source_texture_id")
        output_texture_id = self._id(output_texture_id, "output_texture_id")
        if source_texture_id == output_texture_id or parameter_types is None:
            raise ValueError("custom shader requires distinct textures and parameter arrays")
        if float_values is None or integer_values is None:
            raise ValueError("custom shader value arrays must not be null")
        return self._method("_native_api", "execute_custom_shader", Integer(renderer_id),
                            Long(source_texture_id), Long(output_texture_id),
                            Long(self._id(shader_id, "shader_id")), Integer(self._id(revision, "revision")),
                            parameter_types, float_values, integer_values)

    def scene_layer_add(self, renderer_id, texture_id, x, y, width, height,
                        rotation=0.0, opacity=1.0, fit_mode=2):
        renderer_id = self._renderer(renderer_id)
        texture_id = self._id(texture_id, "texture_id")
        x, y, width, height, rotation = [float(v) for v in (x, y, width, height, rotation)]
        opacity = self._unit(opacity, "opacity")
        fit_mode = int(fit_mode)
        if (width <= 0 or height <= 0 or x < 0 or y < 0 or x + width > 1 or y + height > 1
                or fit_mode not in (0, 1, 2)
                or any(v != v or abs(v) == float("inf") for v in (x, y, width, height, rotation))):
            raise ValueError("invalid persistent scene layer geometry")
        return int(self._method("_native_api", "scene_layer_add", Integer(renderer_id), Long(texture_id),
                                Double(x), Double(y), Double(width), Double(height),
                                Double(rotation), Double(opacity), Integer(fit_mode)))

    def scene_layer_update(self, renderer_id, layer_id, x, y, width, height,
                           rotation=0.0, opacity=1.0, fit_mode=2):
        renderer_id = self._renderer(renderer_id)
        layer_id = self._id(layer_id, "layer_id")
        x, y, width, height, rotation = [float(v) for v in (x, y, width, height, rotation)]
        opacity = self._unit(opacity, "opacity")
        fit_mode = int(fit_mode)
        if (width <= 0 or height <= 0 or x < 0 or y < 0 or x + width > 1 or y + height > 1
                or fit_mode not in (0, 1, 2)
                or any(v != v or abs(v) == float("inf") for v in (x, y, width, height, rotation))):
            raise ValueError("invalid persistent scene layer geometry")
        return bool(self._method("_native_api", "scene_layer_update", Integer(renderer_id), Integer(layer_id),
                                 Double(x), Double(y), Double(width), Double(height),
                                 Double(rotation), Double(opacity), Integer(fit_mode)))

    def scene_layer_set_order(self, renderer_id, layer_id, order):
        return bool(self._method("_native_api", "scene_layer_set_order", Integer(self._renderer(renderer_id)),
                                 Integer(self._id(layer_id, "layer_id")), Integer(int(order))))

    def scene_layer_remove(self, renderer_id, layer_id):
        return bool(self._method("_native_api", "scene_layer_remove", Integer(self._renderer(renderer_id)),
                                 Integer(self._id(layer_id, "layer_id"))))

    def scene_group_add(self, renderer_id, parent_group_id=0, order=0, opacity=1.0, visible=True):
        opacity = self._unit(opacity, "opacity")
        return int(self._method("_native_api", "scene_group_add", Integer(self._renderer(renderer_id)),
                                Integer(int(parent_group_id)), Integer(int(order)), Double(opacity),
                                Integer(1 if visible else 0)))

    def scene_group_update(self, renderer_id, group_id, order, opacity=1.0, visible=True):
        opacity = self._unit(opacity, "opacity")
        return bool(self._method("_native_api", "scene_group_update", Integer(self._renderer(renderer_id)),
                                 Integer(self._id(group_id, "group_id")), Integer(int(order)), Double(opacity),
                                 Integer(1 if visible else 0)))

    def scene_group_set_parent(self, renderer_id, group_id, parent_group_id):
        return bool(self._method("_native_api", "scene_group_set_parent", Integer(self._renderer(renderer_id)),
                                 Integer(self._id(group_id, "group_id")), Integer(int(parent_group_id))))

    def scene_layer_set_group(self, renderer_id, layer_id, group_id):
        return bool(self._method("_native_api", "scene_layer_set_group", Integer(self._renderer(renderer_id)),
                                 Integer(self._id(layer_id, "layer_id")), Integer(int(group_id))))

    def scene_group_remove(self, renderer_id, group_id):
        return bool(self._method("_native_api", "scene_group_remove", Integer(self._renderer(renderer_id)),
                                 Integer(self._id(group_id, "group_id"))))

    def scene_group_count(self, renderer_id):
        return int(self._method("_native_api", "scene_group_count", Integer(self._renderer(renderer_id))))

    def scene_layer_count(self, renderer_id):
        return int(self._method("_native_api", "scene_layer_count", Integer(self._renderer(renderer_id))))

    def scene_clear(self, renderer_id):
        return int(self._method("_native_api", "scene_clear", Integer(self._renderer(renderer_id))))

    def scene_render(self, renderer_id, clear_rgba):
        if clear_rgba is None or len(clear_rgba) != 4:
            raise ValueError("clear_rgba must contain four channels")
        rgba = [self._unit(v, "clear channel") for v in clear_rgba]
        return self._method("_native_api", "scene_render", Integer(self._renderer(renderer_id)),
                            Double(rgba[0]), Double(rgba[1]), Double(rgba[2]), Double(rgba[3]))

    def frame_begin(self, renderer_id, clear_rgba):
        if clear_rgba is None or len(clear_rgba) != 4:
            raise ValueError("clear_rgba must contain four channels")
        rgba = [self._unit(v, "clear channel") for v in clear_rgba]
        return self._method("_native_api", "frame_begin", Integer(self._renderer(renderer_id)),
                            Float(rgba[0]), Float(rgba[1]), Float(rgba[2]), Float(rgba[3]))

    def frame_end(self, renderer_id):
        return self._method("_native_api", "frame_end", Integer(self._renderer(renderer_id)))

    def render_scene(self, renderer_id, clear_rgba, texture_ids, layer_data, fit_modes):
        renderer_id = self._renderer(renderer_id)
        if clear_rgba is None or len(clear_rgba) != 4:
            raise ValueError("clear_rgba must contain four channels")
        if texture_ids is None or layer_data is None or fit_modes is None:
            raise ValueError("scene arrays must not be null")
        count = len(texture_ids)
        if count < 1 or count > 16 or len(layer_data) != count * 6 or len(fit_modes) != count:
            raise ValueError("scene requires 1..16 textures, six floats per layer and one fit mode per layer")
        rgba = [self._unit(v, "clear channel") for v in clear_rgba]
        for i in range(count):
            self._id(texture_ids[i], "texture_id")
            offset = i * 6
            x, y, w, h, angle, opacity = [float(layer_data[offset + j]) for j in range(6)]
            self._unit(opacity, "layer opacity")
            if (w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > 1 or y + h > 1
                    or int(fit_modes[i]) not in (0, 1, 2)
                    or any(v != v or abs(v) == float("inf") for v in (x, y, w, h, angle))):
                raise ValueError("invalid scene layer at index " + str(i))
        return self._method("_native_api", "render_scene", Integer(renderer_id),
                            Float(rgba[0]), Float(rgba[1]), Float(rgba[2]), Float(rgba[3]),
                            texture_ids, layer_data, fit_modes)

    def create_video_engine(self, renderer_id):
        video_id = int(self._method("_chatwall_video_class", "createForLease",
                                    Integer(self._lease_id), Integer(self._renderer(renderer_id))))
        if video_id <= 0:
            raise RuntimeError("Unable to create a VideoEngine for this renderer lease")
        self._video_engines.add(video_id)
        self._video_engine_renderers[video_id] = self._renderer(renderer_id)
        return video_id

    def create_media_codec_video_engine(self, renderer_id):
        video_id = int(self._method("_chatwall_video_class", "createMediaCodecForLease",
                                    Integer(self._lease_id), Integer(self._renderer(renderer_id))))
        if video_id <= 0:
            raise RuntimeError("Unable to create a MediaCodec VideoEngine for this renderer lease")
        self._video_engines.add(video_id)
        self._video_engine_renderers[video_id] = self._renderer(renderer_id)
        return video_id

    def create_video_source(self, renderer_id, width, height):
        width, height = self._id(width, "width"), self._id(height, "height")
        if width > 4096 or height > 4096 or width * height * 4 > 64 * 1024 * 1024:
            raise ValueError("video output exceeds the 4096 px / 64 MiB GPU limit")
        return self._method("_chatwall_video_class", "createSource",
                            Integer(self._renderer(renderer_id)), Integer(width), Integer(height))

    def update_video_source(self, renderer_id, source_id):
        return self._method("_chatwall_video_class", "updateSource",
                            Integer(self._renderer(renderer_id)),
                            Long(self._id(source_id, "source_id")))

    def delete_video_source(self, renderer_id, source_id):
        renderer_id = self._renderer(renderer_id)
        source_id = self._id(source_id, "source_id")
        result = self._method("_chatwall_video_class", "deleteSource",
                              Integer(renderer_id), Long(source_id))
        for video_id, bound_source in list(self._video_sources.items()):
            if bound_source == source_id and self._video_engine_renderers.get(video_id) == renderer_id:
                self._video_sources.pop(video_id, None)
        return result

    def create_video_session_from_source(self, video_engine_id, path, source_id,
                                         prepared=None, size_changed=None, error=None,
                                         frame_available=None, volume=1.0):
        if not path:
            raise ValueError("video path must not be empty")
        volume = float(volume)
        if volume != volume or abs(volume) == float("inf") or volume < 0 or volume > 1:
            raise ValueError("volume must be finite and in [0, 1]")
        video_engine_id = self._id(video_engine_id, "video_engine_id")
        if video_engine_id not in self._video_engines:
            raise ValueError("video_engine_id is not owned by this Consumer lease")
        source_id = self._id(source_id, "source_id")
        created = self._method("_chatwall_video_class", "createSessionFromSource",
                               Integer(video_engine_id), String(path), Long(source_id),
                               prepared, size_changed, error, frame_available, Double(volume))
        if bool(created):
            self._video_sources[video_engine_id] = source_id
        return created

    def create_media_codec_video_session_from_source(self, video_engine_id, path, source_id,
                                                       prepared=None, error=None, frame_available=None):
        if not path:
            raise ValueError("video path must not be empty")
        video_engine_id = self._id(video_engine_id, "video_engine_id")
        if video_engine_id not in self._video_engines:
            raise ValueError("video_engine_id is not owned by this Consumer lease")
        source_id = self._id(source_id, "source_id")
        if prepared is None or error is None or frame_available is None:
            raise ValueError("MediaCodec prepared, error and frame callbacks are required")
        created = self._method("_chatwall_video_class", "createMediaCodecSessionFromSource",
                               Integer(video_engine_id), String(path), Long(source_id),
                               prepared, error, frame_available)
        if bool(created):
            self._video_sources[video_engine_id] = source_id
        return created

    def video_media_codec_info(self, video_engine_id):
        video_engine_id = self._id(video_engine_id, "video_engine_id")
        if video_engine_id not in self._video_engines:
            raise ValueError("video_engine_id is not owned by this Consumer lease")
        return self._method("_chatwall_video_class", "videoCodecInfo", Integer(video_engine_id))

    def video_media_codec_stats(self, video_engine_id):
        video_engine_id = self._id(video_engine_id, "video_engine_id")
        if video_engine_id not in self._video_engines:
            raise ValueError("video_engine_id is not owned by this Consumer lease")
        return self._method("_chatwall_video_class", "videoCodecStats", Integer(video_engine_id))

    def video_media_codec_error(self, video_engine_id):
        video_engine_id = self._id(video_engine_id, "video_engine_id")
        if video_engine_id not in self._video_engines:
            raise ValueError("video_engine_id is not owned by this Consumer lease")
        return str(self._method("_chatwall_video_class", "videoCodecError", Integer(video_engine_id)))

    def video_media_codec_control(self, action, video_engine_id):
        methods = {"pause": "videoCodecPause", "resume": "videoCodecResume",
                   "destroy": "videoCodecDestroy"}
        if action not in methods:
            raise ValueError("unsupported MediaCodec video action")
        video_engine_id = self._id(video_engine_id, "video_engine_id")
        if video_engine_id not in self._video_engines:
            raise ValueError("video_engine_id is not owned by this Consumer lease")
        result = self._method("_chatwall_video_class", methods[action], Integer(video_engine_id))
        if action == "destroy":
            self._video_engines.discard(video_engine_id)
            self._video_engine_renderers.pop(video_engine_id, None)
            self._video_sources.pop(video_engine_id, None)
        return result

    def video_on_prepared(self, video_engine_id, width, height):
        video_engine_id = self._id(video_engine_id, "video_engine_id")
        if video_engine_id not in self._video_engines:
            raise ValueError("video_engine_id is not owned by this Consumer lease")
        width, height = self._id(width, "width"), self._id(height, "height")
        return self._method("_chatwall_video_class", "onPrepared",
                            Integer(video_engine_id), Integer(width), Integer(height))

    def video_mark_error(self, video_engine_id):
        video_engine_id = self._id(video_engine_id, "video_engine_id")
        if video_engine_id not in self._video_engines:
            raise ValueError("video_engine_id is not owned by this Consumer lease")
        return self._method("_chatwall_video_class", "markError", Integer(video_engine_id))

    def video_source_stats(self, video_engine_id):
        """Read-only video pipeline counters; Future.get() belongs on a worker thread."""
        video_engine_id = self._id(video_engine_id, "video_engine_id")
        if video_engine_id not in self._video_engines:
            raise ValueError("video_engine_id is not owned by this Consumer lease")
        source_id = self._video_sources.get(video_engine_id)
        renderer_id = self._video_engine_renderers.get(video_engine_id)
        if source_id is None or renderer_id is None:
            raise RuntimeError("video source diagnostics are unavailable before session binding")
        return self._method("_native_api", "video_source_stats",
                            Integer(self._renderer(renderer_id)), Long(source_id))

    def video_frame_listener_stats(self, video_engine_id):
        """Read-only MediaPlayer/SurfaceTexture callback counters for this leased session."""
        video_engine_id = self._id(video_engine_id, "video_engine_id")
        if video_engine_id not in self._video_engines:
            raise ValueError("video_engine_id is not owned by this Consumer lease")
        return self._method("_chatwall_video_class", "videoFrameListenerStats",
                            Integer(video_engine_id))

    def bitmap_upload_stats(self):
        return str(self._method("_native_api", "bitmap_upload_stats"))

    def video_control(self, action, video_engine_id):
        methods = {"start": "start", "pause": "pause", "resume": "resume",
                   "release": "release", "destroy": "destroy"}
        if action not in methods:
            raise ValueError("unsupported video action")
        video_engine_id = self._id(video_engine_id, "video_engine_id")
        if video_engine_id not in self._video_engines:
            raise ValueError("video_engine_id is not owned by this Consumer lease")
        result = self._method("_chatwall_video_class", methods[action], Integer(video_engine_id))
        if action == "destroy":
            self._video_engines.discard(video_engine_id)
            self._video_engine_renderers.pop(video_engine_id, None)
            self._video_sources.pop(video_engine_id, None)
        return result

    def asset_assign(self, chat_id, cache_key):
        if not chat_id or not cache_key:
            raise ValueError("chat_id and cache_key are required")
        return int(self._method("_asset_api", "assign", String(chat_id), String(cache_key)))

    def asset_remove_assignment(self, chat_id):
        if not chat_id:
            raise ValueError("chat_id must not be empty")
        return self._method("_asset_api", "remove_assignment", String(chat_id))

    def asset_activate(self, chat_id, generation):
        if not chat_id:
            raise ValueError("chat_id must not be empty")
        return int(self._method("_asset_api", "activate", String(chat_id),
                                Long(self._id(generation, "generation"))))

    def asset_deactivate(self, chat_id, generation, lease_token):
        if not chat_id:
            raise ValueError("chat_id must not be empty")
        return bool(self._method("_asset_api", "deactivate", String(chat_id),
                                 Long(self._id(generation, "generation")),
                                 Long(self._id(lease_token, "lease_token"))))

    def asset_preload(self, chat_id, cache_key, generation, priority, decoder):
        if not chat_id or not cache_key or decoder is None:
            raise ValueError("chat_id, cache_key and Java Callable decoder are required")
        if int(priority) not in (0, 1, 2):
            raise ValueError("priority must be 0, 1 or 2")
        return bool(self._method("_asset_api", "preload", String(chat_id), String(cache_key),
                                 Long(self._id(generation, "generation")),
                                 Integer(int(priority)), decoder))

    def asset_get(self, cache_key):
        if not cache_key:
            raise ValueError("cache_key must not be empty")
        return self._method("_asset_api", "get", String(cache_key))

    def asset_state(self, cache_key):
        if not cache_key:
            raise ValueError("cache_key must not be empty")
        return int(self._method("_asset_api", "state", String(cache_key)))

    def asset_failure(self, cache_key):
        if not cache_key:
            raise ValueError("cache_key must not be empty")
        return self._method("_asset_api", "failure", String(cache_key))

    def asset_invalidate(self, cache_key):
        if not cache_key:
            raise ValueError("cache_key must not be empty")
        return self._method("_asset_api", "invalidate", String(cache_key))

    def asset_stats(self):
        return str(self._method("_asset_api", "stats"))

    def resource_stats(self):
        return str(self._method("_native_api", "lease_stats"))

    def close(self):
        if self._closed:
            return False
        self._closed = True
        try:
            released = bool(self._engine._native_api["release_lease"].invoke(
                None, Integer(self._lease_id)))
            self._engine.log("RUNTIME_LEASE_RELEASED: owner=" + self.consumer_id
                             + "; released=" + str(released)
                             + "; " + str(self._engine._native_api["lease_stats"].invoke(None)))
            return released
        finally:
            self._renderers.clear()
            self._video_engines.clear()
            self._video_engine_renderers.clear()
            self._video_sources.clear()
            if self._engine._runtime_facades.get(self.consumer_id) is self:
                self._engine._runtime_facades.pop(self.consumer_id, None)

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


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
        self._asset_api = {}
        self._runtime_facades = {}
        self._memory_callbacks = None
        self._activity_callbacks = None
        self._application = None
        self._resumed_activity_ids = set()
        self._diagnostics = ChatWallEngineDiagnostics(self)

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
                "createForRenderer": core.getDeclaredMethod("createVideoEngineForRenderer", Integer.TYPE),
                "createForLease": core.getDeclaredMethod("createVideoEngineForLease", Integer.TYPE, Integer.TYPE),
                "createSessionFromSource": core.getDeclaredMethod("videoCreateSessionFromSource", Integer.TYPE, STRING_CLASS, Long.TYPE, OBJECT_CLASS, OBJECT_CLASS, OBJECT_CLASS, RUNNABLE_CLASS, Double.TYPE),
                "createMediaCodecForLease": core.getDeclaredMethod("createMediaCodecVideoEngineForLease", Integer.TYPE, Integer.TYPE),
                "createMediaCodecSessionFromSource": core.getDeclaredMethod("videoCodecCreateSessionFromSource", Integer.TYPE, STRING_CLASS, Long.TYPE, RUNNABLE_CLASS, RUNNABLE_CLASS, RUNNABLE_CLASS),
                "videoCodecPause": core.getDeclaredMethod("videoCodecPause", Integer.TYPE),
                "videoCodecResume": core.getDeclaredMethod("videoCodecResume", Integer.TYPE),
                "videoCodecInfo": core.getDeclaredMethod("videoCodecInfo", Integer.TYPE),
                "videoCodecStats": core.getDeclaredMethod("videoCodecStats", Integer.TYPE),
                "videoCodecError": core.getDeclaredMethod("videoCodecError", Integer.TYPE),
                "videoCodecDestroy": core.getDeclaredMethod("videoCodecDestroy", Integer.TYPE),
                "createSource": core.getDeclaredMethod("nativeVideoSourceCreate", Integer.TYPE, Integer.TYPE, Integer.TYPE),
                "updateSource": core.getDeclaredMethod("nativeVideoSourceUpdate", Integer.TYPE, Long.TYPE),
                "deleteSource": core.getDeclaredMethod("nativeVideoSourceDelete", Integer.TYPE, Long.TYPE),
                "create": core.getDeclaredMethod("createVideoEngine"),
                "createSession": core.getDeclaredMethod("videoCreateSession", Integer.TYPE, String, Object, Object, Object, Object, Double.TYPE),
                "start": core.getDeclaredMethod("videoStart", Integer.TYPE),
                "onPrepared": core.getDeclaredMethod("videoOnPrepared", Integer.TYPE, Integer.TYPE, Integer.TYPE),
                "markError": core.getDeclaredMethod("videoMarkError", Integer.TYPE),
                "release": core.getDeclaredMethod("videoRelease", Integer.TYPE),
                "pause": core.getDeclaredMethod("videoPause", Integer.TYPE),
                "resume": core.getDeclaredMethod("videoResume", Integer.TYPE),
                "videoFrameListenerStats": core.getDeclaredMethod("videoFrameListenerStats", Integer.TYPE),
                "destroy": core.getDeclaredMethod("videoDestroy", Integer.TYPE),
            }
            for method in video_api.values():
                method.setAccessible(True)
            self._chatwall_core_loader = loader
            self._chatwall_core_class = core
            self._chatwall_video_class = video_api

            native_api = {
                "create_renderer": core.getDeclaredMethod("createNativeRenderer"),
                "acquire_lease": core.getDeclaredMethod("acquireRuntimeLease", String),
                "create_renderer_for_lease": core.getDeclaredMethod("createNativeRendererForLease", Integer.TYPE),
                "destroy_renderer_for_lease": core.getDeclaredMethod("destroyNativeRendererForLease", Integer.TYPE, Integer.TYPE),
                "release_lease": core.getDeclaredMethod("releaseRuntimeLease", Integer.TYPE),
                "lease_stats": core.getDeclaredMethod("runtimeLeaseStats"),
                "render_scene": core.getDeclaredMethod("nativeRenderScene", Integer.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, _J("[J"), _J("[F"), _J("[I")),
                "graphics_available": core.getDeclaredMethod("nativeGraphicsAvailable"),
                "graphics_version": core.getDeclaredMethod("nativeGraphicsVersion"),
                "graphics_last_error": core.getDeclaredMethod("nativeGraphicsLastError"),
                "session_state": core.getDeclaredMethod("nativeGetSessionState", Integer.TYPE),
                "gles_context_info": core.getDeclaredMethod("nativeGetGlesContextInfo", Integer.TYPE),
                "video_source_stats": core.getDeclaredMethod("nativeVideoSourceStats", Integer.TYPE, Long.TYPE),
                "scene_layer_add": core.getDeclaredMethod("nativeSceneLayerAdd", Integer.TYPE, Long.TYPE, Double.TYPE, Double.TYPE, Double.TYPE, Double.TYPE, Double.TYPE, Double.TYPE, Integer.TYPE),
                "scene_layer_update": core.getDeclaredMethod("nativeSceneLayerUpdate", Integer.TYPE, Integer.TYPE, Double.TYPE, Double.TYPE, Double.TYPE, Double.TYPE, Double.TYPE, Double.TYPE, Integer.TYPE),
                "scene_layer_set_order": core.getDeclaredMethod("nativeSceneLayerSetOrder", Integer.TYPE, Integer.TYPE, Integer.TYPE),
                "scene_layer_remove": core.getDeclaredMethod("nativeSceneLayerRemove", Integer.TYPE, Integer.TYPE),
                "scene_group_add": core.getDeclaredMethod("nativeSceneGroupAdd", Integer.TYPE, Integer.TYPE, Integer.TYPE, Double.TYPE, Integer.TYPE),
                "scene_group_update": core.getDeclaredMethod("nativeSceneGroupUpdate", Integer.TYPE, Integer.TYPE, Integer.TYPE, Double.TYPE, Integer.TYPE),
                "scene_group_set_parent": core.getDeclaredMethod("nativeSceneGroupSetParent", Integer.TYPE, Integer.TYPE, Integer.TYPE),
                "scene_layer_set_group": core.getDeclaredMethod("nativeSceneLayerSetGroup", Integer.TYPE, Integer.TYPE, Integer.TYPE),
                "scene_group_remove": core.getDeclaredMethod("nativeSceneGroupRemove", Integer.TYPE, Integer.TYPE),
                "scene_group_count": core.getDeclaredMethod("nativeSceneGroupCount", Integer.TYPE),
                "scene_layer_count": core.getDeclaredMethod("nativeSceneLayerCount", Integer.TYPE),
                "scene_clear": core.getDeclaredMethod("nativeSceneClear", Integer.TYPE),
                "scene_render": core.getDeclaredMethod("nativeSceneRender", Integer.TYPE, Double.TYPE, Double.TYPE, Double.TYPE, Double.TYPE),
                "available": core.getDeclaredMethod("nativeGraphicsAvailable"),
                "load_library": core.getDeclaredMethod("nativeGraphicsLoadFromPath", String),
                "version": core.getDeclaredMethod("nativeGraphicsVersion"),
                "last_error": core.getDeclaredMethod("nativeGraphicsLastError"),
                "attach_surface": core.getDeclaredMethod("nativeAttachSurface", Integer.TYPE, Object),
                "attach_surface_gles2_diagnostic": core.getDeclaredMethod("nativeAttachSurfaceGles2Diagnostic", Integer.TYPE, Object),
                "session_state": core.getDeclaredMethod("nativeGetSessionState", Integer.TYPE),
                "get_gles_context_info": core.getDeclaredMethod("nativeGetGlesContextInfo", Integer.TYPE),
                "recover_surface": core.getDeclaredMethod("nativeRecoverSurface", Integer.TYPE, Object),
                "create_texture": core.getDeclaredMethod("nativeCreateTexture", Integer.TYPE),
                "create_render_target": core.getDeclaredMethod("nativeRenderTargetCreate", Integer.TYPE, Integer.TYPE, Integer.TYPE),
                "draw_texture": core.getDeclaredMethod("nativeDrawTexture", Integer.TYPE, Long.TYPE),
                "delete_texture": core.getDeclaredMethod("nativeDeleteTexture", Integer.TYPE, Long.TYPE),
                "create_textures": core.getDeclaredMethod("nativeCreateTextures", Integer.TYPE, Integer.TYPE),
                "upload_bitmap": core.getDeclaredMethod("nativeUploadBitmapTexture", Integer.TYPE, Long.TYPE, Object),
                "bitmap_upload_stats": core.getDeclaredMethod("nativeGetBitmapUploadStats"),
                "upload_texture": core.getDeclaredMethod("nativeUploadTexture", Integer.TYPE, Long.TYPE, _J("java.nio.ByteBuffer"), Integer.TYPE, Integer.TYPE),
                "blur_texture": core.getDeclaredMethod("nativeBlurTexture", Integer.TYPE, Long.TYPE, Integer.TYPE),
                "execute_effects": core.getDeclaredMethod("nativeExecuteEffects", Integer.TYPE, Long.TYPE, Long.TYPE, _J("[I"), _J("[F")),
                "register_custom_shader": core.getDeclaredMethod("nativeRegisterCustomShader", Integer.TYPE, String, Integer.TYPE, String, String, _J("[Ljava.lang.String;"), _J("[I"), _J("[F"), _J("[F"), _J("[F"), _J("[I"), _J("[I"), _J("[I"), _J("[I")),
                "has_custom_shader": core.getDeclaredMethod("nativeHasCustomShader", Integer.TYPE, Long.TYPE, Integer.TYPE),
                "unregister_custom_shader": core.getDeclaredMethod("nativeUnregisterCustomShader", Integer.TYPE, Long.TYPE),
                "execute_custom_shader": core.getDeclaredMethod("nativeExecuteCustomShader", Integer.TYPE, Long.TYPE, Long.TYPE, Long.TYPE, Integer.TYPE, _J("[I"), _J("[F"), _J("[I")),
                "frame_begin": core.getDeclaredMethod("nativeFrameBegin", Integer.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE),
                "draw_fit": core.getDeclaredMethod("nativeDrawTextureRegionFit", Integer.TYPE, Long.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Integer.TYPE),
                "draw_texture_tint": core.getDeclaredMethod("nativeDrawTextureRegionTint", Integer.TYPE, Long.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE),
                "draw_channels": core.getDeclaredMethod("nativeDrawTextureRegionChannels", Integer.TYPE, Long.TYPE, Long.TYPE, Integer.TYPE, Integer.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE, Float.TYPE),
                "frame_end": core.getDeclaredMethod("nativeFrameEnd", Integer.TYPE),
                "detach_surface": core.getDeclaredMethod("nativeDetachSurface", Integer.TYPE),
                "destroy_renderer": core.getDeclaredMethod("nativeDestroyRenderer", Integer.TYPE),
            }
            for method in native_api.values():
                method.setAccessible(True)
            callable_class = _J("java.util.concurrent.Callable")
            asset_api = {
                "assign": core.getDeclaredMethod("assetAssign", String, String),
                "remove_assignment": core.getDeclaredMethod("assetRemoveAssignment", String),
                "activate": core.getDeclaredMethod("assetActivate", String, Long.TYPE),
                "deactivate": core.getDeclaredMethod("assetDeactivate", String, Long.TYPE, Long.TYPE),
                "preload": core.getDeclaredMethod("assetPreload", String, String, Long.TYPE, Integer.TYPE, callable_class),
                "get": core.getDeclaredMethod("assetGet", String),
                "state": core.getDeclaredMethod("assetState", String),
                "failure": core.getDeclaredMethod("assetFailure", String),
                "invalidate": core.getDeclaredMethod("assetInvalidate", String),
                "set_cpu_budget": core.getDeclaredMethod("assetSetCpuBudget", Long.TYPE),
                "trim_memory": core.getDeclaredMethod("assetTrimMemory", Integer.TYPE),
                "on_foreground": core.getDeclaredMethod("assetOnForeground"),
                "on_background": core.getDeclaredMethod("assetOnBackground"),
                "stats": core.getDeclaredMethod("assetCacheStats"),
            }
            for method in asset_api.values():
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
            self._asset_api = asset_api
            self.log("ASSET_CACHE_CONFIG: adaptive CPU budget; " + str(asset_api["stats"].invoke(None)))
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
            self._asset_api = {}
            self.log("Не удалось загрузить графическое ядро ChatWallEngine: " + str(e))

    def get_runtime_api(self, consumer_id=None):
        if not self._native_core_ready:
            return None
        if consumer_id is None:
            # Backward-compatible v1 reflection surface; new Consumers should pass
            # their stable plugin ID and use the lease-scoped typed facade below.
            return {
                "api_version": 1, "api_revision": 1, "deprecated": True,
                "version": self._native_core_version,
                "native_api": self._native_api, "asset_api": self._asset_api,
                "video_api": self._chatwall_video_class,
                "core_class": self._chatwall_core_class,
                "class_loader": self._chatwall_core_loader,
            }
        owner = str(consumer_id).strip()
        if not owner or len(owner) > 128:
            raise ValueError("consumer_id must contain 1..128 characters")
        facade = self._runtime_facades.get(owner)
        if facade is None or facade._closed:
            lease_id = int(self._native_api["acquire_lease"].invoke(None, String(owner)))
            if lease_id <= 0:
                raise RuntimeError("Unable to acquire Engine resource lease for " + owner)
            facade = EngineRuntimeFacade(self, owner, lease_id)
            self._runtime_facades[owner] = facade
            self.log("RUNTIME_LEASE_ACQUIRED: owner=" + owner + "; lease=" + str(lease_id)
                     + "; " + str(self._native_api["lease_stats"].invoke(None)))
        return {
            "api_version": 1, "api_revision": 4,
            "version": self._native_core_version,
            "capabilities": facade.capabilities, "runtime": facade,
        }

    def on_plugin_load(self):
        global _ACTIVE_INSTANCE
        self.ctx = ApplicationLoader.applicationContext
        _ACTIVE_INSTANCE = self
        module = sys.modules.get("chatwall_engine")
        if module is not None:
            module._ACTIVE_INSTANCE = self
        self._chatwall_core_load()
        self._register_memory_callbacks()
        self._register_activity_callbacks()
        try:
            self._diagnostics._bind_engine()
        except Exception as exception:
            self.log("Diagnostics binding skipped; engine settings remain available: " + str(exception))
            try:
                self._diagnostics._core_loaded = False
                self._diagnostics._status = "Диагностика недоступна: " + str(exception)
            except Exception:
                pass

    def _register_memory_callbacks(self):
        if self._memory_callbacks is not None:
            return
        try:
            plugin = self
            callbacks_interface = _J("android.content.ComponentCallbacks2")

            class EngineMemoryCallbacks(dynamic_proxy(callbacks_interface)):
                def onTrimMemory(self, level):
                    plugin._handle_trim_memory(int(level))

                def onLowMemory(self):
                    plugin._handle_trim_memory(80)

                def onConfigurationChanged(self, configuration):
                    pass

            callbacks = EngineMemoryCallbacks()
            self.ctx.registerComponentCallbacks(callbacks)
            self._memory_callbacks = callbacks
            self.log("ASSET_CACHE_MEMORY: ComponentCallbacks2 registered")
        except Exception as exception:
            self.log("ASSET_CACHE_MEMORY: registration failed: " + str(exception))

    def _unregister_memory_callbacks(self):
        callbacks = self._memory_callbacks
        self._memory_callbacks = None
        if callbacks is None:
            return
        try:
            self.ctx.unregisterComponentCallbacks(callbacks)
            self.log("ASSET_CACHE_MEMORY: ComponentCallbacks2 unregistered")
        except Exception as exception:
            self.log("ASSET_CACHE_MEMORY: unregister warning: " + str(exception))

    def _register_activity_callbacks(self):
        if self._activity_callbacks is not None:
            return
        try:
            plugin = self
            application = self.ctx.getApplicationContext()
            callbacks_interface = _J("android.app.Application$ActivityLifecycleCallbacks")

            class EngineActivityCallbacks(dynamic_proxy(callbacks_interface)):
                def onActivityCreated(self, activity, state):
                    pass

                def onActivityStarted(self, activity):
                    pass

                def onActivityResumed(self, activity):
                    plugin._handle_activity_resumed(activity)

                def onActivityPaused(self, activity):
                    plugin._handle_activity_paused(activity)

                def onActivityStopped(self, activity):
                    pass

                def onActivitySaveInstanceState(self, activity, state):
                    pass

                def onActivityDestroyed(self, activity):
                    plugin._handle_activity_paused(activity)

            callbacks = EngineActivityCallbacks()
            application.registerActivityLifecycleCallbacks(callbacks)
            self._application = application
            self._activity_callbacks = callbacks
            self.log("ASSET_CACHE_RECOVERY: ActivityLifecycleCallbacks registered")
        except Exception as exception:
            self.log("ASSET_CACHE_RECOVERY: lifecycle registration failed: " + str(exception))

    def _unregister_activity_callbacks(self):
        callbacks = self._activity_callbacks
        application = self._application
        self._activity_callbacks = None
        self._application = None
        self._resumed_activity_ids.clear()
        if callbacks is None or application is None:
            return
        try:
            application.unregisterActivityLifecycleCallbacks(callbacks)
            self.log("ASSET_CACHE_RECOVERY: ActivityLifecycleCallbacks unregistered")
        except Exception as exception:
            self.log("ASSET_CACHE_RECOVERY: lifecycle unregister warning: " + str(exception))

    def _handle_activity_resumed(self, activity):
        try:
            activity_id = int(activity.hashCode())
            was_backgrounded = not self._resumed_activity_ids
            self._resumed_activity_ids.add(activity_id)
            if not was_backgrounded:
                return
            api = self._asset_api
            if self._native_core_ready and "on_foreground" in api:
                api["on_foreground"].invoke(None)
                self.log("ASSET_CACHE_RECOVERY: foreground; " + str(api["stats"].invoke(None)))
        except Exception as exception:
            self.log("ASSET_CACHE_RECOVERY: foreground callback failed: " + str(exception))

    def _handle_activity_paused(self, activity):
        try:
            activity_id = int(activity.hashCode())
            if activity_id not in self._resumed_activity_ids:
                return
            self._resumed_activity_ids.discard(activity_id)
            if self._resumed_activity_ids:
                return
            api = self._asset_api
            if self._native_core_ready and "on_background" in api:
                api["on_background"].invoke(None)
                self.log("ASSET_CACHE_RECOVERY: background; " + str(api["stats"].invoke(None)))
        except Exception as exception:
            self.log("ASSET_CACHE_RECOVERY: background callback failed: " + str(exception))

    def _handle_trim_memory(self, level):
        try:
            api = self._asset_api
            if not self._native_core_ready or "trim_memory" not in api:
                return
            freed = int(api["trim_memory"].invoke(None, Integer(level)))
            stats = str(api["stats"].invoke(None))
            self.log("ASSET_CACHE_TRIM: level=" + str(level)
                     + " freed_bytes=" + str(freed) + "; " + stats)
        except Exception as exception:
            self.log("ASSET_CACHE_TRIM: callback failed level=" + str(level)
                     + " error=" + str(exception))

    def on_plugin_unload(self):
        for facade in list(self._runtime_facades.values()):
            try:
                facade.close()
            except Exception as exception:
                self.log("RUNTIME_LEASE_RELEASE: " + str(exception))
        self._runtime_facades.clear()
        self._unregister_memory_callbacks()
        self._unregister_activity_callbacks()
        api = self._asset_api
        if self._native_core_ready and "on_background" in api:
            try:
                api["on_background"].invoke(None)
            except Exception:
                pass
        global _ACTIVE_INSTANCE
        if _ACTIVE_INSTANCE is self:
            _ACTIVE_INSTANCE = None
        module = sys.modules.get("chatwall_engine")
        if module is not None and getattr(module, "_ACTIVE_INSTANCE", None) is self:
            module._ACTIVE_INSTANCE = None
        self._diagnostics.shutdown()
        self._native_status = "Нативное ядро отключено"
        self._native_core_ready = False
        self._chatwall_core_ready = False

    def _create_usage_note(self):
        message = (
            "ChatWallEngine — самостоятельный графический движок с нативным "
            "ядром OpenGL ES. Он предоставляет другим плагинам API для "
            "аппаратной работы с GPU: загрузки и обновления текстур, "
            "отрисовки и композиции графических слоёв, масок и эффектов. "
            "ChatLiveWallpapers использует движок для отображения обоев "
            "и графических эффектов. Ядро устанавливается и обновляется "
            "отдельно от плагинов-потребителей. Не отключай его, пока "
            "работают зависимые плагины."
        )
        try:
            from ui.settings import Custom, SimpleSettingFactory
            from android.widget import LinearLayout

            factory = getattr(self, "_usage_note_factory", None)
            if factory is None:
                def create_view(context, list_view, current_account, class_guid, resources_provider):
                    container = LinearLayout(context)
                    container.setOrientation(LinearLayout.VERTICAL)
                    container.setPadding(
                        AndroidUtilities.dp(16), AndroidUtilities.dp(10),
                        AndroidUtilities.dp(16), AndroidUtilities.dp(14)
                    )
                    label = TextView(context)
                    label.setTextSize(13)
                    label.setTextColor(_s32(0xFF888888))
                    label.setSingleLine(False)
                    label.setMaxLines(8)
                    label.setHorizontallyScrolling(False)
                    label.setIncludeFontPadding(False)
                    label.setLineSpacing(AndroidUtilities.dp(2), 1.0)
                    container.addView(
                        label,
                        jclass("android.widget.LinearLayout$LayoutParams")(-1, -2)
                    )
                    return container

                def bind_view(view, item, divider, adapter, list_view):
                    view.getChildAt(0).setText(message)

                factory = SimpleSettingFactory(
                    create_view,
                    bind_view,
                    is_clickable=False,
                    is_shadow=False,
                )
                self._usage_note_factory = factory
            return Custom(factory=factory.instance.java)
        except Exception as exception:
            self.log("Multiline usage note factory unavailable: " + str(exception))
            try:
                context = self.ctx or ApplicationLoader.applicationContext
                note = TextView(context)
                note.setText(message)
                note.setTextSize(13)
                note.setTextColor(_s32(0xFF888888))
                note.setSingleLine(False)
                note.setMaxLines(8)
                note.setPadding(
                    AndroidUtilities.dp(16), AndroidUtilities.dp(10),
                    AndroidUtilities.dp(16), AndroidUtilities.dp(14)
                )
                note.setLayoutParams(
                    jclass("android.widget.LinearLayout$LayoutParams")(-1, -2)
                )
                return Custom(view=note)
            except Exception:
                return Text(text=" ", subtext="ChatWallEngine — отдельный графический движок.")

    def create_settings(self):
        diagnostics = []
        try:
            diagnostics = self._diagnostics.create_settings()
        except Exception as exception:
            self.log("Diagnostics settings unavailable: " + str(exception))
            diagnostics = [
                Header(text="ChatWall native diagnostics"),
                Text(text="Диагностика временно недоступна", subtext=str(exception)),
            ]
        # A multiline, non-clickable Custom row prevents the explanatory text
        # from being clipped by the standard single-line Text setting.
        usage_note = self._create_usage_note()
        # Keep the diagnostic tools together near the top. The plugin
        # description is informational and belongs at the very bottom.
        return [
            Header(text="Состояние ядра"),
            Text(
                text=self._native_status,
                subtext=("ChatWallCore GLES " + self._native_core_version)
                if self._native_core_version else
                "Нативный модуль не загружен. Проверь ABI устройства и журнал плагина."
            ),
            Divider(),
        ] + diagnostics + [
            Divider(),
            Header(text="О плагине"),
            usage_note,
        ]


# Build 5 picker uses BaseFragment.onActivityResultFragment and the live Java Class.
# Full native regression suite, bound to engine-owned DEX and .so.
class _SurfaceTestCancelled(Exception):
    """Raised when Android destroys or replaces the diagnostic Surface."""
    pass


def get_method(class_name, name, *parameter_types):
    # Accept an actual Class object as well as a name. App classes loaded by
    # ExteraGram may not be visible to Class.forName from the plugin classloader.
    try:
        current = class_name if not isinstance(class_name, str) else Class.forName(String(class_name))
    except Exception:
        return None

    resolved_types = []
    primitive_types = {
        "int": INT_CLASS,
        "float": FLOAT_CLASS,
        "double": DOUBLE_CLASS,
        "long": LONG_CLASS,
        "boolean": _J("java.lang.Boolean").TYPE,
        "byte": _J("java.lang.Byte").TYPE,
        "short": _J("java.lang.Short").TYPE,
        "char": _J("java.lang.Character").TYPE,
    }
    try:
        for parameter_type in parameter_types:
            if isinstance(parameter_type, str):
                resolved_types.append(
                    primitive_types.get(parameter_type)
                    or Class.forName(String(parameter_type))
                )
            else:
                resolved_types.append(parameter_type)
    except Exception as exception:
        Log.w(String(LOG_TAG), String("Method parameter resolution failed: " + str(exception)))
        return None

    while current is not None:
        try:
            method = current.getDeclaredMethod(String(name), *resolved_types)
            method.setAccessible(True)
            return method
        except Exception:
            try:
                current = current.getSuperclass()
            except Exception:
                current = None
    return None


class ChatWallEngineDiagnostics(object):
    def __init__(self, engine):
        self._engine = engine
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
        self._logs_dialog = None
        self._image_picker_hooked = False
        self._selected_image_uri = None
        self._selected_video_uri = None
        self._video_bridge_diagnostics = False
        self._mediacodec_probe_diagnostics = False
        self._diagnostic_running = False
        self._extended_diagnostics = False
        self._pool_soak_diagnostics = False
        self._diagnostic_status_view = None
        self._close_listener = None
        self._dismiss_listener = None
        self._layout_report_listener = None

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

    def _show_logs_dialog(self, context):
        existing = self._logs_dialog
        try:
            if existing is not None and existing.isShowing():
                return
        except Exception:
            pass
        plugin = self
        dialog = Dialog(context)
        root = LinearLayout(context)
        root.setOrientation(1)
        heading = TextView(context)
        heading.setText(String("Диагностические логи"))
        heading.setTextSize(18)
        heading.setPadding(24, 20, 16, 16)
        root.addView(heading, LinearLayout.LayoutParams(-1, -2))
        scroll = ScrollView(context)
        text_view = TextView(context)
        text_view.setTextSize(12)
        text_view.setTextIsSelectable(True)
        text_view.setPadding(24, 12, 24, 12)
        scroll.addView(text_view)
        root.addView(scroll, LinearLayout.LayoutParams(-1, 0, 1.0))
        close_button = Button(context)
        close_button.setText(String("Закрыть"))
        close_button.setAllCaps(False)
        root.addView(close_button, LinearLayout.LayoutParams(-1, -2))

        class CloseLogsClickListener(dynamic_proxy(View.OnClickListener)):
            def onClick(self, clicked_view):
                try:
                    dialog.dismiss()
                except Exception:
                    pass
                if plugin._logs_dialog is dialog:
                    plugin._logs_dialog = None
                    plugin._log_view = None
                    plugin._log_scroll = None

        close_listener = CloseLogsClickListener()
        close_button.setOnClickListener(close_listener)
        dialog.setContentView(root)
        dialog.show()
        window = dialog.getWindow()
        if window is not None:
            window.setLayout(-1, -1)
        self._logs_dialog = dialog
        self._logs_close_listener = close_listener
        self._log_view = text_view
        self._log_scroll = scroll
        self._refresh_log_view()
        self.log("UI: открыт отдельный просмотр диагностических логов.")

    def log_exception(self, message, exception):
        self.log(message + ": " + str(exception))
        self.log(traceback.format_exc())

    def _call(self, name, args=(), types=()):
        if self._core_class is None:
            raise RuntimeError("ChatWallCore DEX is not loaded")
        method = self._core_class.getDeclaredMethod(String(name), *types)
        return method.invoke(None, *args)

    def _ensure_surface_test_active(self, generation, renderer_id):
        with self._lock:
            active = (
                not self._unloading
                and self._surface_generation == generation
                and self._renderer_id == renderer_id
            )
        if not active:
            raise _SurfaceTestCancelled(
                "Surface уничтожен или заменён; диагностический сценарий отменён"
            )

    def _surface_future(self, generation, renderer_id, name, args=(), types=()):
        # Enqueue while holding the lifecycle lock. Surface teardown invalidates
        # the generation under the same lock before it schedules native detach.
        with self._lock:
            active = (
                not self._unloading
                and self._surface_generation == generation
                and self._renderer_id == renderer_id
            )
            if not active:
                raise _SurfaceTestCancelled(
                    "Surface уничтожен или заменён; диагностический сценарий отменён"
                )
            method = self._core_class.getDeclaredMethod(String(name), *types)
            result = method.invoke(None, *args)
            return_type = str(method.getReturnType().getName())
        # ByteBuffer also exposes get(), but it is a synchronous value, not a
        # Future. Use the reflected Java return type instead of duck-typing.
        if (return_type == "java.util.concurrent.Future"
                or return_type.endswith("CompletableFuture")
                or return_type.endswith("FutureTask")):
            value = result.get()
        else:
            value = result
        self._ensure_surface_test_active(generation, renderer_id)
        return value

    def _bind_engine(self):
        engine = self._engine
        self._core_class = engine._chatwall_core_class
        self._dex_loader = engine._chatwall_core_loader
        self._core_loaded = bool(engine._native_core_ready and self._core_class is not None)
        try:
            self._supported_abis = [str(abi) for abi in Build.SUPPORTED_ABIS]
            self._selected_abi = self._supported_abis[0] if self._supported_abis else "engine-selected"
        except Exception:
            self._supported_abis = []
            self._selected_abi = "engine-selected"
        if not self._core_loaded:
            self._status = "ChatWallEngine API недоступен — нативное ядро не загружено."
            return False
        try:
            engine_version = str(__version__)
            native_version = str(self._call("nativeGraphicsVersion"))
            self._status = (
                "ChatWallEngine " + engine_version
                + " подключён; ChatWallCore GLES " + native_version
                + ". Можно запускать EGL-диагностику."
            )
            self.log("Diagnostics engine plugin version: ChatWallEngine " + engine_version)
            self.log("Diagnostics native runtime version: ChatWallCore GLES " + native_version)
            self.log("Diagnostics bound to existing ChatWallEngine DEX/native runtime; no payload reload.")
            self.log(self._status)
            return True
        except Exception as exception:
            self._core_loaded = False
            self._status = "Не удалось подключить диагностику к ChatWallEngine: " + str(exception)
            self.log_exception("Diagnostics binding failed", exception)
            return False

    def create_settings(self):
        return [
            Header(text="ChatWall native diagnostics"),
            Text(
                text=self._status,
                icon="msg_info",
                on_click=lambda _: self._refresh_status(),
            ),
            Text(
                text="Выбрать изображение для GPU-теста",
                icon="msg_gallery",
                on_click=lambda _: self._open_image_picker(),
            ),
            Text(
                text="Выбрать MP4 для Video Bridge теста",
                icon="msg_gallery",
                on_click=lambda _: self._open_video_picker(),
            ),
            Text(
                text="Проверить Engine Video Texture Bridge",
                icon="msg_settings",
                on_click=lambda _: self._open_surface_test(False, video_bridge=True),
            ),
            Text(
                text="MediaCodec visual soak · 5 минут",
                icon="msg_settings",
                on_click=lambda _: self._open_surface_test(False, video_bridge=True, mediacodec_probe=True),
            ),
            Text(
                text="Быстрая проверка EGL (автозакрытие)",
                icon="msg_settings",
                on_click=lambda _: self._open_surface_test(False),
            ),
            Text(
                text="Расширенная GPU-регрессия (долгая)",
                icon="msg_settings",
                on_click=lambda _: self._open_surface_test(True),
            ),
            Text(
                text="Render Target Pool Soak · 120 циклов",
                icon="msg_settings",
                on_click=lambda _: self._open_surface_test(False, pool_soak=True),
            ),
            Text(
                text="Проверка панели статусов (PASS/FAIL/Отмена)",
                icon="msg_info",
                on_click=lambda _: self._open_diagnostic_status_ui_test(),
            ),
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
            Text(
                text="Скопировать краткие диагностические логи",
                icon="msg_copy",
                on_click=lambda _: self._copy_compact_logs(ApplicationLoader.applicationContext),
            ),
        ]

    def _open_logs_from_settings(self):
        try:
            fragment = get_last_fragment()
            if fragment is None:
                raise RuntimeError("No active fragment to host log viewer")
            self._show_logs_dialog(fragment.getContext())
        except Exception as exception:
            self.log_exception("Не удалось открыть просмотр логов", exception)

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

    def _update_diagnostic_overlay(self, message, state="running"):
        view = self._diagnostic_status_view
        if view is None:
            return

        colors = {
            "running": -652531917,
            "success": -534746565,
            "error": -526045902,
            "cancelled": -646290392,
        }

        def update():
            try:
                if self._diagnostic_status_view is not view:
                    return
                view.setText(String(str(message)))
                view.setBackgroundColor(colors.get(state, colors["running"]))
            except Exception:
                pass

        try:
            from android_utils import run_on_ui_thread
            run_on_ui_thread(update)
        except Exception:
            pass

    def _open_diagnostic_status_ui_test(self):
        with self._lock:
            current_dialog = self._dialog
        if current_dialog is not None:
            try:
                if current_dialog.isShowing():
                    self.log("UI status self-test skipped: another diagnostic window is already open.")
                    return
            except Exception:
                pass

        def show_dialog():
            try:
                fragment = get_last_fragment()
                if fragment is None:
                    raise RuntimeError("No active fragment to host status UI self-test")
                context = fragment.getContext()
                plugin = self
                dialog = Dialog(context)
                root = LinearLayout(context)
                root.setOrientation(1)
                root.setPadding(20, 16, 20, 16)

                status_view = TextView(context)
                status_view.setText(String("DIAGNOSTIC STATUS PANEL\nВыберите состояние ниже"))
                status_view.setTextSize(15)
                status_view.setTextColor(-1)
                status_view.setGravity(Gravity.CENTER)
                status_view.setPadding(20, 24, 20, 24)
                status_view.setBackgroundColor(-652531917)
                root.addView(status_view, LinearLayout.LayoutParams(-1, -2))

                hint = TextView(context)
                hint.setText(String("Это только проверка отображения UI. EGL и Resource Target Pool не запускаются."))
                hint.setTextSize(13)
                hint.setPadding(8, 12, 8, 12)
                root.addView(hint, LinearLayout.LayoutParams(-1, -2))

                states = (
                    ("Показать PASS", "DIAGNOSTIC STATUS PANEL\nPASS\nУспешное состояние", "success"),
                    ("Показать FAIL", "DIAGNOSTIC STATUS PANEL\nFAIL\nТестовая ошибка отображения", "error"),
                    ("Показать ОТМЕНА", "DIAGNOSTIC STATUS PANEL\nОТМЕНЕНО\nТестовая отмена", "cancelled"),
                )
                listeners = []

                def make_state_listener(state_message, state_name):
                    class StatusStateClickListener(dynamic_proxy(View.OnClickListener)):
                        def onClick(self, clicked_view):
                            plugin._update_diagnostic_overlay(state_message, state_name)
                    return StatusStateClickListener()

                for label, message, state in states:
                    button = Button(context)
                    button.setText(String(label))
                    button.setAllCaps(False)
                    listener = make_state_listener(message, state)
                    listeners.append(listener)
                    button.setOnClickListener(listener)
                    root.addView(button, LinearLayout.LayoutParams(-1, -2))

                close_button = Button(context)
                close_button.setText(String("Закрыть"))
                close_button.setAllCaps(False)

                class CloseStatusTestClickListener(dynamic_proxy(View.OnClickListener)):
                    def onClick(self, clicked_view):
                        try:
                            dialog.dismiss()
                        except Exception:
                            pass

                close_listener = CloseStatusTestClickListener()
                close_button.setOnClickListener(close_listener)
                root.addView(close_button, LinearLayout.LayoutParams(-1, -2))

                class StatusTestDismissListener(dynamic_proxy(DialogInterface.OnDismissListener)):
                    def onDismiss(self, dismissed_dialog):
                        if plugin._dialog == dismissed_dialog:
                            plugin._dialog = None
                            plugin._diagnostic_status_view = None
                            plugin._dismiss_listener = None
                            plugin._status_test_click_listeners = []
                            plugin.log("UI status self-test closed; no EGL session was created.")

                dismiss_listener = StatusTestDismissListener()
                dialog.setOnDismissListener(dismiss_listener)
                dialog.setCancelable(True)
                dialog.setCanceledOnTouchOutside(False)
                dialog.setContentView(root)
                self._diagnostic_status_view = status_view
                self._dialog = dialog
                self._dismiss_listener = dismiss_listener
                self._status_test_click_listeners = listeners + [close_listener]
                dialog.show()
                window = dialog.getWindow()
                if window is not None:
                    window.setLayout(-1, -2)
                self.log("UI status self-test opened: PASS/FAIL/CANCELLED states; EGL and ResourceManager untouched.")
            except Exception as exception:
                self.log_exception("Diagnostic status UI self-test failed", exception)

        from android_utils import run_on_ui_thread
        run_on_ui_thread(show_dialog)

    def _open_surface_test(self, extended=False, pool_soak=False, video_bridge=False, mediacodec_probe=False):
        self._extended_diagnostics = bool(extended)
        self._pool_soak_diagnostics = bool(pool_soak)
        with self._lock:
            current_dialog = self._dialog
        if current_dialog is not None:
            try:
                if current_dialog.isShowing():
                    self.log("UI: диагностика уже открыта; повторный запуск окна заблокирован.")
                    return
            except Exception:
                pass
        self._video_bridge_diagnostics = bool(video_bridge)
        self._mediacodec_probe_diagnostics = bool(mediacodec_probe)
        if self._video_bridge_diagnostics and self._selected_video_uri is None:
            self.log("VIDEO_TEXTURE_BRIDGE: сначала выбери MP4 в настройках Engine.")
            self._status = "Сначала выбери MP4 для проверки Video Texture Bridge."
            self._refresh_status()
            return
        if self._mediacodec_probe_diagnostics:
            launch_label = "5-минутного MediaCodec/MediaExtractor visual soak-теста."
        elif self._video_bridge_diagnostics:
            launch_label = "Engine Video Texture Bridge."
        elif self._pool_soak_diagnostics:
            launch_label = "длительного Render Target Pool soak-теста."
        elif self._extended_diagnostics:
            launch_label = "расширенной GPU-регрессии."
        else:
            launch_label = "быстрой EGL-проверки с автозакрытием."
        self.log("UI: запуск " + launch_label)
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
                root = FrameLayout(context)
                root.setLayoutParams(FrameLayout.LayoutParams(-1, -1))
                view = SurfaceView(context)
                view.setLayoutParams(FrameLayout.LayoutParams(-1, -1))
                view.setZOrderOnTop(False)
                view.setZOrderMediaOverlay(False)
                view.setClickable(False)
                view.setFocusable(False)
                root.addView(view)
                status_view = None
                if self._pool_soak_diagnostics:
                    status_view = TextView(context)
                    status_view.setText(String("RENDER TARGET POOL SOAK\nПодготовка EGL Surface…"))
                    status_view.setTextSize(14)
                    status_view.setTextColor(-1)
                    status_view.setGravity(Gravity.CENTER_VERTICAL)
                    status_view.setPadding(24, 18, 24, 18)
                    status_view.setBackgroundColor(-652531917)
                    status_view.setClickable(False)
                    status_view.setFocusable(False)
                    status_params = FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM)
                    status_params.setMargins(24, 0, 24, 32)
                    root.addView(status_view, status_params)
                plugin = self

                class HolderCallback(dynamic_proxy(SurfaceHolder.Callback)):
                    def surfaceCreated(self, holder):
                        plugin._surface_created(holder.getSurface())

                    def surfaceChanged(self, holder, fmt, width, height):
                        plugin.log("Surface: surfaceChanged " + str(width) + "x" + str(height) + " format=" + str(fmt))

                    def surfaceDestroyed(self, holder):
                        plugin._surface_destroyed()

                callback = HolderCallback()
                view.getHolder().addCallback(callback)
                dialog = Dialog(context)
                dialog.requestWindowFeature(1)
                dialog.setContentView(root)
                dialog.setCancelable(True)
                dialog.setCanceledOnTouchOutside(False)

                class DiagnosticDismissListener(dynamic_proxy(DialogInterface.OnDismissListener)):
                    def onDismiss(self, dismissed_dialog):
                        plugin._on_diagnostic_dialog_dismissed(dismissed_dialog)

                dismiss_listener = DiagnosticDismissListener()
                dialog.setOnDismissListener(dismiss_listener)
                self._dismiss_listener = dismiss_listener
                self._surface_view = view
                self._surface_callback = callback
                self._diagnostic_status_view = status_view
                self._dialog = dialog
                if status_view is not None:
                    self._update_diagnostic_overlay("RENDER TARGET POOL SOAK\nПодготовка EGL Surface…", "running")
                    self.log("Диагностическое окно открыто: fullscreen GLES SurfaceView + отдельная Android status panel.")
                else:
                    self.log("Диагностическое окно открыто: fullscreen SurfaceView без UI-оверлеев.")
                dialog.show()
                window = dialog.getWindow()
                if window is None:
                    raise RuntimeError("Fullscreen diagnostic dialog has no Window")
                window.setFlags(1024, 1024)
                window.setLayout(-1, -1)
                try:
                    window.getDecorView().setSystemUiVisibility(5894)
                except Exception:
                    pass
                if status_view is not None:
                    self.log("Diagnostic window: fullscreen; GLES SurfaceView is unchanged; status panel is a separate Android sibling view.")
                else:
                    self.log("Diagnostic window: fullscreen window flags applied; SurfaceView is the only content.")

                class SurfaceMetricsRunnable(dynamic_proxy(Runnable)):
                    def run(self):
                        try:
                            holder = view.getHolder()
                            valid = bool(holder.getSurface().isValid())
                            plugin.log(
                                "Layout metrics: root=" + str(root.getWidth()) + "x" + str(root.getHeight())
                                + "; SurfaceView=" + str(view.getWidth()) + "x" + str(view.getHeight())
                                + "; surfaceValid=" + str(valid)
                            )
                        except Exception as layout_error:
                            plugin.log("Layout metrics unavailable: " + str(layout_error))

                metrics = SurfaceMetricsRunnable()
                self._layout_report_listener = metrics
                posted = root.post(metrics)
                self.log("Surface metrics callback queued: " + str(bool(posted)))
            except Exception as exception:
                self._status = "Не удалось открыть SurfaceView: " + str(exception)
                self.log_exception("Surface test UI failed", exception)

        from android_utils import run_on_ui_thread
        run_on_ui_thread(show_dialog)

    def _on_diagnostic_dialog_dismissed(self, dismissed_dialog):
        with self._lock:
            if self._dialog != dismissed_dialog:
                return
            self._dialog = None
            self._diagnostic_status_view = None
            self._surface_generation += 1
        self.log("UI: окно диагностики закрыто; отменяю этап и освобождаю EGL/Surface.")
        self._destroy_renderer_async()

    def _close_diagnostic_dialog(self):
        with self._lock:
            dialog = self._dialog
            self._dialog = None
            self._surface_generation += 1
        self._diagnostic_status_view = None
        self.log("UI: закрытие диагностики; отменяю текущий этап и освобождаю EGL/Surface.")
        self._destroy_renderer_async()
        if dialog is not None:
            try:
                dialog.dismiss()
            except Exception as exception:
                self.log("Dialog dismiss warning: " + str(exception))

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

    def _copy_compact_logs(self, context):
        try:
            with self._lock:
                lines = list(self._log_lines)
            content = _build_compact_diagnostic_log(
                lines, __version__, __build_marker__, max_chars=9000
            )
            if context is None:
                raise RuntimeError("Android application context is unavailable")
            clipboard = context.getSystemService(String("clipboard"))
            if clipboard is None:
                raise RuntimeError("Android clipboard service is unavailable")
            clipboard.setPrimaryClip(
                ClipData.newPlainText(
                    String("ChatWallEngine Compact Diagnostics"),
                    String(content),
                )
            )
            self.log(
                "Краткие диагностические логи скопированы ("
                + str(len(content)) + " символов)."
            )
            try:
                from ui.bulletin import BulletinHelper
                BulletinHelper.show_success("Краткие логи скопированы")
            except Exception:
                pass
        except Exception as exception:
            self.log_exception("Не удалось скопировать краткие диагностические логи", exception)

    def _run_pixel_format_test(self, renderer_id, generation):
        self.log("Pixel formats: R8, RG8, RGB8 and RGBA8; packed upload, visual sampling, update reuse and format-switch reallocation.")
        texture_id = 0
        frame_started = False
        width, height = 96, 64

        def upload(values, pixel_format):
            buffer = ByteBuffer.allocateDirect(len(values))
            for value in values:
                buffer.put(value if value < 128 else value - 256)
            buffer.flip()
            result = bool(self._surface_future(
                generation, renderer_id, "nativeUploadTextureFormat",
                (Integer(renderer_id), Long(texture_id), buffer, Integer(width), Integer(height), Integer(pixel_format)),
                (INT_CLASS, LONG_CLASS, BYTEBUFFER_CLASS, INT_CLASS, INT_CLASS, INT_CLASS)))
            if not result:
                error = str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError"))
                raise RuntimeError("Pixel-format upload failed (format " + str(pixel_format) + "): " + error)
            return str(self._surface_future(
                generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(texture_id)), (INT_CLASS, LONG_CLASS)))

        def present(label):
            began = bool(self._surface_future(
                generation, renderer_id, "nativeFrameBegin",
                (Integer(renderer_id), Float(0.025), Float(0.035), Float(0.055), Float(1.0)),
                (INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
            if not began:
                raise RuntimeError("Unable to begin " + label + " visual frame")
            try:
                drawn = bool(self._surface_future(
                    generation, renderer_id, "nativeDrawTextureRegionFit",
                    (Integer(renderer_id), Long(texture_id), Float(0.08), Float(0.18), Float(0.84), Float(0.64), Float(0.0), Float(1.0), Integer(0)),
                    (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, INT_CLASS)))
                if not drawn:
                    raise RuntimeError(label + " draw failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            finally:
                ended = bool(self._surface_future(
                    generation, renderer_id, "nativeFrameEnd", (Integer(renderer_id),), (INT_CLASS,)))
            if not ended:
                raise RuntimeError(label + " frame present failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            self.log(label + " visual frame presented through the existing compositor shader.")
            threading.Event().wait(1.5)

        try:
            texture_id = int(self._surface_future(
                generation, renderer_id, "nativeCreateTexture",
                (Integer(renderer_id),), (INT_CLASS,)))
            if texture_id <= 0:
                raise RuntimeError("Unable to create pixel-format texture handle")

            rgb = []
            for y in range(height):
                for x in range(width):
                    rgb.extend((235, 55 + y * 2, 35) if x < width // 3
                               else ((35, 205, 65 + y * 2) if x < (width * 2) // 3
                                     else (45, 85 + y * 2, 235)))
            stats = upload(rgb, 1)
            self.log("RGB8 allocated: expected 18432 bytes; " + stats)
            present("RGB8")
            rgb_update = []
            for y in range(height):
                for x in range(width):
                    rgb_update.extend((35 + x % 180, 45 + y % 170, 210))
            stats = upload(rgb_update, 1)
            if "format=RGB8" not in stats or "bytes=18432" not in stats or "allocations=1" not in stats or "updates=1" not in stats:
                raise RuntimeError("RGB8 same-size update/accounting mismatch: " + stats)
            self.log("RGB8 same-size update reused storage: " + stats)

            r8 = []
            for y in range(height):
                for x in range(width):
                    r8.append((x * 255) // (width - 1))
            stats = upload(r8, 2)
            if "format=R8" not in stats or "bytes=6144" not in stats or "allocations=2" not in stats:
                raise RuntimeError("R8 allocation/accounting mismatch: " + stats)
            self.log("R8 allocated: expected 6144 bytes; " + stats)
            present("R8 red-channel gradient")
            r8_update = [255 - value for value in r8]
            stats = upload(r8_update, 2)
            if "format=R8" not in stats or "bytes=6144" not in stats or "allocations=2" not in stats or "updates=2" not in stats:
                raise RuntimeError("R8 same-size update did not reuse storage: " + stats)
            self.log("R8 same-size update reused storage: " + stats)

            rg8 = []
            for y in range(height):
                for x in range(width):
                    rg8.extend(((x * 255) // (width - 1), (y * 255) // (height - 1)))
            stats = upload(rg8, 3)
            if "format=RG8" not in stats or "bytes=12288" not in stats or "allocations=3" not in stats:
                raise RuntimeError("RG8 allocation/accounting mismatch: " + stats)
            self.log("RG8 allocated: expected 12288 bytes; " + stats)
            present("RG8 red/green two-channel gradient")
            rg8_update = []
            for y in range(height):
                for x in range(width):
                    rg8_update.extend((255 - ((x * 255) // (width - 1)), (y * 127) // (height - 1)))
            stats = upload(rg8_update, 3)
            if "format=RG8" not in stats or "bytes=12288" not in stats or "allocations=3" not in stats or "updates=3" not in stats:
                raise RuntimeError("RG8 same-size update did not reuse storage: " + stats)
            self.log("RG8 same-size update reused storage: " + stats)

            rgba = []
            for y in range(height):
                for x in range(width):
                    rgba.extend((40, 120, 220, 255))
            stats = upload(rgba, 0)
            if "format=RGBA8" not in stats or "bytes=24576" not in stats or "allocations=4" not in stats or "updates=3" not in stats:
                raise RuntimeError("RGBA8 compatibility/format-switch accounting mismatch: " + stats)
            self.log("R8 -> RG8 -> RGBA8 format-switch reallocations verified: " + stats)
            self._status = "Успех: R8/RG8/RGB8/RGBA8, 1/2/3/4 Bpp, visual sampling, update reuse и format-switch reallocation."
            self.log(self._status)
        finally:
            if frame_started:
                try:
                    self._surface_future(generation, renderer_id, "nativeFrameEnd", (Integer(renderer_id),), (INT_CLASS,))
                except Exception:
                    pass
            if texture_id > 0:
                try:
                    self._surface_future(generation, renderer_id, "nativeDeleteTexture",
                        (Integer(renderer_id), Long(texture_id)), (INT_CLASS, LONG_CLASS))
                except Exception:
                    pass

    def _run_channel_semantics_test(self, renderer_id, generation):
        self.log("Channel semantics: R8 grayscale, R8 alpha, RG8 luminance-alpha and R8 red-channel mask.")
        handles = []
        width, height = 96, 64

        def create_texture():
            handle = int(self._surface_future(
                generation, renderer_id, "nativeCreateTexture",
                (Integer(renderer_id),), (INT_CLASS,)))
            if handle <= 0:
                raise RuntimeError("Channel semantics texture allocation failed")
            handles.append(handle)
            return handle

        def upload(handle, values, pixel_format):
            buffer = ByteBuffer.allocateDirect(len(values))
            for value in values:
                buffer.put(value if value < 128 else value - 256)
            buffer.flip()
            ok = bool(self._surface_future(
                generation, renderer_id, "nativeUploadTextureFormat",
                (Integer(renderer_id), Long(handle), buffer, Integer(width), Integer(height), Integer(pixel_format)),
                (INT_CLASS, LONG_CLASS, BYTEBUFFER_CLASS, INT_CLASS, INT_CLASS, INT_CLASS)))
            if not ok:
                raise RuntimeError("Channel semantics upload failed: " + str(self._surface_future(
                    generation, renderer_id, "nativeGraphicsLastError")))

        def draw(texture, mask, channel_mode, mask_channel, x, y, w, h):
            ok = bool(self._surface_future(
                generation, renderer_id, "nativeDrawTextureRegionChannels",
                (Integer(renderer_id), Long(texture), Long(mask), Integer(channel_mode), Integer(mask_channel),
                 Float(x), Float(y), Float(w), Float(h), Float(0.0), Float(1.0),
                 Float(0.0), Float(0.0), Float(1.0), Float(1.0)),
                (INT_CLASS, LONG_CLASS, LONG_CLASS, INT_CLASS, INT_CLASS,
                 FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                 FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
            if not ok:
                raise RuntimeError("Channel semantics draw rejected: " + str(self._surface_future(
                    generation, renderer_id, "nativeGraphicsLastError")))

        try:
            r8 = create_texture()
            rg8 = create_texture()
            rgba = create_texture()
            r_pixels = bytearray(width * height)
            rg_pixels = bytearray(width * height * 2)
            rgba_pixels = bytearray(width * height * 4)
            for y in range(height):
                for x in range(width):
                    red = int(255 * x / (width - 1))
                    green = int(255 * y / (height - 1))
                    index = y * width + x
                    r_pixels[index] = red
                    rg_pixels[index * 2] = red
                    rg_pixels[index * 2 + 1] = green
                    offset = index * 4
                    rgba_pixels[offset:offset + 4] = bytes((255, 150, 35, 255))
            upload(r8, r_pixels, 2)
            upload(rg8, rg_pixels, 3)
            upload(rgba, rgba_pixels, 0)

            began = bool(self._surface_future(
                generation, renderer_id, "nativeFrameBegin",
                (Integer(renderer_id), Float(0.025), Float(0.035), Float(0.055), Float(1.0)),
                (INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
            if not began:
                raise RuntimeError("Unable to begin channel semantics frame")
            try:
                draw(r8, 0, 1, 0, 0.04, 0.10, 0.43, 0.32)
                draw(r8, 0, 2, 0, 0.53, 0.10, 0.43, 0.32)
                draw(rg8, 0, 3, 0, 0.04, 0.54, 0.43, 0.32)
                draw(rgba, r8, 0, 2, 0.53, 0.54, 0.43, 0.32)
            finally:
                ended = bool(self._surface_future(
                    generation, renderer_id, "nativeFrameEnd",
                    (Integer(renderer_id),), (INT_CLASS,)))
            if not ended:
                raise RuntimeError("Channel semantics frame present failed")
            self.log("Channel semantics visual frame presented: R8 grayscale, R8-as-alpha, RG8 R-as-gray/G-as-alpha, R8 red-channel mask.")
            Thread.sleep(3000)
            self._ensure_surface_test_active(generation, renderer_id)
            self._status = "Успех: явная интерпретация R/RG-каналов и выбор красного/зелёного канала маски."
            self.log(self._status)
        finally:
            with self._lock:
                still_owned = (not self._unloading and self._renderer_id == renderer_id
                               and self._surface_generation == generation)
            if still_owned:
                for handle in handles:
                    try:
                        self._surface_future(generation, renderer_id, "nativeDeleteTexture",
                            (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS))
                    except Exception:
                        break

    def _run_multi_mask_test(self, renderer_id, generation):
        self.log("Multi-mask composition: two independent R8 masks combined in one GPU shader pass.")
        handles = []
        width, height = 96, 64

        def create_texture():
            handle = int(self._surface_future(generation, renderer_id, "nativeCreateTexture",
                (Integer(renderer_id),), (INT_CLASS,)))
            if handle <= 0:
                raise RuntimeError("Multi-mask texture allocation failed")
            handles.append(handle)
            return handle

        def upload(handle, values, pixel_format):
            buffer = ByteBuffer.allocateDirect(len(values))
            for value in values:
                buffer.put(value if value < 128 else value - 256)
            buffer.flip()
            ok = bool(self._surface_future(generation, renderer_id, "nativeUploadTextureFormat",
                (Integer(renderer_id), Long(handle), buffer, Integer(width), Integer(height), Integer(pixel_format)),
                (INT_CLASS, LONG_CLASS, BYTEBUFFER_CLASS, INT_CLASS, INT_CLASS, INT_CLASS)))
            if not ok:
                raise RuntimeError("Multi-mask upload failed: " + str(self._surface_future(
                    generation, renderer_id, "nativeGraphicsLastError")))

        try:
            source = create_texture()
            mask_x = create_texture()
            mask_y = create_texture()
            source_pixels = []
            mask_x_pixels = []
            mask_y_pixels = []
            for y in range(height):
                for x in range(width):
                    source_pixels.extend((255, 190, 55, 255))
                    mask_x_pixels.append((x * 255) // (width - 1))
                    mask_y_pixels.append((y * 255) // (height - 1))
            upload(source, source_pixels, 0)
            upload(mask_x, mask_x_pixels, 2)
            upload(mask_y, mask_y_pixels, 2)

            began = bool(self._surface_future(generation, renderer_id, "nativeFrameBegin",
                (Integer(renderer_id), Float(0.025), Float(0.035), Float(0.055), Float(1.0)),
                (INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
            if not began:
                raise RuntimeError("Unable to begin multi-mask frame")
            try:
                regions = [
                    (0, 0.04, 0.10, "multiply"),
                    (1, 0.52, 0.10, "minimum"),
                    (2, 0.04, 0.54, "maximum"),
                    (3, 0.52, 0.54, "clamped-add"),
                ]
                for mode, x, y, label in regions:
                    drawn = bool(self._surface_future(generation, renderer_id, "nativeDrawTextureRegionMultiMask",
                        (Integer(renderer_id), Long(source), Long(mask_x), Long(mask_y),
                         Integer(2), Integer(2), Integer(mode), Integer(0),
                         Float(x), Float(y), Float(0.44), Float(0.34), Float(0.0), Float(1.0),
                         Float(0.0), Float(0.0), Float(1.0), Float(1.0)),
                        (INT_CLASS, LONG_CLASS, LONG_CLASS, LONG_CLASS, INT_CLASS, INT_CLASS, INT_CLASS, INT_CLASS,
                         FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                         FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
                    if not drawn:
                        raise RuntimeError("Multi-mask " + label + " draw failed: " + str(self._surface_future(
                            generation, renderer_id, "nativeGraphicsLastError")))
                invalid = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionMultiMask",
                    (Integer(renderer_id), Long(source), Long(mask_x), Long(mask_y),
                     Integer(2), Integer(2), Integer(4), Integer(0),
                     Float(0.1), Float(0.1), Float(0.2), Float(0.2), Float(0.0), Float(1.0),
                     Float(0.0), Float(0.0), Float(1.0), Float(1.0)),
                    (INT_CLASS, LONG_CLASS, LONG_CLASS, LONG_CLASS, INT_CLASS, INT_CLASS, INT_CLASS, INT_CLASS,
                     FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                     FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
                if bool(invalid):
                    raise RuntimeError("Multi-mask API accepted an invalid combine mode.")
            finally:
                ended = bool(self._surface_future(generation, renderer_id, "nativeFrameEnd",
                    (Integer(renderer_id),), (INT_CLASS,)))
            if not ended:
                raise RuntimeError("Multi-mask frame present failed")
            self.log("Multi-mask visual frame presented: multiply, minimum, maximum and clamped-add; two R8 masks sampled in one GPU pass.")
            Thread.sleep(3500)
            self._ensure_surface_test_active(generation, renderer_id)
            self._status = "Успех: две независимые GPU-маски и четыре режима объединения."
            self.log(self._status)
        finally:
            with self._lock:
                still_owned = (not self._unloading and self._renderer_id == renderer_id
                               and self._surface_generation == generation)
            if still_owned:
                for handle in handles:
                    try:
                        self._surface_future(generation, renderer_id, "nativeDeleteTexture",
                            (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS))
                    except Exception:
                        break

    def _run_blend_mode_test(self, renderer_id, generation):
        self.log("Layer blend modes: normal, additive, multiply and screen; GPU fixed-function blending per layer.")
        handles = []
        width, height = 96, 64

        def create_texture():
            handle = int(self._surface_future(generation, renderer_id, "nativeCreateTexture",
                (Integer(renderer_id),), (INT_CLASS,)))
            if handle <= 0:
                raise RuntimeError("Blend-mode texture allocation failed")
            handles.append(handle)
            return handle

        def upload(handle, rgba):
            buffer = ByteBuffer.allocateDirect(len(rgba))
            for value in rgba:
                buffer.put(value if value < 128 else value - 256)
            buffer.flip()
            ok = bool(self._surface_future(generation, renderer_id, "nativeUploadTextureFormat",
                (Integer(renderer_id), Long(handle), buffer, Integer(width), Integer(height), Integer(0)),
                (INT_CLASS, LONG_CLASS, BYTEBUFFER_CLASS, INT_CLASS, INT_CLASS, INT_CLASS)))
            if not ok:
                raise RuntimeError("Blend-mode texture upload failed: " + str(self._surface_future(
                    generation, renderer_id, "nativeGraphicsLastError")))

        try:
            backdrop = create_texture()
            overlay = create_texture()
            backdrop_pixels = []
            overlay_pixels = []
            for _ in range(width * height):
                backdrop_pixels.extend((36, 92, 176, 255))
                overlay_pixels.extend((238, 92, 38, 160))
            upload(backdrop, backdrop_pixels)
            upload(overlay, overlay_pixels)

            began = bool(self._surface_future(generation, renderer_id, "nativeFrameBegin",
                (Integer(renderer_id), Float(0.025), Float(0.035), Float(0.055), Float(1.0)),
                (INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
            if not began:
                raise RuntimeError("Unable to begin blend-mode frame")
            try:
                regions = [
                    (0, 0.04, 0.10, "normal"),
                    (1, 0.52, 0.10, "additive"),
                    (2, 0.04, 0.54, "multiply"),
                    (3, 0.52, 0.54, "screen"),
                ]
                for mode, x, y, label in regions:
                    base_drawn = bool(self._surface_future(generation, renderer_id, "nativeDrawTextureRegionBlend",
                        (Integer(renderer_id), Long(backdrop), Integer(0),
                         Float(x), Float(y), Float(0.44), Float(0.34), Float(0.0), Float(1.0)),
                        (INT_CLASS, LONG_CLASS, INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                         FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
                    if not base_drawn:
                        raise RuntimeError("Blend-mode backdrop draw failed: " + str(self._surface_future(
                            generation, renderer_id, "nativeGraphicsLastError")))
                    overlay_drawn = bool(self._surface_future(generation, renderer_id, "nativeDrawTextureRegionBlend",
                        (Integer(renderer_id), Long(overlay), Integer(mode),
                         Float(x), Float(y), Float(0.44), Float(0.34), Float(0.0), Float(1.0)),
                        (INT_CLASS, LONG_CLASS, INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                         FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
                    if not overlay_drawn:
                        raise RuntimeError("Blend mode " + label + " draw failed: " + str(self._surface_future(
                            generation, renderer_id, "nativeGraphicsLastError")))
                invalid = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionBlend",
                    (Integer(renderer_id), Long(overlay), Integer(4),
                     Float(0.1), Float(0.1), Float(0.2), Float(0.2), Float(0.0), Float(1.0)),
                    (INT_CLASS, LONG_CLASS, INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                     FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
                if bool(invalid):
                    raise RuntimeError("Blend-mode API accepted invalid mode 4.")
            finally:
                ended = bool(self._surface_future(generation, renderer_id, "nativeFrameEnd",
                    (Integer(renderer_id),), (INT_CLASS,)))
            if not ended:
                raise RuntimeError("Blend-mode frame present failed")
            self.log("Blend-mode visual frame presented: normal, additive, multiply and screen; translucent overlay over a shared backdrop.")
            Thread.sleep(4000)
            self._ensure_surface_test_active(generation, renderer_id)
            self._status = "Успех: четыре режима смешивания слоёв."
            self.log(self._status)
        finally:
            with self._lock:
                still_owned = (not self._unloading and self._renderer_id == renderer_id
                               and self._surface_generation == generation)
            if still_owned:
                for handle in handles:
                    try:
                        self._surface_future(generation, renderer_id, "nativeDeleteTexture",
                            (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS))
                    except Exception:
                        break

    def _run_render_target_pool_soak_test(self, renderer_id, generation):
        cycles = 120
        stable_sizes = ((128, 96), (160, 96), (192, 128), (256, 144))
        pressure_sizes = ((80, 80), (88, 88))
        stable_bytes = sum(width * height * 4 for width, height in stable_sizes)
        pressure_cycles = cycles // 10
        expected_allocations = 4
        expected_reuses = 0
        expected_misses = 4
        expected_rejections = 0
        handles = []
        sentinel = 0
        started = time.monotonic()
        self.log("Render Target Pool Soak: cycles=120; four stable exact-size targets per cycle; every tenth cycle adds two pressure targets; no unbounded allocations.")
        self._update_diagnostic_overlay("RENDER TARGET POOL SOAK\nПодготовка ресурсов…", "running")
        self.log("Pool soak limits: entries=4, pool_budget=33554432, session_budget=134217728; expected stable cache bytes=" + str(stable_bytes))

        def read_stats(handle):
            raw = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS)))
            values = {}
            for token in raw.split():
                if "=" not in token:
                    continue
                key, value = token.split("=", 1)
                try:
                    values[key] = int(value)
                except Exception:
                    continue
            required = ("rt_allocations", "rt_reuses", "rt_pool_misses",
                        "rt_pool_rejections", "rt_pool_count", "rt_pool_bytes",
                        "rt_active_count", "rt_active_render_target_bytes",
                        "rt_active_bytes", "gpu_committed_bytes")
            missing = [key for key in required if key not in values]
            if missing:
                raise RuntimeError("ResourceManager soak statistics missing " + repr(missing) + ": " + raw)
            return values, raw

        def create_target(width, height):
            handle = int(self._surface_future(generation, renderer_id, "nativeRenderTargetCreate",
                (Integer(renderer_id), Integer(width), Integer(height)),
                (INT_CLASS, INT_CLASS, INT_CLASS)))
            if handle <= 0:
                raise RuntimeError("Pool soak target allocation failed at " + str(width) + "x" + str(height)
                                   + ": " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            entry = (handle, width, height, width * height * 4)
            handles.append(entry)
            return entry

        def release_target(entry):
            handle = entry[0]
            ok = bool(self._surface_future(generation, renderer_id, "nativeDeleteTexture",
                (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS)))
            if not ok:
                raise RuntimeError("Pool soak target release failed: "
                                   + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            handles.remove(entry)

        def assert_snapshot(values, cycle, stage, active_count, active_bytes,
                            pool_count, pool_bytes, allocations, reuses, misses, rejections):
            expected = {
                "rt_allocations": allocations,
                "rt_reuses": reuses,
                "rt_pool_misses": misses,
                "rt_pool_rejections": rejections,
                "rt_pool_count": pool_count,
                "rt_pool_bytes": pool_bytes,
                "rt_active_count": active_count,
                "rt_active_render_target_bytes": active_bytes,
                "rt_active_bytes": active_bytes,
                "gpu_committed_bytes": pool_bytes + active_bytes,
            }
            mismatches = []
            for key, value in expected.items():
                if values.get(key) != value:
                    mismatches.append(key + "=" + str(values.get(key)) + " (expected " + str(value) + ")")
            if mismatches:
                raise RuntimeError("Pool soak accounting mismatch at cycle " + str(cycle)
                                   + " stage=" + stage + ": " + ", ".join(mismatches))

        try:
            sentinel = int(self._surface_future(generation, renderer_id, "nativeCreateTexture",
                (Integer(renderer_id),), (INT_CLASS,)))
            if sentinel <= 0:
                raise RuntimeError("Pool soak could not create the read-only statistics sentinel")

            for cycle in range(1, cycles + 1):
                self._ensure_surface_test_active(generation, renderer_id)
                cycle_entries = []
                for width, height in stable_sizes:
                    cycle_entries.append(create_target(width, height))

                pressure = (cycle % 10 == 0)
                if pressure:
                    for width, height in pressure_sizes:
                        cycle_entries.append(create_target(width, height))
                    expected_allocations += 2
                    expected_misses += 2

                active_bytes = sum(entry[3] for entry in cycle_entries)
                expected_active_count = len(cycle_entries)
                values, raw = read_stats(sentinel)
                assert_snapshot(values, cycle, "acquire", expected_active_count, active_bytes,
                                0, 0, expected_allocations, expected_reuses,
                                expected_misses, expected_rejections)

                released_stable = 0
                released_stable_bytes = 0
                released_pressure = 0
                for entry in cycle_entries:
                    release_target(entry)
                    active_bytes -= entry[3]
                    if entry[1:3] in stable_sizes:
                        released_stable += 1
                        released_stable_bytes += entry[3]
                        pool_count = released_stable
                        pool_bytes = released_stable_bytes
                    else:
                        released_pressure += 1
                        pool_count = 4
                        pool_bytes = stable_bytes
                        expected_rejections += 1

                    values, raw = read_stats(sentinel)
                    remaining_count = len(handles)
                    assert_snapshot(values, cycle, "release", remaining_count, active_bytes,
                                    pool_count, pool_bytes, expected_allocations,
                                    expected_reuses, expected_misses, expected_rejections)

                if pressure:
                    # The two pressure targets are intentionally rejected by the full four-entry cache.
                    if released_pressure != 2:
                        raise RuntimeError("Pool soak pressure cycle did not release both extra targets")

                values, raw = read_stats(sentinel)
                assert_snapshot(values, cycle, "cycle-complete", 0, 0, 4, stable_bytes,
                                expected_allocations, expected_reuses, expected_misses,
                                expected_rejections)
                expected_reuses = cycle * 4

                if cycle % 10 == 0 or cycle == 1 or cycle == cycles:
                    elapsed = time.monotonic() - started
                    filled = (cycle * 20) // cycles
                    bar = "█" * filled + "░" * (20 - filled)
                    percent = (cycle * 100) // cycles
                    overlay = ("RENDER TARGET POOL SOAK\n" + bar + " " + str(percent) + "%"
                               + "\nЦикл " + str(cycle) + "/" + str(cycles)
                               + " · Pool " + str(values["rt_pool_count"]) + "/4"
                               + " · " + str(values["rt_pool_bytes"] // 1024) + " KiB"
                               + "\nReuse " + str(values["rt_reuses"])
                               + " · Reject " + str(values["rt_pool_rejections"]))
                    self._update_diagnostic_overlay(overlay, "running")
                    self.log("POOL SOAK PROGRESS: cycle=" + str(cycle) + "/" + str(cycles)
                             + " allocations=" + str(values["rt_allocations"])
                             + " reuses=" + str(values["rt_reuses"])
                             + " misses=" + str(values["rt_pool_misses"])
                             + " rejections=" + str(values["rt_pool_rejections"])
                             + " pool_count=" + str(values["rt_pool_count"])
                             + " pool_bytes=" + str(values["rt_pool_bytes"])
                             + " active_count=" + str(values["rt_active_count"])
                             + " gpu_committed_bytes=" + str(values["gpu_committed_bytes"])
                             + " elapsed=" + ("%.2f" % elapsed) + "s")

            final_values, final_raw = read_stats(sentinel)
            elapsed = time.monotonic() - started
            if (final_values["rt_reuses"] != (cycles - 1) * 4
                    or final_values["rt_pool_rejections"] != pressure_cycles * 2
                    or final_values["rt_pool_count"] != 4
                    or final_values["rt_pool_bytes"] != stable_bytes
                    or final_values["rt_active_count"] != 0
                    or final_values["gpu_committed_bytes"] != stable_bytes):
                raise RuntimeError("Pool soak final invariants failed: " + final_raw)
            self.log("RENDER_TARGET_POOL_SOAK PASS: cycles=" + str(cycles)
                     + " stable_reuses=" + str(final_values["rt_reuses"])
                     + " allocations=" + str(final_values["rt_allocations"])
                     + " expected_pressure_rejections=" + str(final_values["rt_pool_rejections"])
                     + " pool_entries=4 pool_bytes=" + str(final_values["rt_pool_bytes"])
                     + " active_render_targets=0 gpu_committed_bytes=" + str(final_values["gpu_committed_bytes"])
                     + " elapsed=" + ("%.2f" % elapsed) + "s")
            self._status = "Успех: Render Target Pool Soak — 120 циклов; повторное использование, bounded cache и учёт памяти стабильны."
            self.log(self._status)
            self._update_diagnostic_overlay("RENDER TARGET POOL SOAK\nPASS · 120/120 циклов\n476 reuse · 24 ожидаемых отказа\nПул: 4/4 · 348 KiB · GPU память стабильна", "success")
        finally:
            for entry in list(handles):
                try:
                    self._surface_future(generation, renderer_id, "nativeDeleteTexture",
                        (Integer(renderer_id), Long(entry[0])), (INT_CLASS, LONG_CLASS))
                    handles.remove(entry)
                except Exception:
                    pass
            if sentinel > 0:
                try:
                    self._surface_future(generation, renderer_id, "nativeDeleteTexture",
                        (Integer(renderer_id), Long(sentinel)), (INT_CLASS, LONG_CLASS))
                except Exception:
                    pass

    def _run_gpu_render_target_test(self, renderer_id, generation):
        self.log("GPU render targets: nested RGBA8 FBOs, transparent clears, premultiplied group output and parent-target restoration.")
        textures = []
        targets = []
        width, height = 96, 64
        frame_began = False
        active_depth = 0

        def create_texture():
            handle = int(self._surface_future(generation, renderer_id, "nativeCreateTexture",
                (Integer(renderer_id),), (INT_CLASS,)))
            if handle <= 0:
                raise RuntimeError("Render-target source texture allocation failed")
            textures.append(handle)
            return handle

        def create_target():
            handle = int(self._surface_future(generation, renderer_id, "nativeRenderTargetCreate",
                (Integer(renderer_id), Integer(256), Integer(256)), (INT_CLASS, INT_CLASS, INT_CLASS)))
            if handle <= 0:
                raise RuntimeError("GPU framebuffer render-target allocation failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            targets.append(handle)
            return handle

        def upload(handle, pixels):
            buffer = ByteBuffer.allocateDirect(len(pixels))
            for value in pixels:
                buffer.put(value if value < 128 else value - 256)
            buffer.flip()
            ok = bool(self._surface_future(generation, renderer_id, "nativeUploadTextureFormat",
                (Integer(renderer_id), Long(handle), buffer, Integer(width), Integer(height), Integer(0)),
                (INT_CLASS, LONG_CLASS, BYTEBUFFER_CLASS, INT_CLASS, INT_CLASS, INT_CLASS)))
            if not ok:
                raise RuntimeError("Render-target source upload failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))

        def begin(target, clear=(0.0, 0.0, 0.0, 0.0)):
            nonlocal active_depth
            ok = bool(self._surface_future(generation, renderer_id, "nativeRenderTargetBegin",
                (Integer(renderer_id), Long(target)) + tuple(Float(v) for v in clear),
                (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
            if ok:
                active_depth += 1
            return ok

        def end():
            nonlocal active_depth
            ok = bool(self._surface_future(generation, renderer_id, "nativeRenderTargetEnd",
                (Integer(renderer_id),), (INT_CLASS,)))
            if ok:
                active_depth -= 1
            return ok

        def draw(handle, x, y, w, h, opacity=1.0):
            ok = bool(self._surface_future(generation, renderer_id, "nativeDrawTextureRegionBlend",
                (Integer(renderer_id), Long(handle), Integer(0), Float(x), Float(y), Float(w), Float(h),
                 Float(0.0), Float(opacity)),
                (INT_CLASS, LONG_CLASS, INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                 FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
            if not ok:
                raise RuntimeError("Render-target layer draw failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))

        try:
            source_a = create_texture()
            source_b = create_texture()
            pixels_a = []
            pixels_b = []
            for y in range(height):
                for x in range(width):
                    pixels_a.extend((35 + x * 2, 95 + y * 2, 220, 180))
                    pixels_b.extend((240, 65 + x, 25 + y * 2, 180))
            upload(source_a, pixels_a)
            upload(source_b, pixels_b)

            outer, inner, level3, level4, level5 = [create_target() for _ in range(5)]
            invalid = self._surface_future(generation, renderer_id, "nativeRenderTargetCreate",
                (Integer(renderer_id), Integer(8192), Integer(8192)), (INT_CLASS, INT_CLASS, INT_CLASS))
            if int(invalid) != 0:
                raise RuntimeError("Render-target API accepted dimensions above its memory limit")

            frame_began = bool(self._surface_future(generation, renderer_id, "nativeFrameBegin",
                (Integer(renderer_id), Float(0.025), Float(0.035), Float(0.055), Float(1.0)),
                (INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
            if not frame_began:
                raise RuntimeError("Unable to begin render-target diagnostic frame")

            if not begin(outer) or not begin(inner) or not begin(level3) or not begin(level4):
                raise RuntimeError("Render-target nesting failed before depth limit")
            if begin(level5):
                raise RuntimeError("Render-target API accepted nesting deeper than four levels")
            if bool(self._surface_future(generation, renderer_id, "nativeFrameEnd",
                    (Integer(renderer_id),), (INT_CLASS,))):
                raise RuntimeError("Frame present was accepted while render target remained active")
            self.log("Render-target nesting guard: four levels accepted; fifth rejected; frame present blocked while an FBO is active.")
            for _ in range(3):
                if not end():
                    raise RuntimeError("Nested render-target parent restore failed")

            draw(source_a, 0.16, 0.12, 0.68, 0.76, 1.0)
            if not begin(inner):
                raise RuntimeError("Nested inner render target could not be reopened")
            draw(source_b, 0.36, 0.28, 0.48, 0.52, 1.0)
            if not end():
                raise RuntimeError("Nested render target failed to restore outer target")
            draw(inner, 0.0, 0.0, 1.0, 1.0, 1.0)
            if not end():
                raise RuntimeError("Outer render target failed to restore window framebuffer")

            draw(outer, 0.04, 0.12, 0.43, 0.74, 0.62)
            draw(source_a, 0.53, 0.12, 0.43, 0.74, 0.62)
            draw(source_b, 0.67, 0.28, 0.25, 0.48, 0.62)
            if end():
                raise RuntimeError("Render-target end was accepted with an empty target stack")
            ended = bool(self._surface_future(generation, renderer_id, "nativeFrameEnd",
                (Integer(renderer_id),), (INT_CLASS,)))
            frame_began = False
            if not ended:
                raise RuntimeError("Render-target diagnostic frame present failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            self.log("Render-target visual frame presented: isolated overlapping group at 62% opacity vs per-layer 62% opacity; nested FBO texture composited into its parent.")
            Thread.sleep(4500)
            self._ensure_surface_test_active(generation, renderer_id)
            self._status = "Успех: вложенные GPU render targets, premultiplied alpha, group opacity и восстановление родительского FBO."
            self.log(self._status)
        finally:
            with self._lock:
                still_owned = (not self._unloading and self._renderer_id == renderer_id
                               and self._surface_generation == generation)
            if still_owned:
                while active_depth > 0:
                    try:
                        if not end():
                            break
                    except Exception:
                        break
                if frame_began:
                    try:
                        self._surface_future(generation, renderer_id, "nativeFrameEnd",
                            (Integer(renderer_id),), (INT_CLASS,))
                    except Exception:
                        pass
                for handle in targets + textures:
                    try:
                        self._surface_future(generation, renderer_id, "nativeDeleteTexture",
                            (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS))
                    except Exception:
                        break

    def _run_render_target_pool_test(self, renderer_id, generation):
        self.log("Render-target pool: exact-size reuse, bounded cache (4 targets / 32 MiB), active-handle accounting and session memory budget.")
        handles = []
        frame_began = False
        try:
            def create(width, height):
                handle = int(self._surface_future(generation, renderer_id, "nativeRenderTargetCreate",
                    (Integer(renderer_id), Integer(width), Integer(height)),
                    (INT_CLASS, INT_CLASS, INT_CLASS)))
                if handle <= 0:
                    raise RuntimeError("Render-target pool allocation failed: " + str(
                        self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
                handles.append(handle)
                return handle

            def delete(handle):
                ok = bool(self._surface_future(generation, renderer_id, "nativeDeleteTexture",
                    (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS)))
                if not ok:
                    raise RuntimeError("Render-target pool release failed: " + str(
                        self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
                handles.remove(handle)

            first = create(128, 96)
            before = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(first)), (INT_CLASS, LONG_CLASS)))
            if "rt_allocations=" not in before:
                raise RuntimeError("Render-target pool statistics are missing: " + before)
            delete(first)

            reused = create(128, 96)
            stats = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(reused)), (INT_CLASS, LONG_CLASS)))
            if "rt_reuses=1" not in stats or "rt_pool_count=0" not in stats:
                raise RuntimeError("Exact-size render-target reuse was not observed: " + stats)
            self.log("ResourceManager snapshot after exact-size reuse: " + stats)

            frame_began = bool(self._surface_future(generation, renderer_id, "nativeFrameBegin",
                (Integer(renderer_id), Float(0.02), Float(0.03), Float(0.05), Float(1.0)),
                (INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
            if not frame_began:
                raise RuntimeError("Render-target pool diagnostic frame begin failed")
            began = bool(self._surface_future(generation, renderer_id, "nativeRenderTargetBegin",
                (Integer(renderer_id), Long(reused), Float(0.0), Float(0.0), Float(0.0), Float(0.0)),
                (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
            if not began:
                raise RuntimeError("Reused render target could not be bound: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            ended = bool(self._surface_future(generation, renderer_id, "nativeRenderTargetEnd",
                (Integer(renderer_id),), (INT_CLASS,)))
            if not ended:
                raise RuntimeError("Reused render target failed to restore framebuffer")
            presented = bool(self._surface_future(generation, renderer_id, "nativeFrameEnd",
                (Integer(renderer_id),), (INT_CLASS,)))
            frame_began = False
            if not presented:
                raise RuntimeError("Render-target pool frame presentation failed")

            delete(reused)

            # Exercise the shared 128 MiB budget without allocating the rejected 64 MiB target:
            # 49 MiB active FBO texture + 16 MiB pooled target leaves less than 64 MiB available.
            budget_texture = create(3584, 3584)
            budget_pool_target = create(2048, 2048)
            delete(budget_pool_target)
            expected_pool_bytes = 16 * 1024 * 1024 + (128 * 96 * 4)
            expected_active_bytes = 49 * 1024 * 1024
            budget_stats = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(budget_texture)), (INT_CLASS, LONG_CLASS)))
            if ("rt_pool_count=2" not in budget_stats
                    or "rt_pool_bytes=" + str(expected_pool_bytes) not in budget_stats
                    or "rt_active_bytes=" + str(expected_active_bytes) not in budget_stats):
                raise RuntimeError("Shared GPU budget setup/accounting mismatch: " + budget_stats)

            rejected_target = int(self._surface_future(generation, renderer_id, "nativeRenderTargetCreate",
                (Integer(renderer_id), Integer(4096), Integer(4096)),
                (INT_CLASS, INT_CLASS, INT_CLASS)))
            budget_error = str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError"))
            if rejected_target != 0 or "Session GPU texture budget exceeded" not in budget_error:
                raise RuntimeError("128 MiB shared GPU budget did not reject a 64 MiB target: handle="
                                   + str(rejected_target) + "; error=" + budget_error)
            after_rejection = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(budget_texture)), (INT_CLASS, LONG_CLASS)))
            if ("rt_pool_count=2" not in after_rejection
                    or "rt_pool_bytes=" + str(expected_pool_bytes) not in after_rejection
                    or "rt_active_bytes=" + str(expected_active_bytes) not in after_rejection):
                raise RuntimeError("Rejected allocation changed shared GPU budget accounting: " + after_rejection)
            self.log("ResourceManager snapshot at GPU budget limit: " + after_rejection)
            self.log("Успех: общий лимит 128 MiB учитывает активный FBO (49 MiB) и FBO-пул (16 MiB); запрос ещё 64 MiB отклонён до GPU-аллокации, статистика не изменилась.")
            delete(budget_texture)

            probe = create(112, 48)
            for width in (64, 72, 80, 88, 96):
                handle = create(width, 48)
                delete(handle)
            stats = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(probe)), (INT_CLASS, LONG_CLASS)))
            if "rt_pool_count=4" not in stats or "rt_pool_bytes=" not in stats:
                raise RuntimeError("Render-target pool bound was not enforced: " + stats)
            self.log("ResourceManager snapshot after bounded-pool test: " + stats)
            delete(probe)
            self.log("Успех: FBO переиспользуется без повторной GPU-аллокации; пул ограничен 4 буферами / 32 MiB, статистика учитывает активные и кэшированные render targets.")
            self._status = "Успех: render-target pooling, exact-size reuse and bounded GPU memory cache."
            self.log(self._status)
        finally:
            if frame_began:
                try:
                    self._surface_future(generation, renderer_id, "nativeFrameEnd",
                        (Integer(renderer_id),), (INT_CLASS,))
                except Exception:
                    pass
            for handle in list(handles):
                try:
                    self._surface_future(generation, renderer_id, "nativeDeleteTexture",
                        (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS))
                except Exception:
                    pass

    def _run_group_mask_blend_test(self, renderer_id, generation):
        self.log("Group composition: render isolated child layers to RGBA8 FBO, apply two masks to the completed group, then blend the masked group as one texture.")
        textures = []
        targets = []
        width, height = 96, 64
        frame_began = False
        active_depth = 0

        def create_texture():
            handle = int(self._surface_future(generation, renderer_id, "nativeCreateTexture",
                (Integer(renderer_id),), (INT_CLASS,)))
            if handle <= 0:
                raise RuntimeError("Group composition texture allocation failed")
            textures.append(handle)
            return handle

        def create_target():
            handle = int(self._surface_future(generation, renderer_id, "nativeRenderTargetCreate",
                (Integer(renderer_id), Integer(256), Integer(256)), (INT_CLASS, INT_CLASS, INT_CLASS)))
            if handle <= 0:
                raise RuntimeError("Group composition FBO allocation failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            targets.append(handle)
            return handle

        def upload(handle, pixels, pixel_format=0):
            buffer = ByteBuffer.allocateDirect(len(pixels))
            for value in pixels:
                buffer.put(value if value < 128 else value - 256)
            buffer.flip()
            ok = bool(self._surface_future(generation, renderer_id, "nativeUploadTextureFormat",
                (Integer(renderer_id), Long(handle), buffer, Integer(width), Integer(height), Integer(pixel_format)),
                (INT_CLASS, LONG_CLASS, BYTEBUFFER_CLASS, INT_CLASS, INT_CLASS, INT_CLASS)))
            if not ok:
                raise RuntimeError("Group composition texture upload failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))

        def begin(target, clear=(0.0, 0.0, 0.0, 0.0)):
            nonlocal active_depth
            ok = bool(self._surface_future(generation, renderer_id, "nativeRenderTargetBegin",
                (Integer(renderer_id), Long(target)) + tuple(Float(v) for v in clear),
                (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
            if ok:
                active_depth += 1
            return ok

        def end():
            nonlocal active_depth
            ok = bool(self._surface_future(generation, renderer_id, "nativeRenderTargetEnd",
                (Integer(renderer_id),), (INT_CLASS,)))
            if ok:
                active_depth -= 1
            return ok

        def draw_blend(handle, blend, x, y, w, h, opacity=1.0):
            ok = bool(self._surface_future(generation, renderer_id, "nativeDrawTextureRegionBlend",
                (Integer(renderer_id), Long(handle), Integer(blend), Float(x), Float(y), Float(w), Float(h),
                 Float(0.0), Float(opacity)),
                (INT_CLASS, LONG_CLASS, INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                 FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
            if not ok:
                raise RuntimeError("Group blend draw failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))

        try:
            child_a, child_b, backdrop, mask_a, mask_b = [create_texture() for _ in range(5)]
            group_target, masked_group = create_target(), create_target()

            child_a_pixels, child_b_pixels, backdrop_pixels = [], [], []
            mask_a_pixels, mask_b_pixels = [], []
            for y in range(height):
                for x in range(width):
                    child_a_pixels.extend((35 + x * 2, 85 + y * 2, 225, 210))
                    child_b_pixels.extend((245, 70 + x, 25 + y * 2, 190))
                    backdrop_pixels.extend((24, 48 + y, 105 + x, 255))
                    mask_a_pixels.append(int(255 * x / max(1, width - 1)))
                    mask_b_pixels.append(int(255 * y / max(1, height - 1)))
            upload(child_a, child_a_pixels)
            upload(child_b, child_b_pixels)
            upload(backdrop, backdrop_pixels)
            upload(mask_a, mask_a_pixels, 2)
            upload(mask_b, mask_b_pixels, 2)

            frame_began = bool(self._surface_future(generation, renderer_id, "nativeFrameBegin",
                (Integer(renderer_id), Float(0.018), Float(0.025), Float(0.045), Float(1.0)),
                (INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
            if not frame_began:
                raise RuntimeError("Unable to begin group mask/blend frame")

            if not begin(group_target):
                raise RuntimeError("Unable to begin isolated group target")
            draw_blend(child_a, 0, 0.08, 0.08, 0.84, 0.84, 1.0)
            draw_blend(child_b, 0, 0.32, 0.24, 0.56, 0.56, 0.92)
            if not end():
                raise RuntimeError("Unable to finish isolated group target")

            if not begin(masked_group):
                raise RuntimeError("Unable to begin masked-group target")
            masked = bool(self._surface_future(generation, renderer_id, "nativeDrawTextureRegionMultiMask",
                (Integer(renderer_id), Long(group_target), Long(mask_a), Long(mask_b),
                 Integer(2), Integer(2), Integer(0), Integer(0),
                 Float(0.0), Float(0.0), Float(1.0), Float(1.0), Float(0.0), Float(1.0),
                 Float(0.0), Float(0.0), Float(1.0), Float(1.0)),
                (INT_CLASS, LONG_CLASS, LONG_CLASS, LONG_CLASS, INT_CLASS, INT_CLASS, INT_CLASS, INT_CLASS,
                 FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                 FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS)))
            if not masked:
                raise RuntimeError("Applying two masks to completed group failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            if not end():
                raise RuntimeError("Unable to finish masked-group target")

            draw_blend(backdrop, 0, 0.0, 0.0, 1.0, 1.0, 1.0)
            boxes = ((0.04, 0.12), (0.28, 0.12), (0.52, 0.12), (0.76, 0.12))
            for mode, (x, y) in enumerate(boxes):
                draw_blend(masked_group, mode, x, y, 0.20, 0.76, 0.96)

            ended = bool(self._surface_future(generation, renderer_id, "nativeFrameEnd",
                (Integer(renderer_id),), (INT_CLASS,)))
            frame_began = False
            if not ended:
                raise RuntimeError("Group mask/blend frame present failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            self.log("Group composition visual frame presented: two child layers -> isolated FBO -> two independent R8 masks -> one masked group texture -> Normal/Additive/Multiply/Screen group blend.")
            Thread.sleep(4500)
            self._ensure_surface_test_active(generation, renderer_id)
            self._status = "Успех: маски применены к результату группы, затем вся группа смешана с фоном четырьмя режимами."
            self.log(self._status)
        finally:
            with self._lock:
                still_owned = (not self._unloading and self._renderer_id == renderer_id
                               and self._surface_generation == generation)
            if still_owned:
                while active_depth > 0:
                    try:
                        if not end():
                            break
                    except Exception:
                        break
                if frame_began:
                    try:
                        self._surface_future(generation, renderer_id, "nativeFrameEnd",
                            (Integer(renderer_id),), (INT_CLASS,))
                    except Exception:
                        pass
                for handle in targets + textures:
                    try:
                        self._surface_future(generation, renderer_id, "nativeDeleteTexture",
                            (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS))
                    except Exception:
                        break

    def _run_independent_texture_test(self, renderer_id, generation):
        self.log("Independent GPU textures: creating three separate handles.")
        handles = []
        try:
            for index in range(3):
                handle = int(self._surface_future(
                    generation, renderer_id, "nativeCreateTexture",
                    (Integer(renderer_id),), (INT_CLASS,)
                ))
                if handle <= 0:
                    raise RuntimeError("Native texture handle creation failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
                handles.append(handle)
                self.log("Texture handle created: " + str(handle))

            count = int(self._surface_future(
                generation, renderer_id, "nativeTextureCount",
                (Integer(renderer_id),), (INT_CLASS,)
            ))
            if count != 3:
                raise RuntimeError("Expected 3 independent textures, got " + str(count))
            self.log("Independent texture count: 3")

            dimensions = [(128, 128), (96, 64), (64, 96)]
            for index, handle in enumerate(handles):
                self._ensure_surface_test_active(generation, renderer_id)
                width, height = dimensions[index]
                pixels = self._surface_future(generation, renderer_id, 
                    "nativeCreateTestRgbaBuffer",
                    (Integer(width), Integer(height), Integer(index)),
                    (INT_CLASS, INT_CLASS, INT_CLASS)
                )
                uploaded = self._surface_future(
                    generation, renderer_id, "nativeUploadTexture",
                    (Integer(renderer_id), Long(handle), pixels, Integer(width), Integer(height)),
                    (INT_CLASS, LONG_CLASS, BYTEBUFFER_CLASS, INT_CLASS, INT_CLASS)
                )
                if not bool(uploaded):
                    raise RuntimeError("Texture upload failed for handle " + str(handle) + ": " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
                drawn = self._surface_future(
                    generation, renderer_id, "nativeDrawTexture",
                    (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS)
                )
                if not bool(drawn):
                    raise RuntimeError("Texture draw failed for handle " + str(handle) + ": " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
                stats = str(self._surface_future(
                    generation, renderer_id, "nativeTextureResourceStats",
                    (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS)
                ))
                self.log("Texture " + str(handle) + " initial stats: " + stats)
                if "allocations=1" not in stats or "updates=0" not in stats:
                    raise RuntimeError("Unexpected initial texture stats: " + stats)

            update_handle = handles[1]
            pixels = self._surface_future(generation, renderer_id, "nativeCreateTestRgbaBuffer", (Integer(96), Integer(64), Integer(2)), (INT_CLASS, INT_CLASS, INT_CLASS))
            updated = self._surface_future(
                generation, renderer_id, "nativeUploadTexture",
                (Integer(renderer_id), Long(update_handle), pixels, Integer(96), Integer(64)),
                (INT_CLASS, LONG_CLASS, BYTEBUFFER_CLASS, INT_CLASS, INT_CLASS)
            )
            if not bool(updated):
                raise RuntimeError("Same-size independent texture update failed")
            stats = str(self._surface_future(
                generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(update_handle)), (INT_CLASS, LONG_CLASS)
            ))
            self.log("Same-size texture update: " + stats)
            if "allocations=1" not in stats or "updates=1" not in stats:
                raise RuntimeError("Same-size update did not reuse GPU storage: " + stats)

            resize_handle = handles[2]
            pixels = self._surface_future(generation, renderer_id, "nativeCreateTestRgbaBuffer", (Integer(128), Integer(96), Integer(0)), (INT_CLASS, INT_CLASS, INT_CLASS))
            resized = self._surface_future(
                generation, renderer_id, "nativeUploadTexture",
                (Integer(renderer_id), Long(resize_handle), pixels, Integer(128), Integer(96)),
                (INT_CLASS, LONG_CLASS, BYTEBUFFER_CLASS, INT_CLASS, INT_CLASS)
            )
            if not bool(resized):
                raise RuntimeError("Independent texture resize failed")
            stats = str(self._surface_future(
                generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(resize_handle)), (INT_CLASS, LONG_CLASS)
            ))
            self.log("Dimension-change reallocation: " + stats)
            if "allocations=2" not in stats or "updates=0" not in stats or "size=128x96" not in stats:
                raise RuntimeError("Dimension change did not reallocate storage: " + stats)

            removed = handles[1]
            deleted = self._surface_future(
                generation, renderer_id, "nativeDeleteTexture",
                (Integer(renderer_id), Long(removed)), (INT_CLASS, LONG_CLASS)
            )
            if not bool(deleted):
                raise RuntimeError("Independent texture delete failed for handle " + str(removed))
            handles.remove(removed)
            count = int(self._surface_future(
                generation, renderer_id, "nativeTextureCount",
                (Integer(renderer_id),), (INT_CLASS,)
            ))
            if count != 2:
                raise RuntimeError("Expected 2 textures after deleting one, got " + str(count))
            self.log("Texture deletion verified; remaining handles: 2")

            for handle in list(handles):
                deleted = self._surface_future(
                    generation, renderer_id, "nativeDeleteTexture",
                    (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS)
                )
                if not bool(deleted):
                    raise RuntimeError("Final texture deletion failed for handle " + str(handle))
                handles.remove(handle)
            count = int(self._surface_future(
                generation, renderer_id, "nativeTextureCount",
                (Integer(renderer_id),), (INT_CLASS,)
            ))
            if count != 0:
                raise RuntimeError("Texture registry is not empty after cleanup: " + str(count))
            self._status = "Успех: 3 независимые GPU-текстуры; upload/update/reallocate/draw/delete проверены."
            self.log(self._status)
        finally:
            # If Surface teardown has started, nativeDetachSurface owns all
            # remaining texture cleanup. Never enqueue late GL deletes here.
            with self._lock:
                renderer_still_owned = (
                    not self._unloading
                    and self._renderer_id == renderer_id
                    and self._surface_generation == generation
                )
            if renderer_still_owned:
                for handle in list(handles):
                    try:
                        self._surface_future(
                            generation, renderer_id, "nativeDeleteTexture",
                            (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS)
                        )
                    except _SurfaceTestCancelled:
                        break
                    except Exception:
                        pass

    def _run_gaussian_blur_test(self, renderer_id, generation):
        self.log("Gaussian blur adapter: testing one-pass, two-pass, scratch reuse and resize.")
        handle = 0
        try:
            handle = int(self._surface_future(
                generation, renderer_id, "nativeCreateTexture",
                (Integer(renderer_id),), (INT_CLASS,)
            ))
            if handle <= 0:
                raise RuntimeError("Gaussian blur texture handle creation failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")
                ))

            pixels = self._surface_future(
                generation, renderer_id, "nativeCreateTestRgbaBuffer",
                (Integer(128), Integer(96), Integer(1)),
                (INT_CLASS, INT_CLASS, INT_CLASS)
            )
            uploaded = self._surface_future(
                generation, renderer_id, "nativeUploadTexture",
                (Integer(renderer_id), Long(handle), pixels, Integer(128), Integer(96)),
                (INT_CLASS, LONG_CLASS, BYTEBUFFER_CLASS, INT_CLASS, INT_CLASS)
            )
            if not bool(uploaded):
                raise RuntimeError("Gaussian blur source upload failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")
                ))

            active_bytes_by_pass = []
            for radius, expected_updates in ((6, 1), (16, 2)):
                self._ensure_surface_test_active(generation, renderer_id)
                blurred = self._surface_future(
                    generation, renderer_id, "nativeBlurTexture",
                    (Integer(renderer_id), Long(handle), Integer(radius)),
                    (INT_CLASS, LONG_CLASS, INT_CLASS)
                )
                if not bool(blurred):
                    raise RuntimeError("Gaussian blur radius " + str(radius) + " failed: " + str(
                        self._surface_future(generation, renderer_id, "nativeGraphicsLastError")
                    ))
                stats = str(self._surface_future(
                    generation, renderer_id, "nativeTextureResourceStats",
                    (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS)
                ))
                self.log("Gaussian blur radius=" + str(radius) + ": " + stats)
                if "allocations=1" not in stats or ("updates=" + str(expected_updates)) not in stats:
                    raise RuntimeError("Gaussian blur texture update counters mismatch: " + stats)
                marker = "rt_active_bytes="
                if marker not in stats:
                    raise RuntimeError("Gaussian blur memory accounting is unavailable: " + stats)
                active_bytes_by_pass.append(int(stats.split(marker, 1)[1].split()[0]))

            if active_bytes_by_pass[0] != active_bytes_by_pass[1]:
                raise RuntimeError("Same-size Gaussian blur did not reuse scratch storage: "
                                   + str(active_bytes_by_pass))
            drawn = self._surface_future(
                generation, renderer_id, "nativeDrawTexture",
                (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS)
            )
            if not bool(drawn):
                raise RuntimeError("Gaussian blur visual draw failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")
                ))
            self.log("Gaussian blur visual frame presented: radius=16, two separable iterations.")
            Thread.sleep(1200)

            self._ensure_surface_test_active(generation, renderer_id)
            pixels = self._surface_future(
                generation, renderer_id, "nativeCreateTestRgbaBuffer",
                (Integer(160), Integer(96), Integer(2)),
                (INT_CLASS, INT_CLASS, INT_CLASS)
            )
            resized = self._surface_future(
                generation, renderer_id, "nativeUploadTexture",
                (Integer(renderer_id), Long(handle), pixels, Integer(160), Integer(96)),
                (INT_CLASS, LONG_CLASS, BYTEBUFFER_CLASS, INT_CLASS, INT_CLASS)
            )
            if not bool(resized):
                raise RuntimeError("Gaussian blur source resize failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")
                ))
            blurred = self._surface_future(
                generation, renderer_id, "nativeBlurTexture",
                (Integer(renderer_id), Long(handle), Integer(16)),
                (INT_CLASS, LONG_CLASS, INT_CLASS)
            )
            if not bool(blurred):
                raise RuntimeError("Gaussian blur scratch resize failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")
                ))
            stats = str(self._surface_future(
                generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS)
            ))
            self.log("Gaussian blur scratch resize: " + stats)
            if "allocations=2" not in stats or "updates=3" not in stats or "size=160x96" not in stats:
                raise RuntimeError("Gaussian blur resize/update counters mismatch: " + stats)
            marker = "rt_active_bytes="
            if marker not in stats or int(stats.split(marker, 1)[1].split()[0]) == active_bytes_by_pass[1]:
                raise RuntimeError("Gaussian blur scratch budget did not reflect the resized target: " + stats)

            drawn = self._surface_future(
                generation, renderer_id, "nativeDrawTexture",
                (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS)
            )
            if not bool(drawn):
                raise RuntimeError("Resized Gaussian blur visual draw failed: " + str(
                    self._surface_future(generation, renderer_id, "nativeGraphicsLastError")
                ))
            self.log("Gaussian blur resized visual frame presented: 160x96, radius=16.")
            Thread.sleep(1200)
            self._status = "Успех: Gaussian blur 1/2-pass, scratch reuse/resize, memory accounting and visual output."
            self.log(self._status)
        finally:
            with self._lock:
                renderer_still_owned = (
                    not self._unloading
                    and self._renderer_id == renderer_id
                    and self._surface_generation == generation
                )
            if renderer_still_owned and handle > 0:
                try:
                    self._surface_future(
                        generation, renderer_id, "nativeDeleteTexture",
                        (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS)
                    )
                except Exception:
                    pass

    def _run_compositor_test(self, renderer_id, generation):
        self._ensure_surface_test_active(generation, renderer_id)
        self.log("Frame compositor: composing three overlapping GPU texture layers in one presented frame.")
        handles = []
        frame_started = False
        try:
            dimensions = [(128, 128), (96, 64), (64, 96)]
            for index, (width, height) in enumerate(dimensions):
                handle = int(self._surface_future(generation, renderer_id, "nativeCreateTexture", (Integer(renderer_id),), (INT_CLASS,)))
                if handle <= 0:
                    raise RuntimeError("Compositor texture creation failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
                handles.append(handle)
                pixels = self._surface_future(generation, renderer_id, "nativeCreateTestRgbaBuffer", (Integer(width), Integer(height), Integer(index)), (INT_CLASS, INT_CLASS, INT_CLASS))
                uploaded = self._surface_future(generation, renderer_id, "nativeUploadTexture", (Integer(renderer_id), Long(handle), pixels, Integer(width), Integer(height)), (INT_CLASS, LONG_CLASS, BYTEBUFFER_CLASS, INT_CLASS, INT_CLASS))
                if not bool(uploaded):
                    raise RuntimeError("Compositor texture upload failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))

            atlas_handle = int(self._surface_future(generation, renderer_id, "nativeCreateTexture", (Integer(renderer_id),), (INT_CLASS,)))
            if atlas_handle <= 0:
                raise RuntimeError("Atlas texture handle creation failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            handles.append(atlas_handle)
            atlas_pixels = self._surface_future(generation, renderer_id, "nativeCreateTestRgbaBuffer",
                (Integer(256), Integer(256), Integer(4)),
                (INT_CLASS, INT_CLASS, INT_CLASS))
            atlas_upload = self._surface_future(generation, renderer_id, "nativeUploadTexture",
                (Integer(renderer_id), Long(atlas_handle), atlas_pixels, Integer(256), Integer(256)),
                (INT_CLASS, LONG_CLASS, BYTEBUFFER_CLASS, INT_CLASS, INT_CLASS))
            if not bool(atlas_upload):
                raise RuntimeError("Atlas texture upload failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            atlas_sampling = self._surface_future(generation, renderer_id, "nativeSetTextureSampling",
                (Integer(renderer_id), Long(atlas_handle), Integer(1), Integer(1), Integer(0), Integer(0)),
                (INT_CLASS, LONG_CLASS, INT_CLASS, INT_CLASS, INT_CLASS, INT_CLASS))
            if not bool(atlas_sampling):
                raise RuntimeError("Atlas sampler configuration failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))

            # Separate solid-color marker atlas; variant 3 contains four opaque flat-color quadrants.
            marker_handle = int(self._surface_future(generation, renderer_id, "nativeCreateTexture", (Integer(renderer_id),), (INT_CLASS,)))
            if marker_handle <= 0:
                raise RuntimeError("Pivot marker texture handle creation failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            handles.append(marker_handle)
            marker_pixels = self._surface_future(generation, renderer_id, "nativeCreateTestRgbaBuffer",
                (Integer(256), Integer(256), Integer(3)),
                (INT_CLASS, INT_CLASS, INT_CLASS))
            marker_upload = self._surface_future(generation, renderer_id, "nativeUploadTexture",
                (Integer(renderer_id), Long(marker_handle), marker_pixels, Integer(256), Integer(256)),
                (INT_CLASS, LONG_CLASS, BYTEBUFFER_CLASS, INT_CLASS, INT_CLASS))
            if not bool(marker_upload):
                raise RuntimeError("Pivot marker texture upload failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            marker_sampling = self._surface_future(generation, renderer_id, "nativeSetTextureSampling",
                (Integer(renderer_id), Long(marker_handle), Integer(1), Integer(1), Integer(0), Integer(0)),
                (INT_CLASS, LONG_CLASS, INT_CLASS, INT_CLASS, INT_CLASS, INT_CLASS))
            if not bool(marker_sampling):
                raise RuntimeError("Pivot marker sampler configuration failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            self.log("Pivot markers: separate opaque solid-color atlas uploaded; marker geometry is independent of checker texture.")

            sampling = [
                (handles[0], 0, 0, 1, 2),  # nearest + repeat/mirrored repeat on POT texture
                (handles[1], 1, 1, 0, 0),  # linear + clamp on NPOT texture
                (handles[2], 0, 1, 0, 0),  # nearest minification, linear magnification
            ]
            for handle, min_filter, mag_filter, wrap_s, wrap_t in sampling:
                configured = self._surface_future(generation, renderer_id, "nativeSetTextureSampling",
                    (Integer(renderer_id), Long(handle), Integer(min_filter), Integer(mag_filter), Integer(wrap_s), Integer(wrap_t)),
                    (INT_CLASS, LONG_CLASS, INT_CLASS, INT_CLASS, INT_CLASS, INT_CLASS))
                if not bool(configured):
                    raise RuntimeError("Texture sampling configuration failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))

            invalid_sampling = self._surface_future(generation, renderer_id, "nativeSetTextureSampling",
                (Integer(renderer_id), Long(handles[0]), Integer(2), Integer(0), Integer(0), Integer(0)),
                (INT_CLASS, LONG_CLASS, INT_CLASS, INT_CLASS, INT_CLASS, INT_CLASS))
            if bool(invalid_sampling):
                raise RuntimeError("Native texture sampler accepted an invalid filter enum.")
            self.log("Texture sampling verified: nearest/linear filters and clamp/repeat/mirrored-repeat wrap modes; invalid enums rejected.")

            begin = self._surface_future(generation, renderer_id, "nativeFrameBegin",
                (Integer(renderer_id), Float(0.025), Float(0.035), Float(0.055), Float(1.0)),
                (INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
            if not bool(begin):
                raise RuntimeError("Compositor frame begin failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            frame_started = True

            mid_frame_sampling = self._surface_future(generation, renderer_id, "nativeSetTextureSampling",
                (Integer(renderer_id), Long(handles[0]), Integer(1), Integer(1), Integer(0), Integer(0)),
                (INT_CLASS, LONG_CLASS, INT_CLASS, INT_CLASS, INT_CLASS, INT_CLASS))
            if bool(mid_frame_sampling):
                raise RuntimeError("Texture sampling changed during an active compositor frame.")
            self.log("Texture sampling state verified: sampler changes are rejected during an active frame.")

            layers = [
                (handles[0], 0.0, 0.0, 1.0, 1.0, 0.0, 1.0),
                (handles[1], 0.10, 0.10, 0.56, 0.56, 0.12, 0.88),
                (handles[2], 0.43, 0.34, 0.46, 0.46, -0.18, 0.76),
            ]
            for handle, x, y, width, height, rotation, opacity in layers:
                drawn = self._surface_future(generation, renderer_id, "nativeDrawTextureRegion",
                    (Integer(renderer_id), Long(handle), Float(x), Float(y), Float(width), Float(height), Float(rotation), Float(opacity)),
                    (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
                if not bool(drawn):
                    raise RuntimeError("Compositor layer draw failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))

            invalid_uv = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionUv",
                (Integer(renderer_id), Long(atlas_handle), Float(0.03), Float(0.78),
                 Float(0.16), Float(0.16), Float(0.0), Float(1.0),
                 Float(-0.1), Float(0.0), Float(0.5), Float(0.5)),
                (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                 FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
            if bool(invalid_uv):
                raise RuntimeError("Atlas renderer accepted an out-of-range UV rectangle.")

            # Transparent RGBA patterns use linear filtering and four-texel inset UVs.
            atlas_cells = [
                (0.03, 0.78, 0.015625, 0.015625, 0.484375, 0.484375),
                (0.22, 0.78, 0.515625, 0.015625, 0.984375, 0.484375),
                (0.41, 0.78, 0.015625, 0.515625, 0.484375, 0.984375),
                (0.60, 0.78, 0.515625, 0.515625, 0.984375, 0.984375),
            ]
            for x, y, u0, v0, u1, v1 in atlas_cells:
                atlas_draw = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionUv",
                    (Integer(renderer_id), Long(atlas_handle),                     Float(x), Float(y), Float(0.16), Float(0.16), Float(0.0), Float(1.0),
                     Float(u0), Float(v0), Float(u1), Float(v1)),
                    (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                     FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
                if not bool(atlas_draw):
                    raise RuntimeError("Atlas alpha UV cell draw failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            # GPU-side color modulation: one atlas texture, distinct layer tints, no pixel rewrite.
            atlas_stats_before = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(atlas_handle)), (INT_CLASS, LONG_CLASS)))
            tint_layers = [
                (0.03, 0.58, 1.0, 0.28, 0.28, 1.0),
                (0.22, 0.58, 0.28, 1.0, 0.42, 1.0),
                (0.41, 0.58, 0.30, 0.48, 1.0, 1.0),
                (0.60, 0.58, 1.0, 0.82, 0.30, 0.72),
            ]
            for x, y, red, green, blue, tint_alpha in tint_layers:
                tinted = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionTint",
                    (Integer(renderer_id), Long(atlas_handle), Float(x), Float(y),
                     Float(0.16), Float(0.16), Float(0.0), Float(1.0),
                     Float(red), Float(green), Float(blue), Float(tint_alpha)),
                    (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                     FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
                if not bool(tinted):
                    raise RuntimeError("GPU layer tint draw failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            invalid_tint = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionTint",
                (Integer(renderer_id), Long(atlas_handle), Float(0.80), Float(0.58),
                 Float(0.16), Float(0.16), Float(0.0), Float(1.0),
                 Float(1.2), Float(1.0), Float(1.0), Float(1.0)),
                (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                 FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
            if bool(invalid_tint):
                raise RuntimeError("Native compositor accepted an out-of-range tint channel.")
            atlas_stats_after = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(atlas_handle)), (INT_CLASS, LONG_CLASS)))
            if atlas_stats_before != atlas_stats_after:
                raise RuntimeError("GPU tint unexpectedly changed texture allocation/update stats: "
                                   + atlas_stats_before + " -> " + atlas_stats_after)
            self.log("GPU color modulation: four independent RGBA tints rendered from one atlas texture; invalid tint rejected; no texture upload/allocation/update.")

            # GPU mask composition: source and mask textures stay resident on the GPU.
            source_stats_before = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(handles[0])), (INT_CLASS, LONG_CLASS)))
            mask_stats_before = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(atlas_handle)), (INT_CLASS, LONG_CLASS)))
            mask_modes = [0, 1, 0, 1]  # alpha, luminance, alpha, luminance
            for index, (x, y, u0, v0, u1, v1) in enumerate(atlas_cells):
                masked = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionMask",
                    (Integer(renderer_id), Long(handles[0]), Long(atlas_handle),
                     Float(x), Float(0.78), Float(0.16), Float(0.16), Float(0.0), Float(1.0),
                     Float(u0), Float(v0), Float(u1), Float(v1), Integer(mask_modes[index])),
                    (INT_CLASS, LONG_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                     FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, INT_CLASS))
                if not bool(masked):
                    raise RuntimeError("GPU alpha-mask draw failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            invalid_mask_mode = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionMask",
                (Integer(renderer_id), Long(handles[0]), Long(atlas_handle),
                 Float(0.80), Float(0.78), Float(0.16), Float(0.16), Float(0.0), Float(1.0),
                 Float(0.0), Float(0.0), Float(1.0), Float(1.0), Integer(2)),
                (INT_CLASS, LONG_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                 FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, INT_CLASS))
            if bool(invalid_mask_mode):
                raise RuntimeError("Native compositor accepted an invalid mask mode.")
            invalid_mask_handle = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionMask",
                (Integer(renderer_id), Long(handles[0]), Long(999999),
                 Float(0.80), Float(0.78), Float(0.16), Float(0.16), Float(0.0), Float(1.0),
                 Float(0.0), Float(0.0), Float(1.0), Float(1.0), Integer(0)),
                (INT_CLASS, LONG_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                 FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, INT_CLASS))
            if bool(invalid_mask_handle):
                raise RuntimeError("Native compositor accepted an unknown mask texture handle.")
            source_stats_after = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(handles[0])), (INT_CLASS, LONG_CLASS)))
            mask_stats_after = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(atlas_handle)), (INT_CLASS, LONG_CLASS)))
            if source_stats_before != source_stats_after or mask_stats_before != mask_stats_after:
                raise RuntimeError("GPU mask composition unexpectedly changed texture allocation/update stats.")
            self.log("GPU alpha masking: four layers use alpha/luminance from a separate atlas texture; invalid mode/handle rejected; no texture upload/allocation/update.")

            # Validate the pivot API while the main compositor frame is active.
            pivot_stats_before = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(handles[1])), (INT_CLASS, LONG_CLASS)))
            invalid_pivot = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionPivot",
                (Integer(renderer_id), Long(handles[1]), Float(0.79), Float(0.36),
                 Float(0.16), Float(0.10), Float(0.95), Float(1.0), Float(1.2), Float(0.5)),
                (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                 FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
            if bool(invalid_pivot):
                raise RuntimeError("Native compositor accepted an out-of-range rotation pivot.")
            pivot_stats_after = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(handles[1])), (INT_CLASS, LONG_CLASS)))
            if pivot_stats_before != pivot_stats_after:
                raise RuntimeError("GPU pivot transform unexpectedly changed texture allocation/update stats.")

            self.log("Atlas alpha/bleed diagnostic: 256x256 RGBA atlas, four transparent patterns, linear filtering, 4px inset UV; invalid bounds rejected.")

            end = self._surface_future(generation, renderer_id, "nativeFrameEnd", (Integer(renderer_id),), (INT_CLASS,))
            if not bool(end):
                raise RuntimeError("Compositor frame present failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            frame_started = False
            self.log("Compositor: 3 texture layers drawn with independent bounds, rotation and alpha; one eglSwapBuffers present.")

            stale_draw = self._surface_future(generation, renderer_id, "nativeDrawTextureRegion",
                (Integer(renderer_id), Long(handles[0]), Float(0.0), Float(0.0), Float(1.0), Float(1.0), Float(0.0), Float(1.0)),
                (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
            if bool(stale_draw):
                raise RuntimeError("Compositor accepted a layer draw outside an active frame.")
            # Dedicated final frame: isolated pivot grid with visible fixed-point markers.
            # The marker is drawn at the mathematical pivot location after each rotated quad.
            pivot_begin = self._surface_future(generation, renderer_id, "nativeFrameBegin",
                (Integer(renderer_id), Float(0.025), Float(0.035), Float(0.055), Float(1.0)),
                (INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
            if not bool(pivot_begin):
                raise RuntimeError("Pivot visual frame begin failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            frame_started = True

            baseline_x, baseline_y, baseline_w, baseline_h = 0.05, 0.08, 0.18, 0.12
            baseline = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionPivot",
                (Integer(renderer_id), Long(handles[1]), Float(baseline_x), Float(baseline_y),
                 Float(baseline_w), Float(baseline_h), Float(0.0), Float(1.0), Float(0.5), Float(0.5)),
                (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                 FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
            if not bool(baseline):
                raise RuntimeError("Unrotated pivot reference draw failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))

            pivot_cases = [
                ("TL", 0.08, 0.39, 0.0, 0.0),
                ("TR", 0.40, 0.39, 1.0, 0.0),
                ("BL", 0.72, 0.39, 0.0, 1.0),
                ("BR", 0.24, 0.70, 1.0, 1.0),
                ("C",  0.56, 0.70, 0.5, 0.5),
            ]
            for label, x, y, pivot_x, pivot_y in pivot_cases:
                width, height, angle = 0.16, 0.10, 0.7853982
                pivot_draw = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionPivot",
                    (Integer(renderer_id), Long(handles[1]), Float(x), Float(y),
                     Float(width), Float(height), Float(angle), Float(1.0),
                     Float(pivot_x), Float(pivot_y)),
                    (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                     FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
                if not bool(pivot_draw):
                    raise RuntimeError("Visible custom-pivot draw failed for " + label + ": " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))

                # Fixed pivot marker: a small unrotated square centered on the pivot.
                marker_x = x + width * pivot_x - 0.012
                marker_y = y + height * pivot_y - 0.012
                # Use the dedicated marker atlas' solid red quadrant as a high-contrast marker.
                # This keeps the marker independent of both checker and alpha-mask textures.
                marker = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionUv",
                    (Integer(renderer_id), Long(marker_handle), Float(marker_x), Float(marker_y),
                     Float(0.024), Float(0.024), Float(0.0), Float(1.0),
                     Float(0.0), Float(0.0), Float(0.5), Float(0.5)),
                    (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                     FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
                if not bool(marker):
                    raise RuntimeError("Pivot marker draw failed for " + label + ": " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
                self.log("Pivot case " + label + ": angle=0.7853982 rad (45 deg), pivot=("
                         + str(pivot_x) + "," + str(pivot_y) + "), marker=("
                         + str(marker_x) + "," + str(marker_y) + ").")

            pivot_present = self._surface_future(generation, renderer_id, "nativeFrameEnd", (Integer(renderer_id),), (INT_CLASS,))
            if not bool(pivot_present):
                raise RuntimeError("Pivot visual frame present failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            frame_started = False
            self.log("GPU transform visual frame presented: one unrotated reference + five separated 45-degree pivot cases (TL/TR/BL/BR/center), each with a fixed-point solid red atlas marker.")
            

            # Compare STRETCH, CONTAIN and COVER with one unchanged 96x64 source texture.
            fit_begin = self._surface_future(generation, renderer_id, "nativeFrameBegin",
                (Integer(renderer_id), Float(0.025), Float(0.035), Float(0.055), Float(1.0)),
                (INT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS))
            if not bool(fit_begin):
                raise RuntimeError("Image-fit visual frame begin failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            frame_started = True
            fit_stats_before = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(handles[1])), (INT_CLASS, LONG_CLASS)))
            invalid_fit = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionFit",
                (Integer(renderer_id), Long(handles[1]), Float(0.04), Float(0.40),
                 Float(0.30), Float(0.18), Float(0.0), Float(1.0), Integer(99)),
                (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                 FLOAT_CLASS, FLOAT_CLASS, INT_CLASS))
            if bool(invalid_fit):
                raise RuntimeError("Native image-fit API accepted an invalid mode.")
            fit_stats_after = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(handles[1])), (INT_CLASS, LONG_CLASS)))
            if fit_stats_before != fit_stats_after:
                raise RuntimeError("Image-fit validation unexpectedly changed texture resource stats.")
            fit_cases = [("STRETCH",0.03,0),("CONTAIN",0.35,1),("COVER",0.67,2)]
            for label, fit_x, fit_mode in fit_cases:
                fit_draw = self._surface_future(generation, renderer_id, "nativeDrawTextureRegionFit",
                    (Integer(renderer_id), Long(handles[1]), Float(fit_x), Float(0.40),
                     Float(0.30), Float(0.18), Float(0.0), Float(1.0), Integer(fit_mode)),
                    (INT_CLASS, LONG_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS, FLOAT_CLASS,
                     FLOAT_CLASS, FLOAT_CLASS, INT_CLASS))
                if not bool(fit_draw):
                    raise RuntimeError("Image-fit draw failed for " + label + ": " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
                self.log("Image fit " + label + ": source=96x64, destination x=" + str(fit_x) + ", y=0.40, w=0.30, h=0.18.")
            fit_stats_after_draws = str(self._surface_future(generation, renderer_id, "nativeTextureResourceStats",
                (Integer(renderer_id), Long(handles[1])), (INT_CLASS, LONG_CLASS)))
            if fit_stats_before != fit_stats_after_draws:
                raise RuntimeError("Image-fit draws unexpectedly changed texture allocation/update stats.")
            self.log("Image-fit modes: all three draws reused the same GPU texture storage.")
            fit_present = self._surface_future(generation, renderer_id, "nativeFrameEnd", (Integer(renderer_id),), (INT_CLASS,))
            if not bool(fit_present):
                raise RuntimeError("Image-fit visual frame present failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            frame_started = False
            self.log("GPU image-fit visual frame presented: three equal destination boxes compare STRETCH, CONTAIN and COVER using one unchanged 96x64 texture.")

            # Submit a declarative three-layer scene as one render-thread task.
            scene_future = self._surface_future(generation, renderer_id, 
                "nativeRenderSceneDiagnostic",
                (Integer(renderer_id), Long(handles[0]), Long(handles[1]), Long(handles[2])),
                (INT_CLASS, LONG_CLASS, LONG_CLASS, LONG_CLASS),
            )
            if scene_future is None or not bool(scene_future):
                raise RuntimeError("Ordered scene composition failed: " + str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError")))
            self.log("Scene composition verified: 3 ordered overlapping layers, independent texture handles, per-layer fit modes, one frame begin/present, one render-executor task.")
            self.log("SCENE_COMMAND_BUFFER PASS: layers=3; one render-executor task; one JNI entry; ordered native draws; one present.")

            # Persistent scene registry: add, edit, reorder, render, remove, render again.
            layer_ids = []
            add_signature = (INT_CLASS, LONG_CLASS, DOUBLE_CLASS, DOUBLE_CLASS, DOUBLE_CLASS,
                             DOUBLE_CLASS, DOUBLE_CLASS, DOUBLE_CLASS, INT_CLASS)
            layer_specs = [
                (0.04, 0.12, 0.52, 0.52, 0.0, 0.96, 0),
                (0.24, 0.25, 0.52, 0.52, 0.0, 0.88, 1),
                (0.48, 0.38, 0.46, 0.46, 0.0, 0.94, 2),
            ]
            for index, spec in enumerate(layer_specs):
                layer_id = int(self._surface_future(generation, renderer_id, 
                    "nativeSceneLayerAdd",
                    (Integer(renderer_id), Long(handles[index])) + tuple(Double(v) for v in spec[:6]) + (Integer(spec[6]),),
                    add_signature,
                ))
                if layer_id <= 0:
                    raise RuntimeError("Scene layer add failed at index " + str(index))
                layer_ids.append(layer_id)
            if int(self._surface_future(generation, renderer_id, "nativeSceneLayerCount", (Integer(renderer_id),), (INT_CLASS,))) != 3:
                raise RuntimeError("Scene layer count after add is not 3")

            render_signature = (INT_CLASS, DOUBLE_CLASS, DOUBLE_CLASS, DOUBLE_CLASS, DOUBLE_CLASS)
            scene_background = (Integer(renderer_id), Double(0.025), Double(0.035), Double(0.055), Double(1.0))
            # Hold each state long enough for a human to inspect it on a phone.
            scene_render_initial = self._surface_future(generation, renderer_id, "nativeSceneRender", scene_background, render_signature)
            if scene_render_initial is None or not bool(scene_render_initial):
                raise RuntimeError("Initial persistent scene render failed")
            self.log("Scene visual stage 1/3: three original layers — hold 0.5 seconds.")
            Thread.sleep(DIAGNOSTIC_VISUAL_HOLD_MS)
            self._ensure_surface_test_active(generation, renderer_id)

            update_signature = (INT_CLASS, INT_CLASS, DOUBLE_CLASS, DOUBLE_CLASS, DOUBLE_CLASS,
                                DOUBLE_CLASS, DOUBLE_CLASS, DOUBLE_CLASS, INT_CLASS)
            updated = bool(self._surface_future(generation, renderer_id, 
                "nativeSceneLayerUpdate",
                (Integer(renderer_id), Integer(layer_ids[1]),
                 Double(0.20), Double(0.20), Double(0.58), Double(0.58),
                 Double(0.12), Double(0.58), Integer(2)),
                update_signature,
            ))
            reordered = bool(self._surface_future(generation, renderer_id, 
                "nativeSceneLayerSetOrder",
                (Integer(renderer_id), Integer(layer_ids[2]), Integer(-1)),
                (INT_CLASS, INT_CLASS, INT_CLASS),
            ))
            if not updated or not reordered:
                raise RuntimeError("Scene layer update/reorder rejected")
            invalid_update = bool(self._surface_future(generation, renderer_id, 
                "nativeSceneLayerUpdate",
                (Integer(renderer_id), Integer(layer_ids[0]),
                 Double(0.90), Double(0.90), Double(0.40), Double(0.40),
                 Double(0.0), Double(1.0), Integer(0)),
                update_signature,
            ))
            if invalid_update:
                raise RuntimeError("Invalid out-of-bounds scene layer update was accepted")

            scene_render = self._surface_future(generation, renderer_id, "nativeSceneRender", scene_background, render_signature)
            if scene_render is None or not bool(scene_render):
                raise RuntimeError("Updated persistent scene render failed")
            self.log("Scene visual stage 2/3: middle layer moved/resized, opacity and fit changed; top layer reordered — hold 0.5 seconds.")
            Thread.sleep(DIAGNOSTIC_VISUAL_HOLD_MS)
            self._ensure_surface_test_active(generation, renderer_id)

            removed = bool(self._surface_future(generation, renderer_id, 
                "nativeSceneLayerRemove",
                (Integer(renderer_id), Integer(layer_ids[1])),
                (INT_CLASS, INT_CLASS),
            ))
            if not removed or int(self._surface_future(generation, renderer_id, "nativeSceneLayerCount", (Integer(renderer_id),), (INT_CLASS,))) != 2:
                raise RuntimeError("Scene layer removal/count verification failed")
            scene_render_after_remove = self._surface_future(generation, renderer_id, "nativeSceneRender", scene_background, render_signature)
            if scene_render_after_remove is None or not bool(scene_render_after_remove):
                raise RuntimeError("Scene render after removing one layer failed")
            self.log("Scene visual stage 3/3: middle layer removed; two layers remain — hold 0.5 seconds.")
            Thread.sleep(DIAGNOSTIC_VISUAL_HOLD_MS)
            self._ensure_surface_test_active(generation, renderer_id)
            count_before_clear = int(self._surface_future(generation, renderer_id, "nativeSceneLayerCount", (Integer(renderer_id),), (INT_CLASS,)))
            self.log("Scene clear diagnostic: entries before clear=" + str(count_before_clear))
            cleared_raw = self._surface_future(generation, renderer_id, "nativeSceneClear", (Integer(renderer_id),), (INT_CLASS,))
            cleared = int(cleared_raw)
            count_after_clear = int(self._surface_future(generation, renderer_id, "nativeSceneLayerCount", (Integer(renderer_id),), (INT_CLASS,)))
            self.log("Scene clear diagnostic: clear returned=" + str(cleared)
                     + "; entries after clear=" + str(count_after_clear))
            if cleared != count_before_clear or count_after_clear != 0:
                raise RuntimeError(
                    "Scene clear mismatch: before=" + str(count_before_clear)
                    + ", clear_return=" + str(cleared)
                    + ", after=" + str(count_after_clear)
                )
            if bool(self._surface_future(generation, renderer_id, 
                "nativeSceneLayerRemove",
                (Integer(renderer_id), Integer(layer_ids[1])),
                (INT_CLASS, INT_CLASS),
            )):
                raise RuntimeError("Removing an already removed scene layer unexpectedly succeeded")
            self.log("Persistent scene management verified: 3 stable layer IDs, initial render, parameter update, explicit reorder, invalid bounds rejected, updated render, single-layer removal, second render, clear; GPU textures remain independently owned.")
            # Hierarchical scene groups: nested order, inherited opacity/visibility and safe reparenting.
            group_add_sig = (INT_CLASS, INT_CLASS, INT_CLASS, DOUBLE_CLASS, INT_CLASS)
            group_a = int(self._surface_future(generation, renderer_id, "nativeSceneGroupAdd",
                (Integer(renderer_id), Integer(0), Integer(0), Double(0.75), Integer(1)), group_add_sig))
            group_b = int(self._surface_future(generation, renderer_id, "nativeSceneGroupAdd",
                (Integer(renderer_id), Integer(group_a), Integer(1), Double(0.50), Integer(1)), group_add_sig))
            group_c = int(self._surface_future(generation, renderer_id, "nativeSceneGroupAdd",
                (Integer(renderer_id), Integer(0), Integer(1), Double(0.90), Integer(1)), group_add_sig))
            group_d = int(self._surface_future(generation, renderer_id, "nativeSceneGroupAdd",
                (Integer(renderer_id), Integer(group_b), Integer(0), Double(0.80), Integer(1)), group_add_sig))
            group_e = int(self._surface_future(generation, renderer_id, "nativeSceneGroupAdd",
                (Integer(renderer_id), Integer(group_d), Integer(0), Double(0.90), Integer(1)), group_add_sig))
            group_f = int(self._surface_future(generation, renderer_id, "nativeSceneGroupAdd",
                (Integer(renderer_id), Integer(group_e), Integer(0), Double(1.0), Integer(1)), group_add_sig))
            if min(group_a, group_b, group_c, group_d, group_e) <= 0 or group_f != 0:
                raise RuntimeError("Scene group creation/depth limit validation failed")
            group_layer_ids = []
            for index, group_id in enumerate((group_a, group_d, group_c)):
                spec = layer_specs[index]
                layer_id = int(self._surface_future(generation, renderer_id, "nativeSceneLayerAdd",
                    (Integer(renderer_id), Long(handles[index])) + tuple(Double(v) for v in spec[:6]) + (Integer(spec[6]),),
                    add_signature))
                if layer_id <= 0:
                    raise RuntimeError("Scene group layer creation failed")
                group_layer_ids.append(layer_id)
                if not bool(self._surface_future(generation, renderer_id, "nativeSceneLayerSetGroup",
                    (Integer(renderer_id), Integer(layer_id), Integer(group_id)),
                    (INT_CLASS, INT_CLASS, INT_CLASS))):
                    raise RuntimeError("Scene layer group assignment failed")
            if int(self._surface_future(generation, renderer_id, "nativeSceneGroupCount",
                    (Integer(renderer_id),), (INT_CLASS,))) != 5:
                raise RuntimeError("Scene group count mismatch")
            if bool(self._surface_future(generation, renderer_id, "nativeSceneGroupSetParent",
                    (Integer(renderer_id), Integer(group_a), Integer(group_e)),
                    (INT_CLASS, INT_CLASS, INT_CLASS))):
                raise RuntimeError("Scene group cycle was accepted")
            if bool(self._surface_future(generation, renderer_id, "nativeSceneGroupRemove",
                    (Integer(renderer_id), Integer(group_a)), (INT_CLASS, INT_CLASS))):
                raise RuntimeError("Non-leaf scene group removal was accepted")
            group_render = self._surface_future(generation, renderer_id, "nativeSceneRender",
                scene_background, render_signature)
            if group_render is None or not bool(group_render):
                raise RuntimeError("Initial hierarchical scene group render failed")
            self.log("Scene groups visual stage 1/3: root + nested groups, inherited opacity and sibling order — hold 0.5 seconds.")
            Thread.sleep(DIAGNOSTIC_VISUAL_HOLD_MS)
            self._ensure_surface_test_active(generation, renderer_id)

            group_update_sig = (INT_CLASS, INT_CLASS, INT_CLASS, DOUBLE_CLASS, INT_CLASS)
            if not bool(self._surface_future(generation, renderer_id, "nativeSceneGroupUpdate",
                (Integer(renderer_id), Integer(group_a), Integer(0), Double(0.35), Integer(1)), group_update_sig)):
                raise RuntimeError("Scene group inherited-opacity update failed")
            group_render = self._surface_future(generation, renderer_id, "nativeSceneRender",
                scene_background, render_signature)
            if group_render is None or not bool(group_render):
                raise RuntimeError("Scene group opacity render failed")
            self.log("Scene groups visual stage 2/3: parent opacity changed; nested child receives multiplied inherited opacity — hold 0.5 seconds.")
            Thread.sleep(DIAGNOSTIC_VISUAL_HOLD_MS)
            self._ensure_surface_test_active(generation, renderer_id)

            if not bool(self._surface_future(generation, renderer_id, "nativeSceneGroupUpdate",
                (Integer(renderer_id), Integer(group_a), Integer(0), Double(0.35), Integer(0)), group_update_sig)):
                raise RuntimeError("Scene group visibility update failed")
            group_render = self._surface_future(generation, renderer_id, "nativeSceneRender",
                scene_background, render_signature)
            if group_render is None or not bool(group_render):
                raise RuntimeError("Scene group visibility render failed")
            self.log("Scene groups visual stage 3/3: parent hidden; its nested descendants are omitted while the sibling group remains — hold 0.5 seconds.")
            Thread.sleep(DIAGNOSTIC_VISUAL_HOLD_MS)
            self._ensure_surface_test_active(generation, renderer_id)

            if not bool(self._surface_future(generation, renderer_id, "nativeSceneGroupUpdate",
                (Integer(renderer_id), Integer(group_a), Integer(0), Double(0.75), Integer(1)), group_update_sig)):
                raise RuntimeError("Scene group visibility restore failed")
            if not bool(self._surface_future(generation, renderer_id, "nativeSceneGroupSetParent",
                (Integer(renderer_id), Integer(group_b), Integer(group_c)),
                (INT_CLASS, INT_CLASS, INT_CLASS))):
                raise RuntimeError("Scene group reparent operation failed")
            group_render = self._surface_future(generation, renderer_id, "nativeSceneRender",
                scene_background, render_signature)
            if group_render is None or not bool(group_render):
                raise RuntimeError("Reparented scene group render failed")
            for layer_id in group_layer_ids:
                if not bool(self._surface_future(generation, renderer_id, "nativeSceneLayerRemove",
                    (Integer(renderer_id), Integer(layer_id)), (INT_CLASS, INT_CLASS))):
                    raise RuntimeError("Scene group test layer cleanup failed")
            for group_id in (group_e, group_d, group_b, group_a, group_c):
                if not bool(self._surface_future(generation, renderer_id, "nativeSceneGroupRemove",
                    (Integer(renderer_id), Integer(group_id)), (INT_CLASS, INT_CLASS))):
                    raise RuntimeError("Scene group cleanup failed for group " + str(group_id))
            if int(self._surface_future(generation, renderer_id, "nativeSceneGroupCount",
                    (Integer(renderer_id),), (INT_CLASS,))) != 0:
                raise RuntimeError("Scene group registry did not return to zero")
            self.log("Успех: иерархия групп до 4 уровней, стабильный порядок, inherited opacity/visibility, reparent, cycle/depth guards and independent texture ownership.")
            self.log("Compositor state verified: layer draws outside an active frame are rejected.")
            self._status = "Успех: compositor + atlas + tint + alpha/luminance masks + custom pivots + STRETCH/CONTAIN/COVER + persistent layers + hierarchical scene groups + nested GPU render targets; визуальные кадры выведены."
            self.log(self._status)
        finally:
            with self._lock:
                renderer_still_owned = (
                    not self._unloading
                    and self._renderer_id == renderer_id
                    and self._surface_generation == generation
                )
            # Once Surface teardown starts, nativeDetachSurface owns GPU cleanup.
            # Do not enqueue late GL work after detach has begun.
            if renderer_still_owned and frame_started:
                try:
                    self._surface_future(generation, renderer_id, "nativeFrameEnd", (Integer(renderer_id),), (INT_CLASS,))
                except Exception:
                    pass
            if renderer_still_owned:
                for handle in list(handles):
                    try:
                        self._surface_future(generation, renderer_id, "nativeDeleteTexture", (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS))
                    except Exception:
                        pass

    def hook_private(self, class_name, name, parameter_types, after_callback):
        try:
            method = get_method(class_name, name, *parameter_types)
            if method is None:
                target_name = (
                    str(class_name.getName())
                    if not isinstance(class_name, str)
                    else class_name
                )
                raise RuntimeError("Метод " + target_name + "." + name + " не найден")
            self._engine.hook_method(method, after=after_callback)
            return True
        except Exception as exception:
            self.log_exception("Hook " + name + " skipped", exception)
            return False

    def _open_image_picker(self):
        try:
            fragment = get_last_fragment()
            if fragment is None:
                raise RuntimeError("Нет активного Telegram fragment")
            intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
            intent.addCategory(Intent.CATEGORY_OPENABLE)
            intent.setType("image/*")
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            intent.addFlags(Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION)

            # Telegram's LaunchActivity forwards picker results to the current
            # BaseFragment.onActivityResultFragment implementation.
            if not self._image_picker_hooked:
                fragment_class = fragment.getClass()
                fragment_class_name = str(fragment_class.getName())
                self.log("Image picker: resolving result callback on live class " + fragment_class_name)
                # Telegram's BaseFragment dispatches activity results through
                # onActivityResultFragment, not Fragment.onActivityResult.
                self._image_picker_hooked = self.hook_private(
                    fragment_class,
                    "onActivityResultFragment",
                    ("int", "int", "android.content.Intent"),
                    self._on_image_picker_result,
                )
            if not self._image_picker_hooked:
                raise RuntimeError("У текущего fragment не найден onActivityResultFragment(int, int, Intent)")
            run_on_ui_thread(lambda: fragment.startActivityForResult(intent, IMAGE_PICKER_REQUEST))
            self.log("Image picker: открыт системный выбор изображения.")
        except Exception as exception:
            self.log_exception("Image picker failed", exception)

    def _open_video_picker(self):
        try:
            fragment = get_last_fragment()
            if fragment is None:
                raise RuntimeError("Нет активного Telegram fragment")
            intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
            intent.addCategory(Intent.CATEGORY_OPENABLE)
            intent.setType("video/mp4")
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            intent.addFlags(Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION)
            if not self._image_picker_hooked:
                fragment_class = fragment.getClass()
                fragment_class_name = str(fragment_class.getName())
                self.log("Video picker: resolving result callback on live class " + fragment_class_name)
                self._image_picker_hooked = self.hook_private(
                    fragment_class,
                    "onActivityResultFragment",
                    ("int", "int", "android.content.Intent"),
                    self._on_image_picker_result,
                )
            if not self._image_picker_hooked:
                raise RuntimeError("У текущего fragment не найден onActivityResultFragment(int, int, Intent)")
            run_on_ui_thread(lambda: fragment.startActivityForResult(intent, VIDEO_PICKER_REQUEST))
            self.log("Video picker: открыт системный выбор MP4.")
        except Exception as exception:
            self.log_exception("Video picker failed", exception)

    def _on_image_picker_result(self, param):
        try:
            request, result, data = param.args
            request = int(request)
            if request not in (IMAGE_PICKER_REQUEST, VIDEO_PICKER_REQUEST):
                return
            source_name = "Image" if request == IMAGE_PICKER_REQUEST else "Video"
            if int(result) != Activity.RESULT_OK or data is None:
                self.log(source_name + " picker: выбор отменён.")
                return
            uri = data.getData()
            if uri is None:
                self.log(source_name + " picker: Android вернул пустой URI.")
                return
            try:
                flags = int(data.getFlags()) & int(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                if flags:
                    ApplicationLoader.applicationContext.getContentResolver().takePersistableUriPermission(uri, flags)
                    self.log(source_name + " source: persistable read permission acquired.")
            except Exception as permission_error:
                self.log(source_name + " source: persistent permission unavailable; current grant will be used: " + str(permission_error))
            if request == IMAGE_PICKER_REQUEST:
                self._selected_image_uri = uri
                self.log("Image source selected: " + str(uri))
                self._status = "Изображение выбрано; запусти EGL-тест для загрузки в GPU-сцену."
            else:
                self._selected_video_uri = uri
                self.log("Video source selected: " + str(uri))
                self._status = "MP4 выбран; запусти отдельную проверку Engine Video Texture Bridge."
        except Exception as exception:
            self.log_exception("Media picker result failed", exception)

    def _run_real_image_test(self, renderer_id, generation):
        self.log("Real image stage: entry; checking selected URI.")
        uri = self._selected_image_uri
        if uri is None:
            self.log("Real image stage skipped: сначала выбери изображение в настройках плагина.")
            return
        self.log("Real image stage: URI is present; beginning decode.")
        bitmap = None
        texture_id = 0
        layer_id = 0
        try:
            self._ensure_surface_test_active(generation, renderer_id)
            self.log("Real image stage: decoding Android content URI off the render thread.")
            self.log("Real image stage: invoking nativeDecodeImageUri (decode runs off render thread).")
            bitmap = self._call(
                "nativeDecodeImageUri",
                (ApplicationLoader.applicationContext, uri, Integer(4096)),
                (OBJECT_CLASS, OBJECT_CLASS, INT_CLASS),
            )
            if bitmap is None:
                raise RuntimeError("Image decoder returned null Bitmap")
            width = int(bitmap.getWidth())
            height = int(bitmap.getHeight())
            self.log("Image decoded: " + str(width) + "x" + str(height) + " ARGB_8888; bounded decode <=4096px / 16 MiB.")
            self._ensure_surface_test_active(generation, renderer_id)

            self.log("Real image stage: allocating independent GPU texture.")
            texture_id = int(self._surface_future(
                generation, renderer_id, "nativeCreateTexture",
                (Integer(renderer_id),), (INT_CLASS,),
            ))
            if texture_id <= 0:
                raise RuntimeError("Unable to allocate GPU texture for selected image")
            self.log("Real image stage: uploading decoded Bitmap as RGBA8.")
            uploaded = bool(self._surface_future(
                generation, renderer_id, "nativeUploadBitmapTexture",
                (Integer(renderer_id), Long(texture_id), bitmap),
                (INT_CLASS, LONG_CLASS, OBJECT_CLASS),
            ))
            if not uploaded:
                native_error = str(self._surface_future(
                    generation, renderer_id, "nativeGraphicsLastError"
                ))
                raise RuntimeError("Bitmap-to-GPU upload failed: " + native_error)
            self.log("Real image uploaded: Android Bitmap -> RGBA8 -> independent GPU texture.")

            add_signature = (
                INT_CLASS, LONG_CLASS, DOUBLE_CLASS, DOUBLE_CLASS, DOUBLE_CLASS,
                DOUBLE_CLASS, DOUBLE_CLASS, DOUBLE_CLASS, INT_CLASS,
            )
            self.log("Real image stage: adding COVER layer to persistent scene.")
            layer_id = int(self._surface_future(                generation, renderer_id, "nativeSceneLayerAdd",
                (Integer(renderer_id), Long(texture_id),
                 Double(0.0), Double(0.0), Double(1.0), Double(1.0),
                 Double(0.0), Double(1.0), Integer(2)),
                add_signature,
            ))
            if layer_id <= 0:
                raise RuntimeError("Unable to add selected image to persistent scene")
            render_signature = (INT_CLASS, DOUBLE_CLASS, DOUBLE_CLASS, DOUBLE_CLASS, DOUBLE_CLASS)
            self.log("Real image stage: diagnostic controls remain compact; full logs are available in a separate dialog.")
            self.log("Real image stage: submitting scene render/present.")
            rendered = bool(self._surface_future(
                generation, renderer_id, "nativeSceneRender",
                (Integer(renderer_id), Double(0.015), Double(0.02), Double(0.03), Double(1.0)),
                render_signature,
            ))
            if not rendered:
                raise RuntimeError("Selected image scene render failed")
            self.log("REAL IMAGE VISUAL CHECK: selected photo fills the Surface using COVER; hold 6 seconds.")
            Thread.sleep(6000)
            self._ensure_surface_test_active(generation, renderer_id)
            self._status = "Успех: выбранное Android-изображение декодировано, загружено в GPU и выведено через persistent scene."
            self.log(self._status)
        except Exception as exception:
            self.log_exception("Real image stage failed", exception)
            raise
        finally:
            if layer_id > 0:
                try:
                    self._surface_future(
                        generation, renderer_id, "nativeSceneLayerRemove",
                        (Integer(renderer_id), Integer(layer_id)),
                        (INT_CLASS, INT_CLASS),
                    )
                except Exception:
                    pass
            if texture_id > 0:
                try:
                    self._surface_future(
                        generation, renderer_id, "nativeDeleteTexture",
                        (Integer(renderer_id), Long(texture_id)),
                        (INT_CLASS, LONG_CLASS),
                    )
                except Exception:
                    pass
            if bitmap is not None:
                try:
                    bitmap.recycle()
                except Exception:
                    pass

    def _run_texture_lifecycle_stress_test(self, renderer_id, generation):
        self.log("Texture lifecycle stress: verifying 16-handle limit and automatic session teardown.")
        handles = []
        keep_for_teardown = False
        baseline = int(self._surface_future(
            generation, renderer_id, "nativeLiveTextureCount",
            (Integer(renderer_id),), (INT_CLASS,)
        ))
        try:
            for index in range(16):
                self._ensure_surface_test_active(generation, renderer_id)
                handle = int(self._surface_future(
                    generation, renderer_id, "nativeCreateTexture",
                    (Integer(renderer_id),), (INT_CLASS,)
                ))
                if handle <= 0:
                    raise RuntimeError("Texture allocation stopped before the 16-handle limit at index " + str(index))
                handles.append(handle)

            count = int(self._surface_future(
                generation, renderer_id, "nativeTextureCount",
                (Integer(renderer_id),), (INT_CLASS,)
            ))
            live = int(self._surface_future(
                generation, renderer_id, "nativeLiveTextureCount",
                (Integer(renderer_id),), (INT_CLASS,)
            ))
            if count != 16 or live != baseline + 16:
                raise RuntimeError("16-handle accounting mismatch: session=" + str(count) + " global=" + str(live))
            self.log("Texture handle limit: 16/16; global live handles=" + str(live))

            rejected = int(self._surface_future(
                generation, renderer_id, "nativeCreateTexture",
                (Integer(renderer_id),), (INT_CLASS,)
            ))
            self._ensure_surface_test_active(generation, renderer_id)
            error = str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError"))
            if rejected != 0 or "limit reached" not in error.lower():
                raise RuntimeError("17th texture was not rejected by the 16-handle limit; handle=" + str(rejected) + " error=" + error)
            self.log("Texture handle limit verified: 17th create rejected.")

            stale = handles.pop(0)
            deleted = bool(self._surface_future(
                generation, renderer_id, "nativeDeleteTexture",
                (Integer(renderer_id), Long(stale)), (INT_CLASS, LONG_CLASS)
            ))
            if not deleted:
                raise RuntimeError("Unable to delete texture to test handle reuse.")
            count = int(self._surface_future(
                generation, renderer_id, "nativeTextureCount",
                (Integer(renderer_id),), (INT_CLASS,)
            ))
            if count != 15:
                raise RuntimeError("Texture count did not drop after delete: " + str(count))

            double_delete = bool(self._surface_future(
                generation, renderer_id, "nativeDeleteTexture",
                (Integer(renderer_id), Long(stale)), (INT_CLASS, LONG_CLASS)
            ))
            stale_draw = bool(self._surface_future(
                generation, renderer_id, "nativeDrawTexture",
                (Integer(renderer_id), Long(stale)), (INT_CLASS, LONG_CLASS)
            ))
            if double_delete or stale_draw:
                raise RuntimeError("Deleted texture handle remained usable.")
            self.log("Stale handle rejected: double-delete and draw-after-delete both fail safely.")

            replacement = int(self._surface_future(
                generation, renderer_id, "nativeCreateTexture",
                (Integer(renderer_id),), (INT_CLASS,)
            ))
            if replacement <= 0 or replacement == stale:
                raise RuntimeError("Texture handle was not safely recreated after deletion.")
            handles.append(replacement)
            count = int(self._surface_future(
                generation, renderer_id, "nativeTextureCount",
                (Integer(renderer_id),), (INT_CLASS,)
            ))
            if count != 16:
                raise RuntimeError("Texture count after replacement is not 16: " + str(count))

            live = int(self._surface_future(
                generation, renderer_id, "nativeLiveTextureCount",
                (Integer(renderer_id),), (INT_CLASS,)
            ))
            if live != baseline + 16:
                raise RuntimeError("Global texture counter mismatch before teardown: " + str(live))
            self._expected_live_texture_count_after_cleanup = baseline
            keep_for_teardown = True
            self._status = "Успех: лимит 16 handle, отказ 17-го, stale-handle защита и подготовка автоочистки проверены."
            self.log("Leaving 16 live GPU texture handles for EGL session teardown; automatic cleanup will be checked after detach.")
            self.log(self._status)
        finally:
            if not keep_for_teardown:
                with self._lock:
                    renderer_still_owned = (
                        not self._unloading
                        and self._renderer_id == renderer_id
                        and self._surface_generation == generation
                    )
                if renderer_still_owned:
                    for handle in list(handles):
                        try:
                            self._surface_future(
                                generation, renderer_id, "nativeDeleteTexture",
                                (Integer(renderer_id), Long(handle)), (INT_CLASS, LONG_CLASS)
                            )
                        except _SurfaceTestCancelled:
                            break
                        except Exception:
                            pass


    def _run_runtime_lease_lifecycle_test(self, renderer_id, generation, surface):
        """Device soak: repeated Consumer lease -> renderer -> EGL/GPU -> lease release."""
        owner = "chatwall_engine_diagnostic_runtime_lease"
        future_class = Class.forName(String("java.util.concurrent.Future"))
        is_done_method = self._core_class.getDeclaredMethod(String("nativeFutureIsDone"), future_class)
        get_value_method = self._core_class.getDeclaredMethod(String("nativeFutureGet"), future_class)
        is_done_method.setAccessible(True)
        get_value_method.setAccessible(True)

        def await_future(future, label):
            if future is None:
                raise RuntimeError(label + ": Engine returned a null Future")
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                self._ensure_surface_test_active(generation, renderer_id)
                if bool(is_done_method.invoke(None, future)):
                    value = get_value_method.invoke(None, future)
                    if value is None:
                        raise RuntimeError(label + ": Future completed without a value")
                    return value
                time.sleep(0.01)
            raise RuntimeError(label + ": timed out after 10 seconds")

        self.log("RUNTIME_LEASE_LIFECYCLE: starting 8 renderer/EGL/GPU create-release cycles.")
        # The base diagnostic renderer must relinquish this Surface before a leased
        # renderer can attach it. It remains alive but detached until outer cleanup.
        detached = self._surface_future(
            generation, renderer_id, "nativeDetachSurface",
            (Integer(renderer_id),), (INT_CLASS,))
        if detached is None or not bool(detached):
            raise RuntimeError("RUNTIME_LEASE_LIFECYCLE: base renderer EGL detach failed")
        baseline_sessions = int(self._call("nativeGraphicsActiveSessionCount"))
        self.log("RUNTIME_LEASE_LIFECYCLE: baseline EGL sessions after base detach=" + str(baseline_sessions))

        for cycle in range(1, 9):
            self._ensure_surface_test_active(generation, renderer_id)
            runtime = self._engine.get_runtime_api(owner)["runtime"]
            leased_renderer = 0
            try:
                leased_renderer = int(runtime.create_renderer())
                self.log("RUNTIME_LEASE_LIFECYCLE: cycle " + str(cycle) + "/8 lease acquired; renderer=" + str(leased_renderer))
                session_id = int(await_future(runtime.attach_surface(leased_renderer, surface),
                                              "cycle " + str(cycle) + " Surface attach"))
                if session_id <= 0:
                    raise RuntimeError("cycle " + str(cycle) + ": leased EGL attach failed")
                texture_id = int(await_future(runtime.create_texture(leased_renderer),
                                              "cycle " + str(cycle) + " texture allocation"))
                target_id = int(await_future(runtime.create_render_target(leased_renderer, 128, 128),
                                             "cycle " + str(cycle) + " render-target allocation"))
                if texture_id <= 0 or target_id <= 0:
                    raise RuntimeError("cycle " + str(cycle) + ": GPU resource allocation returned an invalid handle")
                stats = runtime.resource_stats()
                if "owner=" + owner not in stats or "renderers=1" not in stats:
                    raise RuntimeError("cycle " + str(cycle) + ": renderer was not registered to its Consumer lease: " + stats)

                if cycle == 1:
                    foreign = self._engine.get_runtime_api(owner + "_foreign_probe")["runtime"]
                    try:
                        rejected = False
                        try:
                            foreign.attach_surface(leased_renderer, surface)
                        except ValueError:
                            rejected = True
                        if not rejected:
                            raise RuntimeError("foreign Consumer unexpectedly accepted another lease's renderer ID")
                        self.log("RUNTIME_LEASE_LIFECYCLE: cross-Consumer renderer access rejected.")
                    finally:
                        foreign.close()

                deleted = await_future(runtime.delete_texture(leased_renderer, texture_id),
                                        "cycle " + str(cycle) + " texture deletion")
                if not bool(deleted):
                    raise RuntimeError("cycle " + str(cycle) + ": texture deletion returned false")
                await_future(runtime.detach_surface(leased_renderer),
                             "cycle " + str(cycle) + " Surface detach")
                if not runtime.close():
                    raise RuntimeError("cycle " + str(cycle) + ": Consumer lease release returned false")
                runtime = None

                deadline = time.monotonic() + 10.0
                while time.monotonic() < deadline:
                    self._ensure_surface_test_active(generation, renderer_id)
                    active_sessions = int(self._call("nativeGraphicsActiveSessionCount"))
                    lease_stats = str(self._call("runtimeLeaseStats"))
                    if active_sessions == baseline_sessions and ("owner=" + owner) not in lease_stats:
                        break
                    time.sleep(0.02)
                else:
                    raise RuntimeError("cycle " + str(cycle) + ": EGL session or Consumer lease survived release; sessions="
                                       + str(self._call("nativeGraphicsActiveSessionCount"))
                                       + "; leases=" + str(self._call("runtimeLeaseStats")))
                self.log("RUNTIME_LEASE_LIFECYCLE: cycle " + str(cycle) + "/8 PASS; renderer resources and EGL session released.")
            finally:
                if runtime is not None:
                    try:
                        runtime.close()
                    except Exception as cleanup_error:
                        self.log("RUNTIME_LEASE_LIFECYCLE: lease cleanup warning: " + str(cleanup_error))

        self._status = "Успех: Runtime API Consumer lease lifecycle — 8/8 циклов; renderer, GPU resources и EGL sessions освобождены."
        self.log("RUNTIME_LEASE_LIFECYCLE PASS: cycles=8; foreign_renderer_rejected=True; baseline_sessions="
                 + str(baseline_sessions) + "; " + str(self._call("runtimeLeaseStats")))

    def _run_video_texture_bridge_test(self, renderer_id, generation):
        """Device diagnostic for MediaPlayer -> Engine SurfaceTexture -> OES -> RGBA."""
        uri = self._selected_video_uri
        if uri is None:
            raise RuntimeError("No MP4 selected for Video Texture Bridge diagnostic")

        context = ApplicationLoader.applicationContext
        cache_path = os.path.join(
            str(context.getCacheDir().getAbsolutePath()),
            "chatwall_engine_video_bridge_test.mp4",
        )
        input_stream = None
        input_channel = None
        output_stream = None
        output_channel = None
        source_id = 0
        output_texture = 0
        video_id = 0
        stop_frames = [False]
        frame_count = [0]
        frame_lock = threading.Lock()
        frame_event = threading.Event()
        prepared_event = threading.Event()
        error_event = threading.Event()
        callback_errors = []

        copy_succeeded = False
        try:
            self._ensure_surface_test_active(generation, renderer_id)
            self.log("Video bridge stage: copying selected content URI into Engine cache.")
            input_stream = context.getContentResolver().openInputStream(uri)
            if input_stream is None:
                raise RuntimeError("ContentResolver returned a null video stream")
            channels = _J("java.nio.channels.Channels")
            input_channel = channels.newChannel(input_stream)
            output_stream = _J("java.io.FileOutputStream")(String(cache_path))
            output_channel = output_stream.getChannel()
            copied_bytes = 0
            copy_limit = 128 * 1024 * 1024
            while copied_bytes < copy_limit:
                amount = int(output_channel.transferFrom(
                    input_channel, copied_bytes, min(1024 * 1024, copy_limit - copied_bytes)
                ))
                if amount <= 0:
                    break
                copied_bytes += amount
            if copied_bytes < 1024:
                raise RuntimeError("Selected MP4 is empty or too small: " + str(copied_bytes) + " bytes")
            if copied_bytes >= copy_limit:
                raise RuntimeError("Selected MP4 exceeds the 128 MiB diagnostic import limit")
            self.log("Video bridge source copied: " + str(copied_bytes) + " bytes.")
            copy_succeeded = True
        finally:
            for stream in (input_channel, input_stream, output_channel, output_stream):
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
            if not copy_succeeded:
                try:
                    if os.path.isfile(cache_path):
                        os.remove(cache_path)
                except Exception:
                    pass

        retriever = None
        try:
            try:
                retriever = _J("android.media.MediaMetadataRetriever")()
                retriever.setDataSource(String(cache_path))
                source_width = int(str(retriever.extractMetadata(18)))
                source_height = int(str(retriever.extractMetadata(19)))
                if source_width <= 0 or source_height <= 0:
                    raise RuntimeError("MediaMetadataRetriever returned invalid video dimensions")
            except Exception:
                try:
                    if os.path.isfile(cache_path):
                        os.remove(cache_path)
                except Exception:
                    pass
                raise
        finally:
            if retriever is not None:
                try:
                    retriever.release()
                except Exception:
                    pass
        scale = min(1.0, 1280.0 / float(max(source_width, source_height)))
        target_width = max(2, int(source_width * scale))
        target_height = max(2, int(source_height * scale))
        target_width -= target_width % 2
        target_height -= target_height % 2
        if target_width * target_height * 4 > 64 * 1024 * 1024:
            raise RuntimeError("Diagnostic RGBA target exceeds the 64 MiB source limit")
        self.log(
            "Video bridge metadata: source=" + str(source_width) + "x" + str(source_height)
            + "; Engine source=" + str(target_width) + "x" + str(target_height)
        )

        try:
            self._ensure_surface_test_active(generation, renderer_id)
            handles = self._surface_future(
                generation, renderer_id, "nativeVideoSourceCreate",
                (Integer(renderer_id), Integer(target_width), Integer(target_height)),
                (INT_CLASS, INT_CLASS, INT_CLASS),
            )
            if handles is None or len(handles) < 2:
                raise RuntimeError("Engine nativeVideoSourceCreate returned no source handles")
            source_id = int(handles[0])
            output_texture = int(handles[1])
            if source_id == 0 or output_texture == 0:
                raise RuntimeError("Engine returned an invalid video source/output texture handle")
            self.log(
                "Engine video source created: source=" + str(source_id)
                + " output_rgba_texture=" + str(output_texture)
            )

            if self._mediacodec_probe_diagnostics:
                self.log("MediaCodec visual soak: starting one H.264 decoder for 300 seconds with live Engine preview; no EOS or flush will be queued.")
                probe_stats = self._call(
                    "nativeMediaCodecLoopProbe",
                    (Integer(renderer_id), Long(source_id), String(cache_path), Integer(300)),
                    (INT_CLASS, LONG_CLASS, STRING_CLASS, INT_CLASS),
                )
                if probe_stats is None or len(probe_stats) < 19:
                    raise RuntimeError("MediaCodec loop probe returned an incomplete statistics snapshot")
                self._ensure_surface_test_active(generation, renderer_id)
                source_stats = self._surface_future(
                    generation, renderer_id, "nativeVideoSourceStats",
                    (Integer(renderer_id), Long(source_id)), (INT_CLASS, LONG_CLASS),
                )
                duration_us = int(probe_stats[0])
                loops = int(probe_stats[1])
                input_samples = int(probe_stats[2])
                output_frames = int(probe_stats[3])
                pts_regressions = int(probe_stats[4])
                max_output_release_gap_ms = round(float(probe_stats[5]) / 1000000.0, 3)
                max_loop_output_release_gap_ms = round(float(probe_stats[6]) / 1000000.0, 3)
                eos_queued = int(probe_stats[9])
                flush_calls = int(probe_stats[10])
                preview_frames = int(probe_stats[16])
                preview_failures = int(probe_stats[17])
                max_preview_gap_ms = round(float(probe_stats[18]) / 1000000.0, 3)
                surface_callbacks = int(probe_stats[11])
                max_surface_callback_gap_ms = round(float(probe_stats[12]) / 1000000.0, 3)
                max_loop_surface_callback_gap_ms = round(float(probe_stats[14]) / 1000000.0, 3)
                source_distinct_frames = int(source_stats[4]) if source_stats is not None and len(source_stats) >= 18 else -1
                source_conversions = int(source_stats[10]) if source_stats is not None and len(source_stats) >= 18 else -1
                source_last_frame_interval_ms = (
                    round(float(source_stats[11]) / 1000000.0, 3)
                    if source_stats is not None and len(source_stats) >= 18 else -1
                )
                source_timestamp_regressions = int(source_stats[6]) if source_stats is not None and len(source_stats) >= 18 else -1
                self.log(
                    "MediaCodec loop probe summary: duration_us=" + str(duration_us)
                    + "; loops=" + str(loops) + "; input_samples=" + str(input_samples)
                    + "; output_frames=" + str(output_frames)
                    + "; output_pts_regressions=" + str(pts_regressions)
                    + "; max_output_release_gap_ms=" + str(max_output_release_gap_ms)
                    + "; max_loop_output_release_gap_ms=" + str(max_loop_output_release_gap_ms)
                    + "; surface_callbacks=" + str(surface_callbacks)
                    + "; max_surface_callback_gap_ms=" + str(max_surface_callback_gap_ms)
                    + "; max_loop_surface_callback_gap_ms=" + str(max_loop_surface_callback_gap_ms)
                    + "; source_distinct_frames=" + str(source_distinct_frames)
                    + "; source_conversions=" + str(source_conversions)
                    + "; source_last_frame_interval_ms=" + str(source_last_frame_interval_ms)
                    + "; source_timestamp_regressions=" + str(source_timestamp_regressions)
                    + "; eos_queued=" + str(eos_queued) + "; flush_calls=" + str(flush_calls)
                    + "; preview_frames=" + str(preview_frames)
                    + "; preview_failures=" + str(preview_failures)
                    + "; max_preview_gap_ms=" + str(max_preview_gap_ms)
                )
                self.log("MediaCodec loop probe Engine SurfaceTexture/RGBA raw stats: " + repr(source_stats))
                if (loops < 2 or output_frames < 30 or surface_callbacks < 30
                        or source_conversions < 30 or preview_frames < 30 or preview_failures != 0):
                    raise RuntimeError("Probe did not complete at least two loops with sufficient decoded and presented output")
                if pts_regressions != 0 or eos_queued != 0 or flush_calls != 0:
                    raise RuntimeError("Probe violated monotonic output PTS or no-EOS/no-flush contract")
                if source_timestamp_regressions != 0:
                    raise RuntimeError("Engine SurfaceTexture timestamps regressed during the MediaCodec loop probe")
                if max_loop_surface_callback_gap_ms <= 0.0:
                    raise RuntimeError("Probe did not capture a SurfaceTexture callback after an extractor loop boundary")
                self._status = (
                    "Успех: 5-минутный MediaCodec visual soak; "
                    + str(loops) + " повторов без EOS/flush; "
                    + str(preview_frames) + " кадров выведено через Engine EGL Surface."
                )
                self.log(
                    "MEDIACODEC_LOOP_PROBE PASS: duration_seconds=300; loops=" + str(loops)
                    + "; output_frames=" + str(output_frames)
                    + "; preview_frames=" + str(preview_frames)
                    + "; preview_failures=0; max_preview_gap_ms=" + str(max_preview_gap_ms)
                    + "; output_pts_regressions=0; eos_queued=0; flush_calls=0."
                )
                self.log(self._status)
                return

            video_id = int(self._call(
                "createVideoEngineForRenderer",
                (Integer(renderer_id),),
                (INT_CLASS,),
            ))
            if video_id <= 0:
                raise RuntimeError("Engine could not create a renderer-bound VideoEngine")

            plugin = self
            prepared_type = _J("android.media.MediaPlayer$OnPreparedListener")
            error_type = _J("android.media.MediaPlayer$OnErrorListener")

            playback_info = {"count": 0, "last_what": 0, "last_extra": 0}
            playback_completion = {"count": 0}
            player_ref = [None]
            info_type = _J("android.media.MediaPlayer$OnInfoListener")
            completion_type = _J("android.media.MediaPlayer$OnCompletionListener")

            class PlaybackInfoListener(dynamic_proxy(info_type)):
                def onInfo(self, player, what, extra):
                    playback_info["count"] += 1
                    playback_info["last_what"] = int(what)
                    playback_info["last_extra"] = int(extra)
                    plugin.log("MediaPlayer info: what=" + str(what) + " extra=" + str(extra))
                    return False

            class PlaybackCompletionListener(dynamic_proxy(completion_type)):
                def onCompletion(self, player):
                    playback_completion["count"] += 1
                    plugin.log("MediaPlayer completion callback received.")

            class PreparedListener(dynamic_proxy(prepared_type)):
                def onPrepared(self, player):
                    try:
                        player_ref[0] = player
                        player.setOnInfoListener(PlaybackInfoListener())
                        player.setOnCompletionListener(PlaybackCompletionListener())
                        width = int(player.getVideoWidth())
                        height = int(player.getVideoHeight())
                        plugin.log("MediaPlayer prepared: decoded video=" + str(width) + "x" + str(height))
                        started = bool(plugin._call(
                            "videoOnPrepared",
                            (Integer(video_id), Integer(width), Integer(height)),
                            (INT_CLASS, INT_CLASS, INT_CLASS),
                        ))
                        if not started:
                            raise RuntimeError("VideoEngine rejected prepared callback or MediaPlayer start")
                    except Exception as exception:
                        callback_errors.append("onPrepared: " + str(exception))
                        error_event.set()
                        plugin.log_exception("Video bridge prepared callback failed", exception)
                    finally:
                        prepared_event.set()

            class ErrorListener(dynamic_proxy(error_type)):
                def onError(self, player, what, extra):
                    message = "MediaPlayer error what=" + str(what) + " extra=" + str(extra)
                    callback_errors.append(message)
                    error_event.set()
                    plugin.log("VIDEO_TEXTURE_BRIDGE: " + message)
                    try:
                        plugin._call("videoMarkError", (Integer(video_id),), (INT_CLASS,))
                    except Exception:
                        pass
                    return True

            draw_lock = threading.Lock()
            draw_pending = [False]

            def render_video_frame():
                try:
                    plugin._ensure_surface_test_active(generation, renderer_id)
                    presented = bool(plugin._surface_future(
                        generation, renderer_id, "nativeVideoSourcePresent",
                        (Integer(renderer_id), Long(source_id)),
                        (INT_CLASS, LONG_CLASS),
                    ))
                    if not presented:
                        raise RuntimeError("Atomic Engine video frame presentation failed")
                    with frame_lock:
                        frame_count[0] += 1
                        count = frame_count[0]
                    frame_event.set()
                    if count == 1 or count % 30 == 0:
                        plugin.log("Video bridge RGBA frame presented: count=" + str(count))
                except Exception as exception:
                    stop_frames[0] = True
                    callback_errors.append("frame callback: " + str(exception))
                    error_event.set()
                    plugin.log_exception("Video bridge frame callback failed", exception)
                finally:
                    with draw_lock:
                        draw_pending[0] = False

            class FrameListener(dynamic_proxy(Runnable)):
                def run(self):
                    if stop_frames[0]:
                        return
                    with draw_lock:
                        if draw_pending[0]:
                            return
                        draw_pending[0] = True
                    try:
                        threading.Thread(
                            target=render_video_frame,
                            name="chatwall-video-bridge-frame",
                            daemon=True,
                        ).start()
                    except Exception as exception:
                        with draw_lock:
                            draw_pending[0] = False
                        callback_errors.append("frame dispatch: " + str(exception))
                        error_event.set()
                        plugin.log_exception("Video bridge frame dispatch failed", exception)

            prepared_listener = PreparedListener()
            error_listener = ErrorListener()
            frame_listener = FrameListener()
            session_created = bool(self._call(
                "videoCreateSessionFromSource",
                (
                    Integer(video_id), String(cache_path), Long(source_id),
                    prepared_listener, None, error_listener, frame_listener, Double(0.0),
                ),
                (
                    INT_CLASS, STRING_CLASS, LONG_CLASS, OBJECT_CLASS, OBJECT_CLASS,
                    OBJECT_CLASS, RUNNABLE_CLASS, DOUBLE_CLASS,
                ),
            ))
            if not session_created:
                raise RuntimeError("VideoEngine could not create/prepare a source-backed MediaPlayer session")
            self.log("Video bridge stage: MediaPlayer prepareAsync submitted (audio muted).")
            if not prepared_event.wait(15.0):
                raise RuntimeError("MediaPlayer prepare timeout after 15 seconds")
            if error_event.is_set():
                raise RuntimeError("; ".join(callback_errors))
            if not frame_event.wait(10.0):
                raise RuntimeError("No decoded OES frame reached the Engine RGBA output within 10 seconds")

            player = player_ref[0]
            if player is None:
                raise RuntimeError("MediaPlayer reference disappeared after prepare")
            initial_duration_ms = int(player.getDuration())
            if initial_duration_ms <= 0:
                raise RuntimeError("MediaPlayer returned an invalid duration: " + str(initial_duration_ms))
            # Keep playback alive for at least one full clip when practical.
            # Very long user-selected files are bounded to 30 seconds per diagnostic run.
            playback_window_seconds = min(30.0, max(8.0, initial_duration_ms / 1000.0 + 1.0))
            playback_started = time.monotonic()
            playback_deadline = playback_started + playback_window_seconds
            playback_samples = []
            distinct_frame_samples = []
            next_playback_log = 0.0
            last_distinct_advance = playback_started
            last_distinct_count = -1
            last_position_advance = playback_started
            last_position_ms = None
            last_listener_stats = None
            last_player_metrics = "unavailable"

            def read_decoder_metrics_snapshot(player_obj):
                if player_obj is None:
                    return "unavailable:no_player"
                try:
                    return str(player_obj.getMetrics())
                except Exception as metrics_error:
                    return "unavailable:" + str(metrics_error)

            def run_dedicated_handler_experiment(reason):
                before_listener = self._call(
                    "videoFrameListenerStats", (Integer(video_id),), (INT_CLASS,)
                )
                before_source = self._surface_future(
                    generation, renderer_id, "nativeVideoSourceStats",
                    (Integer(renderer_id), Long(source_id)), (INT_CLASS, LONG_CLASS),
                )
                callback_thread_before = self._call(
                    "videoFrameCallbackThreadName", (Integer(video_id),), (INT_CLASS,)
                )
                with frame_lock:
                    before_presented = frame_count[0]
                reinstall_ok = bool(self._call(
                    "videoDiagnosticReinstallFrameListenerOnDedicatedThread",
                    (Integer(video_id),), (INT_CLASS,),
                ))
                installed_listener = self._call(
                    "videoFrameListenerStats", (Integer(video_id),), (INT_CLASS,)
                )
                self.log(
                    "Video bridge dedicated HandlerThread experiment: reason=" + reason
                    + "; attempted=True; reinstall_ok=" + str(reinstall_ok)
                    + "; handler_thread_identity=" + str(
                        int(installed_listener[21]) if installed_listener is not None and len(installed_listener) >= 26 else -1)
                    + "; consumer_dispatch_handler_identity=" + str(
                        int(installed_listener[25]) if installed_listener is not None and len(installed_listener) >= 26 else -1)
                    + "; callback_thread_before=" + str(callback_thread_before)
                )
                deadline = time.monotonic() + 3.0
                next_sample = 0.0
                samples = []
                while time.monotonic() < deadline:
                    now = time.monotonic()
                    if now >= next_sample:
                        sample_listener = self._call(
                            "videoFrameListenerStats", (Integer(video_id),), (INT_CLASS,)
                        )
                        sample_source = self._surface_future(
                            generation, renderer_id, "nativeVideoSourceStats",
                            (Integer(renderer_id), Long(source_id)), (INT_CLASS, LONG_CLASS),
                        )
                        sample_player = player_ref[0]
                        try:
                            sample_playing = str(bool(sample_player.isPlaying())) if sample_player is not None else "unavailable"
                            sample_position = str(int(sample_player.getCurrentPosition())) if sample_player is not None else "unavailable"
                        except Exception:
                            sample_playing = sample_position = "unavailable"
                        sample_decoder_metrics = read_decoder_metrics_snapshot(sample_player)
                        with frame_lock:
                            presented_now = frame_count[0]
                        callback_count = int(sample_listener[0]) if sample_listener is not None and len(sample_listener) >= 12 else -1
                        update_count = int(sample_source[1]) if sample_source is not None and len(sample_source) >= 10 else -1
                        callback_thread = self._call(
                            "videoFrameCallbackThreadName", (Integer(video_id),), (INT_CLASS,)
                        )
                        samples.append((round(now - (deadline - 3.0), 2), sample_playing,
                                        sample_position, callback_count, update_count,
                                        presented_now, callback_thread, sample_decoder_metrics))
                        self.log(
                            "Video bridge dedicated HandlerThread sample: reason=" + reason
                            + "; elapsed=" + str(samples[-1][0]) + "s; isPlaying=" + sample_playing
                            + "; position_ms=" + sample_position
                            + "; callbacks=" + str(callback_count)
                            + "; updates=" + str(update_count)
                            + "; presented=" + str(presented_now)
                            + "; callback_thread=" + str(callback_thread)
                            + "; decoder_metrics=" + sample_decoder_metrics
                            + "; listener_snapshot=" + repr(sample_listener)
                        )
                        next_sample = now + 1.0
                    frame_event.wait(0.25)
                    frame_event.clear()
                after_listener = self._call(
                    "videoFrameListenerStats", (Integer(video_id),), (INT_CLASS,)
                )
                after_source = self._surface_future(
                    generation, renderer_id, "nativeVideoSourceStats",
                    (Integer(renderer_id), Long(source_id)), (INT_CLASS, LONG_CLASS),
                )
                with frame_lock:
                    after_presented = frame_count[0]
                callback_delta = (
                    int(after_listener[0]) - int(before_listener[0])
                    if after_listener is not None and before_listener is not None else -1
                )
                update_delta = (
                    int(after_source[1]) - int(before_source[1])
                    if after_source is not None and before_source is not None else -1
                )
                result = (
                    "reinstall_ok=" + str(reinstall_ok)
                    + "; callback_delta=" + str(callback_delta)
                    + "; update_delta=" + str(update_delta)
                    + "; presented_delta=" + str(after_presented - before_presented)
                    + "; callback_thread_after=" + str(self._call(
                        "videoFrameCallbackThreadName", (Integer(video_id),), (INT_CLASS,)
                    ))
                    + "; samples=" + repr(samples)
                )
                self.log("Video bridge dedicated HandlerThread result: reason=" + reason + "; " + result)
                return result

            while time.monotonic() < playback_deadline:
                now = time.monotonic()
                player = player_ref[0]
                if player is not None and now >= next_playback_log:
                    try:
                        playing = bool(player.isPlaying())
                        position_ms = int(player.getCurrentPosition())
                        duration_ms = int(player.getDuration())
                        elapsed = round(now - playback_started, 1)
                        sample = (elapsed, playing, position_ms, duration_ms)
                        playback_samples.append(sample)
                        if last_position_ms is None or position_ms != last_position_ms:
                            last_position_ms = position_ms
                            last_position_advance = now
                        elif now - last_position_advance > 3.0:
                            raise RuntimeError(
                                "MediaPlayer position stalled for more than 3 seconds during playback; "
                                + "position=" + str(position_ms) + "ms"
                            )
                        source_stats = self._surface_future(
                            generation, renderer_id, "nativeVideoSourceStats",
                            (Integer(renderer_id), Long(source_id)),
                            (INT_CLASS, LONG_CLASS),
                        )
                        if source_stats is None or len(source_stats) < 10:
                            raise RuntimeError("Video source statistics unavailable during continuous playback")
                        listener_stats = self._call(
                            "videoFrameListenerStats", (Integer(video_id),), (INT_CLASS,)
                        )
                        if listener_stats is not None and len(listener_stats) >= 12:
                            last_listener_stats = listener_stats
                            self.log(
                                "Video bridge SurfaceTexture callback telemetry: callbacks="
                                + str(listener_stats[0]) + "; accepted=" + str(listener_stats[1])
                                + "; dropped_no_player=" + str(listener_stats[2])
                                + "; dropped_inactive=" + str(listener_stats[3])
                                + "; dropped_stale_generation=" + str(listener_stats[4])
                                + "; dropped_stale_source=" + str(listener_stats[5])
                                + "; missing_handler=" + str(listener_stats[6])
                                + "; dispatch_attempts=" + str(listener_stats[7])
                                + "; dispatch_failures=" + str(listener_stats[8])
                                + "; listener_generation=" + str(listener_stats[9])
                                + "; state=" + str(listener_stats[10])
                                + "; active=" + str(listener_stats[11])
                            )
                        try:
                            metrics_snapshot = player.getMetrics()
                            last_player_metrics = str(metrics_snapshot)
                        except Exception as metrics_error:
                            last_player_metrics = "unavailable:" + str(metrics_error)
                        self.log(
                            "Video bridge MediaPlayer decoder metrics: elapsed=" + str(elapsed)
                            + "s; metrics=" + last_player_metrics
                        )
                        distinct_count = int(source_stats[4])
                        distinct_frame_samples.append((elapsed, distinct_count))
                        if distinct_count > last_distinct_count:
                            last_distinct_count = distinct_count
                            last_distinct_advance = now
                        elif now - last_distinct_advance > 3.0:
                            dedicated_result = run_dedicated_handler_experiment("continuous-playback-stall")
                            raise RuntimeError(
                                "Decoded source frames stalled for more than 3 seconds during playback; "
                                + "MediaPlayer position=" + str(position_ms)
                                + "ms; distinct_frames=" + str(distinct_count)
                                + "; SurfaceTexture_callback_stats=" + repr(last_listener_stats)
                                + "; MediaPlayer_decoder_metrics=" + last_player_metrics
                                + "; dedicated_handler_experiment=" + dedicated_result
                            )
                        self.log("MediaPlayer playback telemetry: elapsed=" + str(elapsed)
                                 + "s isPlaying=" + str(playing) + " position=" + str(position_ms)
                                 + "ms duration=" + str(duration_ms) + "ms distinct_source_frames="
                                 + str(distinct_count) + " info_events=" + str(playback_info["count"])
                                 + " completion_events=" + str(playback_completion["count"]))
                        if not playing:
                            raise RuntimeError(
                                "MediaPlayer stopped before the continuous playback window ended at "
                                + str(elapsed) + "s; position=" + str(position_ms) + "ms"
                            )
                    except Exception as telemetry_error:
                        if isinstance(telemetry_error, RuntimeError):
                            raise
                        self.log("MediaPlayer playback telemetry unavailable: " + str(telemetry_error))
                    next_playback_log = now + 1.0
                if error_event.is_set():
                    raise RuntimeError("; ".join(callback_errors))
                frame_event.wait(0.25)
                frame_event.clear()
            with frame_lock:
                first_pass_frames = frame_count[0]
            if playback_samples:
                positions = [sample[2] for sample in playback_samples]
                position_advanced = any(
                    positions[index] != positions[index - 1]
                    for index in range(1, len(positions))
                )
                self.log("MediaPlayer playback summary: samples=" + str(len(playback_samples))
                         + "; continuous_window_seconds=" + ("%.1f" % playback_window_seconds)
                         + "; full_clip_window=" + str(initial_duration_ms / 1000.0 + 1.0 <= 30.0)
                         + "; position_advanced=" + str(position_advanced)
                         + "; first_position_ms=" + str(positions[0]) + "; last_position_ms=" + str(positions[-1])
                         + "; final_isPlaying=" + str(playback_samples[-1][1])
                         + "; distinct_frame_samples=" + repr(distinct_frame_samples)
                         + "; info_events=" + str(playback_info["count"])
                         + "; last_info=" + str(playback_info["last_what"]) + "/" + str(playback_info["last_extra"])
                         + "; completion_events=" + str(playback_completion["count"]))
                if len(playback_samples) < 3 or not position_advanced:
                    raise RuntimeError(
                        "MediaPlayer position did not advance across the continuous playback window: "
                        + repr(playback_samples)
                    )
                if not playback_samples[-1][1]:
                    raise RuntimeError("MediaPlayer was not playing at the end of the continuous playback window")
            else:
                raise RuntimeError("No MediaPlayer playback telemetry samples were collected")

            stats = self._surface_future(
                generation, renderer_id, "nativeVideoSourceStats",
                (Integer(renderer_id), Long(source_id)),
                (INT_CLASS, LONG_CLASS),
            )
            if stats is None or len(stats) < 10:
                raise RuntimeError("Video bridge timestamp statistics are unavailable")
            stats_text = (
                "notifications=" + str(stats[0]) + ", updates=" + str(stats[1])
                + ", update_failures=" + str(stats[2]) + ", coalesced=" + str(stats[3])
                + ", distinct_timestamps=" + str(stats[4])
                + ", duplicate_timestamps=" + str(stats[5])
                + ", non_monotonic_timestamps=" + str(stats[6])
                + ", conversions=" + str(stats[10] if len(stats) > 10 else -1)
                + ", timestamp_api=" + ("available" if stats[9] else "unavailable")
            )
            self.log("Video bridge frame pipeline stats: " + stats_text)
            if first_pass_frames < 12:
                raise RuntimeError(
                    "Insufficient presented frames: " + str(first_pass_frames) + "; playback_samples="
                    + repr(playback_samples) + "; info_events=" + str(playback_info["count"])
                    + "; completion_events=" + str(playback_completion["count"]) + "; " + stats_text
                )
            if not stats[9] or stats[4] < 12:
                raise RuntimeError(
                    "Insufficient distinct decoded frame timestamps: " + str(stats[4])
                    + " (minimum 12); " + stats_text
                )
            first_timestamp = int(stats[7])
            last_timestamp = int(stats[8])
            timestamp_span = max(0, last_timestamp - first_timestamp)
            measured_fps = (
                float(max(0, int(stats[4]) - 1)) * 1000000000.0 / float(timestamp_span)
                if timestamp_span > 0 else 0.0
            )
            self.log(
                "Video bridge visual motion metrics: presented=" + str(first_pass_frames)
                + "; distinct_source_frames=" + str(stats[4])
                + "; measured_source_fps=" + ("%.2f" % measured_fps)
                + "; conversions=" + str(stats[10] if len(stats) > 10 else -1)
                + "; duplicate_timestamps=" + str(stats[5])
            )

            final_frames = 0
            resumed_distinct_frames = 0
            for pause_cycle in range(1, 4):
                self._ensure_surface_test_active(generation, renderer_id)
                self._call("videoPause", (Integer(video_id),), (INT_CLASS,))
                time.sleep(0.35)
                with frame_lock:
                    paused_count = frame_count[0]
                paused_stats = self._surface_future(
                    generation, renderer_id, "nativeVideoSourceStats",
                    (Integer(renderer_id), Long(source_id)),
                    (INT_CLASS, LONG_CLASS),
                )
                paused_distinct_frames = (
                    int(paused_stats[4]) if paused_stats is not None and len(paused_stats) >= 10 else 0
                )
                paused_listener_stats = self._call(
                    "videoFrameListenerStats", (Integer(video_id),), (INT_CLASS,)
                )
                resumed = bool(self._call("videoResume", (Integer(video_id),), (INT_CLASS,)))
                if not resumed:
                    raise RuntimeError("VideoEngine resume failed on cycle " + str(pause_cycle))
                resume_deadline = time.monotonic() + 5.0
                resume_samples = []
                resume_decoder_metrics_samples = []
                next_resume_sample = 0.0
                while time.monotonic() < resume_deadline:
                    now = time.monotonic()
                    with frame_lock:
                        current_presented = frame_count[0]
                    if current_presented >= paused_count + 5:
                        break
                    if now >= next_resume_sample:
                        sample_player = player_ref[0]
                        sample_playing = "unavailable"
                        sample_position = "unavailable"
                        sample_duration = "unavailable"
                        try:
                            if sample_player is not None:
                                sample_playing = str(bool(sample_player.isPlaying()))
                                sample_position = str(int(sample_player.getCurrentPosition()))
                                sample_duration = str(int(sample_player.getDuration()))
                        except Exception as telemetry_error:
                            self.log("Video bridge resume sample MediaPlayer telemetry unavailable: " + str(telemetry_error))
                        sample_decoder_metrics = read_decoder_metrics_snapshot(sample_player)
                        resume_decoder_metrics_samples.append((round(now - (resume_deadline - 5.0), 2),
                                                               sample_decoder_metrics))
                        sample_listener = self._call(
                            "videoFrameListenerStats", (Integer(video_id),), (INT_CLASS,)
                        )
                        sample_source = self._surface_future(
                            generation, renderer_id, "nativeVideoSourceStats",
                            (Integer(renderer_id), Long(source_id)), (INT_CLASS, LONG_CLASS),
                        )
                        sample_callbacks = int(sample_listener[0]) if sample_listener is not None and len(sample_listener) >= 12 else -1
                        sample_accepted = int(sample_listener[1]) if sample_listener is not None and len(sample_listener) >= 12 else -1
                        sample_notifications = int(sample_source[0]) if sample_source is not None and len(sample_source) >= 10 else -1
                        sample_updates = int(sample_source[1]) if sample_source is not None and len(sample_source) >= 10 else -1
                        sample_distinct = int(sample_source[4]) if sample_source is not None and len(sample_source) >= 10 else -1
                        sample = (round(now - (resume_deadline - 5.0), 2), sample_playing,
                                  sample_position, sample_duration, sample_callbacks,
                                  sample_accepted, sample_notifications, sample_updates,
                                  sample_distinct, current_presented, sample_decoder_metrics)
                        resume_samples.append(sample)
                        self.log(
                            "Video bridge resume sample: cycle=" + str(pause_cycle)
                            + "; elapsed=" + str(sample[0]) + "s; isPlaying=" + sample_playing
                            + "; position_ms=" + sample_position + "; duration_ms=" + sample_duration
                            + "; listener_callbacks=" + str(sample_callbacks)
                            + "; listener_accepted=" + str(sample_accepted)
                            + "; notifications=" + str(sample_notifications)
                            + "; updates=" + str(sample_updates)
                            + "; distinct_timestamps=" + str(sample_distinct)
                            + "; presented=" + str(current_presented)
                            + "; decoder_metrics=" + sample_decoder_metrics
                            + "; listener_snapshot=" + repr(sample_listener)
                        )
                        next_resume_sample = now + 1.0
                    if error_event.is_set():
                        raise RuntimeError("; ".join(callback_errors))
                    frame_event.wait(0.25)
                    frame_event.clear()
                with frame_lock:
                    final_frames = frame_count[0]
                resumed_stats = self._surface_future(
                    generation, renderer_id, "nativeVideoSourceStats",
                    (Integer(renderer_id), Long(source_id)),
                    (INT_CLASS, LONG_CLASS),
                )
                resumed_distinct_frames = (
                    int(resumed_stats[4]) if resumed_stats is not None and len(resumed_stats) >= 10 else 0
                )
                resumed_listener_stats = self._call(
                    "videoFrameListenerStats", (Integer(video_id),), (INT_CLASS,)
                )
                resume_listener_callbacks_delta = (
                    int(resumed_listener_stats[0]) - int(paused_listener_stats[0])
                    if resumed_listener_stats is not None and paused_listener_stats is not None else -1
                )
                resume_listener_accepted_delta = (
                    int(resumed_listener_stats[1]) - int(paused_listener_stats[1])
                    if resumed_listener_stats is not None and paused_listener_stats is not None else -1
                )
                resume_listener_inactive_delta = (
                    int(resumed_listener_stats[3]) - int(paused_listener_stats[3])
                    if resumed_listener_stats is not None and paused_listener_stats is not None else -1
                )
                resume_listener_dispatch_failures_delta = (
                    int(resumed_listener_stats[8]) - int(paused_listener_stats[8])
                    if resumed_listener_stats is not None and paused_listener_stats is not None else -1
                )
                resume_player_is_playing = "unavailable"
                resume_position_ms = "unavailable"
                resume_duration_ms = "unavailable"
                try:
                    resumed_player = player_ref[0]
                    if resumed_player is not None:
                        resume_player_is_playing = str(bool(resumed_player.isPlaying()))
                        resume_position_ms = str(int(resumed_player.getCurrentPosition()))
                        resume_duration_ms = str(int(resumed_player.getDuration()))
                except Exception as telemetry_error:
                    self.log("Video bridge resume MediaPlayer telemetry unavailable: " + str(telemetry_error))
                stats_available = resumed_stats is not None and len(resumed_stats) >= 10
                paused_stats_available = paused_stats is not None and len(paused_stats) >= 10
                if stats_available and paused_stats_available:
                    resume_notifications_delta = int(resumed_stats[0]) - int(paused_stats[0])
                    resume_updates_delta = int(resumed_stats[1]) - int(paused_stats[1])
                    resume_update_failures_delta = int(resumed_stats[2]) - int(paused_stats[2])
                    resume_coalesced_delta = int(resumed_stats[3]) - int(paused_stats[3])
                    resume_distinct_timestamps_delta = int(resumed_stats[4]) - int(paused_stats[4])
                else:
                    resume_notifications_delta = resume_updates_delta = -1
                    resume_update_failures_delta = resume_coalesced_delta = -1
                    resume_distinct_timestamps_delta = -1
                self.log(
                    "Video bridge pause/resume telemetry: cycle=" + str(pause_cycle)
                    + "; frames=" + str(paused_count) + "->" + str(final_frames)
                    + "; resume_player_is_playing=" + resume_player_is_playing
                    + "; resume_position_ms=" + resume_position_ms
                    + "; resume_duration_ms=" + resume_duration_ms
                    + "; resume_notifications_delta=" + str(resume_notifications_delta)
                    + "; resume_updates_delta=" + str(resume_updates_delta)
                    + "; resume_update_failures_delta=" + str(resume_update_failures_delta)
                    + "; resume_coalesced_delta=" + str(resume_coalesced_delta)
                    + "; resume_distinct_timestamps_delta=" + str(resume_distinct_timestamps_delta)
                    + "; listener_callbacks_delta=" + str(resume_listener_callbacks_delta)
                    + "; listener_accepted_delta=" + str(resume_listener_accepted_delta)
                    + "; listener_dropped_inactive_delta=" + str(resume_listener_inactive_delta)
                    + "; listener_dispatch_failures_delta=" + str(resume_listener_dispatch_failures_delta)
                    + "; listener_snapshot=" + repr(resumed_listener_stats)
                    + "; resume_decoder_metrics_samples=" + repr(resume_decoder_metrics_samples)
                    + "; listener_identities_before_resume=" + repr(
                        tuple(int(paused_listener_stats[i]) for i in range(12, 17))
                        if paused_listener_stats is not None and len(paused_listener_stats) >= 17 else None)
                    + "; listener_identities_after_resume=" + repr(
                        tuple(int(resumed_listener_stats[i]) for i in range(12, 17))
                        if resumed_listener_stats is not None and len(resumed_listener_stats) >= 17 else None)
                )
                if final_frames < paused_count + 5:
                    rebind_before_listener = resumed_listener_stats
                    rebind_before_frames = final_frames
                    rebind_ok = bool(self._call(
                        "videoDiagnosticReinstallFrameListener",
                        (Integer(video_id),), (INT_CLASS,),
                    ))
                    self.log(
                        "Video bridge listener rebind experiment: cycle=" + str(pause_cycle)
                        + "; attempted=True; same_listener_and_handler=True; reinstall_ok=" + str(rebind_ok)
                        + "; identities_before=" + repr(
                            tuple(int(rebind_before_listener[i]) for i in range(12, 17))
                            if rebind_before_listener is not None and len(rebind_before_listener) >= 17 else None)
                    )
                    rebind_deadline = time.monotonic() + 3.0
                    rebind_samples = []
                    next_rebind_sample = 0.0
                    while time.monotonic() < rebind_deadline:
                        now = time.monotonic()
                        with frame_lock:
                            current_presented = frame_count[0]
                        if now >= next_rebind_sample:
                            sample_player = player_ref[0]
                            sample_playing = "unavailable"
                            sample_position = "unavailable"
                            try:
                                if sample_player is not None:
                                    sample_playing = str(bool(sample_player.isPlaying()))
                                    sample_position = str(int(sample_player.getCurrentPosition()))
                            except Exception as telemetry_error:
                                self.log("Video bridge rebind sample MediaPlayer telemetry unavailable: " + str(telemetry_error))
                            sample_decoder_metrics = read_decoder_metrics_snapshot(sample_player)
                            sample_listener = self._call(
                                "videoFrameListenerStats", (Integer(video_id),), (INT_CLASS,)
                            )
                            sample_source = self._surface_future(
                                generation, renderer_id, "nativeVideoSourceStats",
                                (Integer(renderer_id), Long(source_id)), (INT_CLASS, LONG_CLASS),
                            )
                            sample = (round(now - (rebind_deadline - 3.0), 2), sample_playing,
                                      sample_position, sample_decoder_metrics,
                                      int(sample_listener[0]) if sample_listener is not None and len(sample_listener) >= 12 else -1,
                                      int(sample_source[1]) if sample_source is not None and len(sample_source) >= 10 else -1,
                                      int(sample_source[4]) if sample_source is not None and len(sample_source) >= 10 else -1,
                                      current_presented)
                            rebind_samples.append(sample)
                            self.log(
                                "Video bridge rebind sample: cycle=" + str(pause_cycle)
                                + "; elapsed=" + str(sample[0]) + "s; isPlaying=" + sample_playing
                                + "; position_ms=" + sample_position
                                + "; decoder_metrics=" + sample_decoder_metrics
                                + "; listener_callbacks=" + str(sample[4])
                                + "; updates=" + str(sample[5])
                                + "; distinct_timestamps=" + str(sample[6])
                                + "; presented=" + str(current_presented)
                                + "; listener_snapshot=" + repr(sample_listener)
                            )
                            next_rebind_sample = now + 1.0
                        frame_event.wait(0.25)
                        frame_event.clear()
                    with frame_lock:
                        rebind_after_frames = frame_count[0]
                    rebind_after_listener = self._call(
                        "videoFrameListenerStats", (Integer(video_id),), (INT_CLASS,)
                    )
                    rebind_after_source = self._surface_future(
                        generation, renderer_id, "nativeVideoSourceStats",
                        (Integer(renderer_id), Long(source_id)), (INT_CLASS, LONG_CLASS),
                    )
                    dedicated_result = run_dedicated_handler_experiment("pause-resume-stall-cycle-" + str(pause_cycle))

                    # One-shot wake-up probe: perform exactly one manual update, then
                    # observe callback-driven delivery without any further manual updates.
                    single_poll_before_source = self._surface_future(generation, renderer_id, "nativeVideoSourceStats", (Integer(renderer_id), Long(source_id)), (INT_CLASS, LONG_CLASS))
                    single_poll_before_listener = self._call("videoFrameListenerStats", (Integer(video_id),), (INT_CLASS,))
                    single_poll_before_distinct = int(single_poll_before_source[4]) if single_poll_before_source is not None and len(single_poll_before_source) >= 10 else -1
                    single_poll_before_timestamp = int(single_poll_before_source[8]) if single_poll_before_source is not None and len(single_poll_before_source) >= 10 else -1
                    with frame_lock:
                        single_poll_before_presented = frame_count[0]
                    single_poll_started = time.monotonic()
                    single_poll_update_ok = bool(self._surface_future(
                        generation, renderer_id, "nativeVideoSourceUpdate",
                        (Integer(renderer_id), Long(source_id)), (INT_CLASS, LONG_CLASS),
                    ))
                    single_poll_after_update_source = self._surface_future(generation, renderer_id, "nativeVideoSourceStats", (Integer(renderer_id), Long(source_id)), (INT_CLASS, LONG_CLASS))
                    single_poll_after_update_listener = self._call("videoFrameListenerStats", (Integer(video_id),), (INT_CLASS,))
                    single_poll_after_update_distinct = int(single_poll_after_update_source[4]) if single_poll_after_update_source is not None and len(single_poll_after_update_source) >= 10 else -1
                    single_poll_after_update_timestamp = int(single_poll_after_update_source[8]) if single_poll_after_update_source is not None and len(single_poll_after_update_source) >= 10 else -1
                    single_poll_after_update_callbacks = int(single_poll_after_update_listener[0]) if single_poll_after_update_listener is not None and len(single_poll_after_update_listener) >= 12 else -1
                    with frame_lock:
                        single_poll_after_update_presented = frame_count[0]
                    self.log(
                        "Video bridge SurfaceTexture single-poll trigger: cycle=" + str(pause_cycle)
                        + "; manual_update_ok=" + str(single_poll_update_ok)
                        + "; distinct_timestamps_before=" + str(single_poll_before_distinct)
                        + "; distinct_timestamps_after=" + str(single_poll_after_update_distinct)
                        + "; last_timestamp_before_ns=" + str(single_poll_before_timestamp)
                        + "; last_timestamp_after_ns=" + str(single_poll_after_update_timestamp)
                        + "; listener_callbacks_before=" + str(int(single_poll_before_listener[0]) if single_poll_before_listener is not None and len(single_poll_before_listener) >= 12 else -1)
                        + "; listener_callbacks_after=" + str(single_poll_after_update_callbacks)
                        + "; presented_before=" + str(single_poll_before_presented)
                        + "; presented_after=" + str(single_poll_after_update_presented)
                    )

                    # Passive observation window: do not call nativeVideoSourceUpdate here.
                    single_poll_samples = []
                    for sample_index in range(1, 11):
                        time.sleep(0.5)
                        sample_source = self._surface_future(generation, renderer_id, "nativeVideoSourceStats", (Integer(renderer_id), Long(source_id)), (INT_CLASS, LONG_CLASS))
                        sample_listener = self._call("videoFrameListenerStats", (Integer(video_id),), (INT_CLASS,))
                        sample_decoder_metrics = read_decoder_metrics_snapshot(player_ref[0])
                        sample_distinct = int(sample_source[4]) if sample_source is not None and len(sample_source) >= 10 else -1
                        sample_timestamp = int(sample_source[8]) if sample_source is not None and len(sample_source) >= 10 else -1
                        sample_updates = int(sample_source[1]) if sample_source is not None and len(sample_source) >= 2 else -1
                        sample_callbacks = int(sample_listener[0]) if sample_listener is not None and len(sample_listener) >= 12 else -1
                        with frame_lock:
                            sample_presented = frame_count[0]
                        sample_elapsed = round(time.monotonic() - single_poll_started, 2)
                        single_poll_samples.append((sample_elapsed, sample_callbacks, sample_updates, sample_distinct, sample_timestamp, sample_presented))
                        self.log(
                            "Video bridge SurfaceTexture passive sample: cycle=" + str(pause_cycle)
                            + "; sample=" + str(sample_index) + "; elapsed=" + str(sample_elapsed) + "s"
                            + "; listener_callbacks=" + str(sample_callbacks)
                            + "; native_updates=" + str(sample_updates)
                            + "; distinct_timestamps=" + str(sample_distinct)
                            + "; last_timestamp_ns=" + str(sample_timestamp)
                            + "; presented=" + str(sample_presented)
                            + "; decoder_metrics=" + sample_decoder_metrics
                        )

                    single_poll_after_source = self._surface_future(generation, renderer_id, "nativeVideoSourceStats", (Integer(renderer_id), Long(source_id)), (INT_CLASS, LONG_CLASS))
                    single_poll_after_listener = self._call("videoFrameListenerStats", (Integer(video_id),), (INT_CLASS,))
                    single_poll_after_distinct = int(single_poll_after_source[4]) if single_poll_after_source is not None and len(single_poll_after_source) >= 10 else -1
                    single_poll_after_timestamp = int(single_poll_after_source[8]) if single_poll_after_source is not None and len(single_poll_after_source) >= 10 else -1
                    single_poll_after_updates = int(single_poll_after_source[1]) if single_poll_after_source is not None and len(single_poll_after_source) >= 2 else -1
                    single_poll_after_callbacks = int(single_poll_after_listener[0]) if single_poll_after_listener is not None and len(single_poll_after_listener) >= 12 else -1
                    with frame_lock:
                        single_poll_after_presented = frame_count[0]
                    single_poll_callbacks_delta = single_poll_after_callbacks - single_poll_after_update_callbacks if single_poll_after_callbacks >= 0 and single_poll_after_update_callbacks >= 0 else -1
                    single_poll_updates_delta = single_poll_after_updates - int(single_poll_after_update_source[1]) if single_poll_after_updates >= 0 and single_poll_after_update_source is not None and len(single_poll_after_update_source) >= 2 else -1
                    single_poll_distinct_delta = single_poll_after_distinct - single_poll_after_update_distinct if single_poll_after_distinct >= 0 and single_poll_after_update_distinct >= 0 else -1
                    single_poll_timestamp_delta = single_poll_after_timestamp - single_poll_after_update_timestamp if single_poll_after_timestamp > 0 and single_poll_after_update_timestamp > 0 else -1
                    single_poll_presented_delta = single_poll_after_presented - single_poll_after_update_presented
                    if single_poll_callbacks_delta > 0 and single_poll_presented_delta > 0:
                        single_poll_result = "callback_and_presentation_recovered_after_single_poll"
                    elif single_poll_callbacks_delta > 0:
                        single_poll_result = "callbacks_recovered_without_presentation"
                    elif single_poll_updates_delta > 0 or single_poll_distinct_delta > 0:
                        single_poll_result = "native_updates_progressed_without_callback_recovery"
                    elif single_poll_update_ok:
                        single_poll_result = "single_update_succeeded_but_passive_path_remained_stalled"
                    else:
                        single_poll_result = "single_manual_update_failed_and_passive_path_stalled"
                    self.log(
                        "Video bridge SurfaceTexture single-poll result: cycle=" + str(pause_cycle)
                        + "; result=" + single_poll_result
                        + "; single_manual_update_ok=" + str(single_poll_update_ok)
                        + "; passive_window_seconds=" + str(round(time.monotonic() - single_poll_started, 2))
                        + "; passive_listener_callbacks_delta=" + str(single_poll_callbacks_delta)
                        + "; passive_native_updates_delta=" + str(single_poll_updates_delta)
                        + "; passive_distinct_timestamps_delta=" + str(single_poll_distinct_delta)
                        + "; passive_last_timestamp_delta_ns=" + str(single_poll_timestamp_delta)
                        + "; passive_presented_delta=" + str(single_poll_presented_delta)
                        + "; samples=" + repr(single_poll_samples)
                    )

                    rebind_callbacks_delta = (
                        int(rebind_after_listener[0]) - int(rebind_before_listener[0])
                        if rebind_after_listener is not None and rebind_before_listener is not None else -1
                    )
                    rebind_updates_delta = (
                        int(rebind_after_source[1]) - int(resumed_stats[1])
                        if rebind_after_source is not None and resumed_stats is not None else -1
                    )
                    self.log(
                        "Video bridge listener rebind result: cycle=" + str(pause_cycle)
                        + "; reinstall_ok=" + str(rebind_ok)
                        + "; callback_delta=" + str(rebind_callbacks_delta)
                        + "; update_delta=" + str(rebind_updates_delta)
                        + "; presented_delta=" + str(rebind_after_frames - rebind_before_frames)
                        + "; identities_after=" + repr(
                            tuple(int(rebind_after_listener[i]) for i in range(12, 17))
                            if rebind_after_listener is not None and len(rebind_after_listener) >= 17 else None)
                        + "; reinstall_attempts=" + str(rebind_after_listener[19]
                            if rebind_after_listener is not None and len(rebind_after_listener) >= 21 else "unavailable")
                        + "; reinstall_failures=" + str(rebind_after_listener[20]
                            if rebind_after_listener is not None and len(rebind_after_listener) >= 21 else "unavailable")
                        + "; resume_samples=" + repr(resume_samples)
                        + "; rebind_samples=" + repr(rebind_samples)
                    )
                    raise RuntimeError(
                        "VideoEngine resumed but no further RGBA frames were presented on cycle "
                        + str(pause_cycle)
                        + "; isPlaying=" + resume_player_is_playing
                        + "; position_ms=" + resume_position_ms
                        + "; notifications_delta=" + str(resume_notifications_delta)
                        + "; updates_delta=" + str(resume_updates_delta)
                        + "; update_failures_delta=" + str(resume_update_failures_delta)
                        + "; distinct_timestamps_delta=" + str(resume_distinct_timestamps_delta)
                        + "; listener_callbacks_delta=" + str(resume_listener_callbacks_delta)
                        + "; listener_accepted_delta=" + str(resume_listener_accepted_delta)
                        + "; listener_snapshot=" + repr(resumed_listener_stats)
                        + "; resume_decoder_metrics_samples=" + repr(resume_decoder_metrics_samples)
                        + "; rebind_ok=" + str(rebind_ok)
                        + "; rebind_callbacks_delta=" + str(rebind_callbacks_delta)
                        + "; rebind_updates_delta=" + str(rebind_updates_delta)
                        + "; rebind_presented_delta=" + str(rebind_after_frames - rebind_before_frames)
                        + "; dedicated_handler_experiment=" + dedicated_result
                        + "; surface_texture_single_poll_experiment=" + single_poll_result
                        + "; surface_texture_single_poll_update_ok=" + str(single_poll_update_ok)
                        + "; surface_texture_single_poll_passive_timestamp_delta=" + str(single_poll_timestamp_delta)
                        + "; surface_texture_single_poll_passive_distinct_delta=" + str(single_poll_distinct_delta)
                        + "; surface_texture_single_poll_passive_callbacks_delta=" + str(single_poll_callbacks_delta)
                        + "; surface_texture_single_poll_passive_updates_delta=" + str(single_poll_updates_delta)
                        + "; surface_texture_single_poll_passive_presented_delta=" + str(single_poll_presented_delta)
                    )
                if resumed_distinct_frames < paused_distinct_frames + 5:
                    raise RuntimeError(
                        "VideoEngine resumed presentations but distinct decoded timestamps did not advance: "
                        + str(paused_distinct_frames) + "->" + str(resumed_distinct_frames)
                        + "; cycle=" + str(pause_cycle)
                    )
                self.log(
                    "Video bridge pause/resume cycle " + str(pause_cycle) + "/3: PASS; frames before pause="
                    + str(paused_count) + "; frames after resume=" + str(final_frames)
                    + "; distinct_source_frames=" + str(paused_distinct_frames)
                    + "->" + str(resumed_distinct_frames)
                )

            stop_frames[0] = True
            self._call("videoRelease", (Integer(video_id),), (INT_CLASS,))
            self._call("videoDestroy", (Integer(video_id),), (INT_CLASS,))
            video_id = 0
            deleted = bool(self._surface_future(
                generation, renderer_id, "nativeVideoSourceDelete",
                (Integer(renderer_id), Long(source_id)),
                (INT_CLASS, LONG_CLASS),
            ))
            still_alive = bool(self._surface_future(
                generation, renderer_id, "nativeVideoSourceUpdate",
                (Integer(renderer_id), Long(source_id)),
                (INT_CLASS, LONG_CLASS),
            ))
            if still_alive:
                raise RuntimeError(
                    "Video source remained updateable after release; delete_now=" + str(deleted)
                )
            self.log(
                "Video bridge cleanup: source absent after VideoEngine release; "
                + "explicit_delete=" + str(deleted) + "."
            )
            source_id = 0
            self._status = (
                "Успех: Engine Video Texture Bridge — MediaPlayer, OES→RGBA, "
                "scene draw, pause/resume and source cleanup."
            )
            self.log("VIDEO_TEXTURE_BRIDGE PASS: presented_frames=" + str(final_frames)
                     + "; distinct_source_frames=" + str(resumed_distinct_frames)
                     + "; pause_resume=PASS; source_cleanup=PASS.")
            self.log(self._status)
        finally:
            stop_frames[0] = True
            if video_id > 0:
                try:
                    self._call("videoRelease", (Integer(video_id),), (INT_CLASS,))
                    self._call("videoDestroy", (Integer(video_id),), (INT_CLASS,))
                except Exception as cleanup_error:
                    self.log("Video bridge VideoEngine cleanup warning: " + str(cleanup_error))
            if source_id > 0:
                try:
                    deleted = bool(self._surface_future(
                        generation, renderer_id, "nativeVideoSourceDelete",
                        (Integer(renderer_id), Long(source_id)),
                        (INT_CLASS, LONG_CLASS),
                    ))
                    still_alive = bool(self._surface_future(
                        generation, renderer_id, "nativeVideoSourceUpdate",
                        (Integer(renderer_id), Long(source_id)),
                        (INT_CLASS, LONG_CLASS),
                    ))
                    if still_alive:
                        self.log(
                            "VIDEO_TEXTURE_BRIDGE CLEANUP FAIL: source still updateable; "
                            + "delete_now=" + str(deleted)
                        )
                    else:
                        self.log("Video bridge cleanup verified: source no longer updateable.")
                except Exception as cleanup_error:
                    self.log("Video bridge source cleanup deferred to renderer teardown: " + str(cleanup_error))
            try:
                if os.path.isfile(cache_path):
                    os.remove(cache_path)
            except Exception as cleanup_error:
                self.log("Video bridge temp-file cleanup warning: " + str(cleanup_error))

    def _surface_created(self, surface):
        self.log("Surface: surfaceCreated")
        with self._lock:
            if self._unloading:
                self.log("Surface: создание пропущено — плагин выгружается.")
                return
            if self._dialog is None:
                self.log("Surface: callback проигнорирован — диагностическое окно уже закрыто.")
                return
            if self._diagnostic_running:
                self.log("Surface: повторный запуск заблокирован — диагностика уже выполняется.")
                return
            self._diagnostic_running = True
            self._surface_generation += 1
            generation = self._surface_generation

        def attach_and_render():
            renderer_id = 0
            self.log("Diagnostic worker: started for generation " + str(generation) + ".")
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

                self.log("Renderer создан; отправляю Surface в EGL.")
                session_id = int(self._surface_future(
                    generation, renderer_id, "nativeAttachSurface",
                    (Integer(renderer_id), surface),
                    (INT_CLASS, OBJECT_CLASS),
                ))
                self.log("EGL attach вернул session id: " + str(session_id))
                self.log("Diagnostic stage: EGL Surface attached; beginning regression sequence.")
                if session_id <= 0:
                    native_error = str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError"))
                    raise RuntimeError("EGL Surface attach failed: " + native_error)

                self._ensure_surface_test_active(generation, renderer_id)
                frame = self._surface_future(
                    generation, renderer_id, "nativeRenderTestBuffer",
                    (Integer(renderer_id),), (INT_CLASS,),
                )
                self.log("Java direct ByteBuffer с RGBA8 отправлен через JNI в OpenGL ES; проверяю upload, shader и quad.")
                if not bool(frame):
                    native_error = str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError"))
                    raise RuntimeError("OpenGL ES ByteBuffer frame failed: " + native_error)
                self.log("Успех: Java ByteBuffer -> JNI -> OpenGL ES.")

                bitmap = Bitmap.createBitmap(256, 256, Bitmap.Config.ARGB_8888)
                try:
                    self._surface_future(
                        generation, renderer_id, "nativePrepareTestBitmap",
                        (bitmap, Integer(0)),
                        (OBJECT_CLASS, INT_CLASS),
                    )
                    bitmap_future = self._surface_future(
                        generation, renderer_id, "nativeRenderBitmap",
                        (Integer(renderer_id), bitmap),
                        (INT_CLASS, OBJECT_CLASS),
                    )
                    self.log("Bitmap upload 1: ARGB_8888 → RGBA8; создаю GPU texture 256x256.")
                    if not bool(bitmap_future):
                        native_error = str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError"))
                        raise RuntimeError("Android Bitmap allocation upload failed: " + native_error)
                    self.log("Успех: Bitmap upload 1; texture storage allocated.")

                    self._surface_future(
                        generation, renderer_id, "nativePrepareTestBitmap",
                        (bitmap, Integer(1)),
                        (OBJECT_CLASS, INT_CLASS),
                    )
                    update_future = self._surface_future(
                        generation, renderer_id, "nativeRenderBitmap",
                        (Integer(renderer_id), bitmap),
                        (INT_CLASS, OBJECT_CLASS),
                    )
                    self.log("Bitmap upload 2: те же 256x256, новые пиксели; проверяю обновление существующей GPU texture.")
                    if not bool(update_future):
                        native_error = str(self._surface_future(generation, renderer_id, "nativeGraphicsLastError"))
                        raise RuntimeError("Android Bitmap texture update failed: " + native_error)

                    stats = str(self._surface_future(
                        generation, renderer_id, "nativeTextureStats",
                        (Integer(renderer_id),), (INT_CLASS,),
                    ))
                    self.log("Renderer-owned Bitmap preview texture stats (outside ResourceManager independent-handle accounting): " + stats)
                    if "allocations=2" not in stats or "updates=1" not in stats or "size=256x256" not in stats:
                        raise RuntimeError("Texture reuse counters mismatch; expected allocations=2 updates=1 size=256x256, got: " + stats)
                    self._status = (
                        "Успех: Bitmap upload + повторное использование GPU texture; "
                        "allocations=2, updates=1."
                    )
                    self.log(self._status)
                finally:
                    bitmap.recycle()
                if self._video_bridge_diagnostics:
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: Engine video texture bridge starting.")
                    self._run_video_texture_bridge_test(renderer_id, generation)
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic worker: Engine video texture bridge completed.")
                elif self._pool_soak_diagnostics:
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: dedicated Render Target Pool soak starting.")
                    self._run_render_target_pool_soak_test(renderer_id, generation)
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic worker: Render Target Pool soak completed.")
                elif self._extended_diagnostics:
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: explicit pixel format tests starting.")
                    self._run_pixel_format_test(renderer_id, generation)
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: R/RG channel semantics and mask-channel tests starting.")
                    self._run_channel_semantics_test(renderer_id, generation)
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: multi-mask composition tests starting.")
                    self._run_multi_mask_test(renderer_id, generation)
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: layer blend-mode tests starting.")
                    self._run_blend_mode_test(renderer_id, generation)
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: render-target pool and GPU memory tests starting.")
                    self._run_render_target_pool_test(renderer_id, generation)
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: nested GPU render-target tests starting.")
                    self._run_gpu_render_target_test(renderer_id, generation)
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: group mask and group blend tests starting.")
                    self._run_group_mask_blend_test(renderer_id, generation)
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: independent texture tests starting.")
                    self._run_independent_texture_test(renderer_id, generation)
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: Gaussian blur adapter tests starting.")
                    self._run_gaussian_blur_test(renderer_id, generation)
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: compositor regression starting.")
                    self._run_compositor_test(renderer_id, generation)
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: real-image import/upload/render starting.")
                    self._run_real_image_test(renderer_id, generation)
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: texture lifecycle stress starting.")
                    self._run_texture_lifecycle_stress_test(renderer_id, generation)
                    self._ensure_surface_test_active(generation, renderer_id)
                    self.log("Diagnostic stage: Consumer Runtime API lease lifecycle stress starting.")
                    self._run_runtime_lease_lifecycle_test(renderer_id, generation, surface)
                    self.log("Diagnostic worker: all extended stages completed.")
                else:
                    self._status = "Успех: быстрая EGL-проверка; JNI upload, Bitmap upload/update и compositor path подтверждены."
                    self.log(self._status)
            except _SurfaceTestCancelled as cancellation:
                if self._pool_soak_diagnostics:
                    self._update_diagnostic_overlay("RENDER TARGET POOL SOAK\nОТМЕНЕНО\nSurface уничтожен или окно закрыто", "cancelled")
                self.log(
                    "Lifecycle: диагностический тест штатно отменён — "
                    + str(cancellation)
                    + "; это не ошибка графического ядра."
                )
            except Exception as exception:
                with self._lock:
                    surface_still_active = (
                        not self._unloading
                        and self._surface_generation == generation
                        and self._renderer_id == renderer_id
                    )
                if not surface_still_active:
                    self.log(
                        "Lifecycle: тест прерван уничтожением Surface; "
                        "ошибка операции не засчитывается как сбой графического ядра: "
                        + str(exception)
                    )
                else:
                    self._status = "EGL test failed: " + str(exception)
                    if self._mediacodec_probe_diagnostics:
                        self._status = "MEDIACODEC_LOOP_PROBE FAIL: " + str(exception)
                        self.log(self._status)
                    elif self._video_bridge_diagnostics:
                        self._status = "VIDEO_TEXTURE_BRIDGE FAIL: " + str(exception)
                        self.log(self._status)
                    if self._pool_soak_diagnostics:
                        self._update_diagnostic_overlay("RENDER TARGET POOL SOAK\nFAIL\n" + str(exception)[:180], "error")
                    self.log_exception("Surface attach/render failed", exception)
            finally:
                with self._lock:
                    still_current = self._surface_generation == generation
                    if still_current:
                        self._diagnostic_running = False
                    should_auto_close = still_current and not self._unloading and self._dialog is not None
                self.log("Diagnostic worker: finished for generation " + str(generation) + ".")
                if should_auto_close:
                    self._destroy_renderer_async(renderer_id)
                    cleanup = self._cleanup_thread

                    def close_after_cleanup():
                        if cleanup is not None and cleanup is not threading.current_thread():
                            cleanup.join()
                        if self._pool_soak_diagnostics:
                            threading.Event().wait(1.8)
                        def dismiss_on_ui():
                            with self._lock:
                                if self._surface_generation != generation:
                                    return
                                dialog_to_close = self._dialog
                            if dialog_to_close is not None:
                                try:
                                    self.log("UI: auto-closing completed diagnostic window.")
                                    dialog_to_close.dismiss()
                                except Exception as close_error:
                                    self.log("UI: automatic diagnostic close failed: " + str(close_error))
                        try:
                            run_on_ui_thread(dismiss_on_ui)
                        except Exception as dispatch_error:
                            self.log("UI: could not dispatch automatic close: " + str(dispatch_error))

                    threading.Thread(
                        target=close_after_cleanup,
                        name="chatwall-diagnostic-auto-close",
                        daemon=True,
                    ).start()

        threading.Thread(
            target=attach_and_render,
            name="chatwall-native-surface-test",
            daemon=True,
        ).start()

    def _surface_destroyed(self):
        self.log("Surface: surfaceDestroyed; освобождаю EGL.")
        with self._lock:
            self._surface_generation += 1
            self._diagnostic_running = False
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
                    self.log("Renderer cleanup: EGL detach завершён (native detach или сессия уже отсутствовала).")
                else:
                    native_error = str(self._call("nativeGraphicsLastError"))
                    self.log(
                        "Renderer cleanup WARNING: EGL detach не подтверждён: "
                        + native_error
                    )
            except Exception as exception:
                self.log_exception("Surface detach failed", exception)

            # This global counter remains readable after detach. Check it even when
            # the renderer was already detached or native detach reported failure.
            expected_live = getattr(self, "_expected_live_texture_count_after_cleanup", None)
            if expected_live is not None:
                try:
                    live_future = self._call("nativeLiveTextureCount", (Integer(renderer_id),), (INT_CLASS,))
                    live_after = int(live_future.get())
                    self.log("Native independent texture handles after session teardown: " + str(live_after))
                    if live_after != int(expected_live):
                        self.log("Renderer cleanup WARNING: expected " + str(expected_live) + " live handles after detach.")
                    else:
                        self.log("Renderer cleanup: all session-owned GPU texture handles released.")
                except Exception as exception:
                    self.log_exception("Texture teardown verification failed", exception)
                finally:
                    self._expected_live_texture_count_after_cleanup = None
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

    def shutdown(self):
        with self._lock:
            self._unloading = True
            self._surface_generation += 1
            self._diagnostic_running = False
            self._core_loaded = False
        self._destroy_renderer_async()
        dialog = self._dialog
        self._dialog = None
        if dialog is not None:
            try:
                dialog.dismiss()
            except Exception:
                pass
