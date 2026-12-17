# -*- coding: utf-8 -*-
"""New Chat Live Wallpapers Consumer; graphics and media engines stay in ChatWallEngine."""
import datetime
import json
import os
import sys
import uuid
import threading
import time
import traceback

from java import jclass, jarray, jint, dynamic_proxy
from base_plugin import BasePlugin, MethodHook
from client_utils import get_last_fragment
from org.telegram.messenger import ApplicationLoader
from ui.settings import Divider, Header, Text
from android_utils import run_on_ui_thread


MAX_SOURCE_BYTES = 64 * 1024 * 1024
MAX_VIDEO_SOURCE_BYTES = 256 * 1024 * 1024
MAX_VIDEO_OUTPUT_DIMENSION = 2048
MAX_DECODED_BITMAP_BYTES = 16 * 1024 * 1024
MAX_DECODE_DIMENSION = 4096
SOURCE_PICKER_REQUEST = 0xC7A1

# Native MessageDrawable constructor arguments for ExteraGram's eight chat-bubble theme keys.
# Custom ResourcesProvider drawables are deliberately not replaced by the factory probe.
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

# Use ExteraGram's native maximum corner rounding for this isolated visual probe.
# This changes only MessageDrawable's own radius calculation; it does not replace Path rendering.
MESSAGE_BUBBLE_FACTORY_ROUNDING = 1.0


def _coerce_java_int(value, name):
    """Normalize Python integers and Java boxed integral values at the Consumer boundary."""
    if isinstance(value, bool):
        raise TypeError(name + " must be an integer")
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        try:
            return int(str(value).strip())
        except (TypeError, ValueError, OverflowError):
            raise TypeError(name + " must be an integer")


def is_duplicate_picker_result(signature, now, previous_signature, previous_time, window_seconds=2.0):
    """Return True only for the same SAF result repeated inside the short callback window."""
    if signature != previous_signature or previous_time is None:
        return False
    elapsed = float(now) - float(previous_time)
    return 0.0 <= elapsed <= float(window_seconds)


def normalize_media_mime(value):
    """Normalize provider/decoder MIME strings without trusting them as file identity."""
    value = str(value or "").split(";", 1)[0].strip().lower()
    return "image/jpeg" if value == "image/jpg" else value


def media_extension_for_detected_mime(value):
    """Choose a private source extension only from the decoder-confirmed format."""
    mime_type = normalize_media_mime(value)
    if mime_type == "image/png":
        return ".png"
    if mime_type == "image/jpeg":
        return ".jpg"
    if mime_type == "video/mp4":
        return ".mp4"
    raise ValueError("Поддерживаются только PNG/JPEG и MP4; detected MIME=" + (mime_type or "unknown"))


def is_mp4_container_header(header):
    """Check ISO-BMFF ftyp brands; provider MIME and filename are not trusted."""
    if header is None:
        return False
    if isinstance(header, str):
        try:
            header = header.encode("latin1")
        except Exception:
            return False
    if len(header) < 12 or header[4:8] != b"ftyp":
        return False
    accepted = tuple(value.encode("ascii") for value in (
        "isom", "iso2", "mp41", "mp42", "avc1", "M4V ", "MSNV", "dash"
    ))
    brands = [header[8:12]]
    for offset in range(16, min(len(header), 64), 4):
        brands.append(header[offset:offset + 4])
    return any(brand in accepted for brand in brands)


def compute_video_output_size(width, height, rotation_degrees=0,
                              max_dimension=MAX_VIDEO_OUTPUT_DIMENSION):
    """Return aspect-preserving output dimensions after applying MP4 rotation metadata."""
    width, height = int(width), int(height)
    rotation = int(rotation_degrees) % 360
    max_dimension = int(max_dimension)
    if (width <= 0 or height <= 0 or width > 32768 or height > 32768
            or max_dimension <= 0 or rotation not in (0, 90, 180, 270)):
        raise ValueError("Invalid video dimensions, rotation or output limit")
    if rotation in (90, 270):
        width, height = height, width
    scale = min(1.0, float(max_dimension) / float(max(width, height)))
    output_width = max(1, int(width * scale))
    output_height = max(1, int(height * scale))
    if max(output_width, output_height) > max_dimension:
        raise ValueError("Video output dimensions exceed configured limit")
    return output_width, output_height


def compute_bitmap_sample_size(width, height, max_dimension=MAX_DECODE_DIMENSION,
                               max_bytes=MAX_DECODED_BITMAP_BYTES):
    width = int(width)
    height = int(height)
    max_dimension = int(max_dimension)
    max_bytes = int(max_bytes)
    if width <= 0 or height <= 0 or max_dimension <= 0 or max_bytes < 4:
        raise ValueError("Invalid image bounds or decode budget")
    sample = 1
    while True:
        decoded_width = (width + sample - 1) // sample
        decoded_height = (height + sample - 1) // sample
        if (decoded_width <= max_dimension and decoded_height <= max_dimension
                and decoded_width * decoded_height * 4 <= max_bytes):
            return sample
        sample *= 2
        if sample > (1 << 30):
            raise ValueError("Image dimensions exceed supported decode bounds")


__id__ = "chat_live_wallpapers_next"
__name__ = "Chat Live Wallpapers"
__description__ = "Новый потребитель ChatWallEngine для глобальных и персональных живых обоев"
__author__ = "@DeathSpank17"
__version__ = "0.7.18-bubble-native-rounding-probe-build1"
__build_marker__ = "20261217-consumer-bubble-native-rounding-probe-035"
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
        self.last_dialog = None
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
        self.last_dialog = dialog_id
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
        self.last_dialog = None

    def snapshot(self):
        return {
            "active_fragment": self.active_fragment,
            "active_dialog": self.active_dialog,
            "last_dialog": self.last_dialog,
            "generation": self.generation,
            "known_fragments": len(self.fragments),
        }


class ChatAssignmentStore(object):
    """Versioned global/per-dialog assignment persistence using BasePlugin settings."""
    SCHEMA_VERSION = 1
    OFF = "__off__"

    def __init__(self, getter, setter, logger=None):
        self._get = getter
        self._set = setter
        self._log = logger or (lambda message: None)
        self._data = None

    @staticmethod
    def _dialog_key(dialog_id):
        value = int(dialog_id)
        if value == 0:
            raise ValueError("dialog_id=0 is not a valid chat identity")
        return str(value)

    @classmethod
    def _asset_key(cls, asset_id, allow_off=False):
        if allow_off and asset_id == cls.OFF:
            return cls.OFF
        if asset_id is None:
            return None
        value = str(asset_id).strip()
        if not value or len(value) > 512 or value == cls.OFF:
            raise ValueError("asset_id must be a non-empty stable key of at most 512 characters")
        return value

    def load(self):
        if self._data is not None:
            return self._data
        data = {"schema_version": self.SCHEMA_VERSION, "global": None, "chats": {}}
        try:
            raw = self._get() or ""
            if raw:
                parsed = json.loads(raw)
                if not isinstance(parsed, dict):
                    raise ValueError("assignment root is not an object")
                version = int(parsed.get("schema_version", 0))
                if version != self.SCHEMA_VERSION:
                    raise ValueError("unsupported assignment schema version: %s" % version)
                global_key = self._asset_key(parsed.get("global"))
                chats = parsed.get("chats", {})
                if not isinstance(chats, dict):
                    raise ValueError("assignment chats is not an object")
                valid_chats = {}
                for key, value in chats.items():
                    try:
                        dialog_key = self._dialog_key(key)
                        asset_key = self._asset_key(value, allow_off=True)
                        if asset_key is not None:
                            valid_chats[dialog_key] = asset_key
                    except Exception as error:
                        self._log("AssignmentStore: skipped invalid chat entry %s: %s" % (key, error))
                data = {"schema_version": self.SCHEMA_VERSION, "global": global_key, "chats": valid_chats}
        except Exception as error:
            self._log("AssignmentStore: stored data could not be loaded; using empty defaults: %s" % error)
        self._data = data
        return self._data

    def _save(self):
        data = self.load()
        raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self._set(raw)

    def set_global(self, asset_id):
        self.load()["global"] = self._asset_key(asset_id)
        self._save()

    def set_chat(self, dialog_id, asset_id):
        key = self._dialog_key(dialog_id)
        value = self._asset_key(asset_id, allow_off=True)
        if value is None:
            raise ValueError("Use clear_chat() to remove a chat override")
        self.load()["chats"][key] = value
        self._save()

    def clear_chat(self, dialog_id):
        self.load()["chats"].pop(self._dialog_key(dialog_id), None)
        self._save()

    def get_chat_override(self, dialog_id):
        return self.load()["chats"].get(self._dialog_key(dialog_id))

    def resolve(self, dialog_id):
        own = self.get_chat_override(dialog_id)
        if own == self.OFF:
            return None
        return own if own is not None else self.load()["global"]

    def is_referenced(self, asset_id):
        value = self._asset_key(asset_id)
        if value is None:
            return False
        data = self.load()
        return data["global"] == value or value in data["chats"].values()

    def snapshot(self):
        data = self.load()
        return {
            "schema_version": data["schema_version"],
            "has_global": data["global"] is not None,
            "chat_overrides": len(data["chats"]),
            "global": data["global"],
        }


class MediaSourceCatalog(object):
    """Persistent catalog of app-private imported static PNG/JPEG sources."""
    SCHEMA_VERSION = 1
    MAX_SOURCES = 128
    MAX_SOURCE_BYTES = 64 * 1024 * 1024
    MAX_VIDEO_SOURCE_BYTES = 256 * 1024 * 1024
    ALLOWED_MIME = ("image/png", "image/jpeg", "video/mp4")
    ROOT = "chat_live_wallpapers_next/sources/"

    def __init__(self, getter, setter, logger=None):
        self._get = getter
        self._set = setter
        self._log = logger or (lambda message: None)
        self._data = None

    @classmethod
    def _validate(cls, record):
        if not isinstance(record, dict):
            raise ValueError("source record is not an object")
        source_id = str(record.get("source_id", "")).strip().lower()
        if len(source_id) != 32 or any(ch not in "0123456789abcdef" for ch in source_id):
            raise ValueError("source_id must be a 32-character hexadecimal ID")
        relative_path = str(record.get("relative_path", "")).replace("\\", "/")
        parts = relative_path.split("/")
        if (not relative_path.startswith(cls.ROOT) or ".." in parts
                or len(parts) != 3 or not parts[-1].startswith(source_id + ".")):
            raise ValueError("source path is outside the private media catalog")
        mime_type = str(record.get("mime_type", "")).lower()
        if mime_type not in cls.ALLOWED_MIME:
            raise ValueError("unsupported media MIME type: " + mime_type)
        kind = str(record.get("kind") or ("video" if mime_type == "video/mp4" else "image")).lower()
        if kind not in ("image", "video"):
            raise ValueError("unsupported media source kind: " + kind)
        if (kind == "image" and mime_type not in ("image/png", "image/jpeg")
                or kind == "video" and mime_type != "video/mp4"):
            raise ValueError("media kind does not match detected MIME type")
        expected_extension = ".mp4" if kind == "video" else (".png" if mime_type == "image/png" else ".jpg")
        if not relative_path.lower().endswith(expected_extension):
            raise ValueError("media source extension does not match detected MIME type")
        size_bytes = int(record.get("size_bytes", 0))
        width = int(record.get("width", 0))
        height = int(record.get("height", 0))
        size_limit = cls.MAX_VIDEO_SOURCE_BYTES if kind == "video" else cls.MAX_SOURCE_BYTES
        if size_bytes <= 0 or size_bytes > size_limit:
            raise ValueError("source file size is outside the media import limit")
        if width <= 0 or height <= 0 or width > 32768 or height > 32768:
            raise ValueError("source media dimensions are invalid or excessive")
        display_name = str(record.get("display_name", "Imported media")).replace("\\", "/").split("/")[-1][:128]
        value = {
            "source_id": source_id,
            "relative_path": relative_path,
            "mime_type": mime_type,
            "kind": kind,
            "display_name": display_name or "Imported media",
            "size_bytes": size_bytes,
            "width": width,
            "height": height,
            "created_at": str(record.get("created_at", ""))[:64],
        }
        if kind == "video":
            duration_ms = int(record.get("duration_ms", 0))
            rotation = int(record.get("rotation_degrees", 0)) % 360
            if duration_ms <= 0 or duration_ms > 7 * 24 * 60 * 60 * 1000:
                raise ValueError("video duration is invalid or excessive")
            if rotation not in (0, 90, 180, 270):
                raise ValueError("video rotation metadata is unsupported")
            output_width, output_height = compute_video_output_size(width, height, rotation)
            value.update({
                "duration_ms": duration_ms,
                "rotation_degrees": rotation,
                "output_width": output_width,
                "output_height": output_height,
            })
        return value

    def load(self):
        if self._data is not None:
            return self._data
        data = {"schema_version": self.SCHEMA_VERSION, "sources": []}
        try:
            raw = self._get() or ""
            if raw:
                parsed = json.loads(raw)
                if not isinstance(parsed, dict):
                    raise ValueError("catalog root is not an object")
                if int(parsed.get("schema_version", 0)) != self.SCHEMA_VERSION:
                    raise ValueError("unsupported media catalog schema")
                records = parsed.get("sources", [])
                if not isinstance(records, list):
                    raise ValueError("catalog sources is not a list")
                valid = []
                seen = set()
                for item in records:
                    try:
                        record = self._validate(item)
                        if record["source_id"] in seen:
                            continue
                        seen.add(record["source_id"])
                        valid.append(record)
                    except Exception as error:
                        self._log("MediaSourceCatalog: skipped invalid source: %s" % error)
                data = {"schema_version": self.SCHEMA_VERSION, "sources": valid[:self.MAX_SOURCES]}
        except Exception as error:
            self._log("MediaSourceCatalog: stored data could not be loaded; using empty defaults: %s" % error)
        self._data = data
        return self._data

    def _save(self):
        data = self.load()
        self._set(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")))

    def add(self, record):
        value = self._validate(record)
        data = self.load()
        if any(item["source_id"] == value["source_id"] for item in data["sources"]):
            raise ValueError("source_id already exists")
        if len(data["sources"]) >= self.MAX_SOURCES:
            raise ValueError("media catalog capacity reached")
        data["sources"].append(value)
        self._save()
        return dict(value)

    def get(self, source_id):
        key = str(source_id)
        for record in self.load()["sources"]:
            if record["source_id"] == key:
                return dict(record)
        return None

    def list_sources(self):
        return [dict(item) for item in self.load()["sources"]]

    def remove(self, source_id):
        data = self.load()
        key = str(source_id)
        for index, record in enumerate(data["sources"]):
            if record["source_id"] == key:
                removed = data["sources"].pop(index)
                self._save()
                return dict(removed)
        return None

    def snapshot(self):
        data = self.load()
        return {"schema_version": data["schema_version"], "source_count": len(data["sources"])}



class EngineAssetCacheClient(object):
    """Namespaced Consumer adapter for the Engine-owned CPU Asset Cache Manager."""
    PREFIX = "chat_live_wallpapers_next"
    PRIORITY_BACKGROUND = 0
    PRIORITY_NEAR_TERM = 1
    PRIORITY_IMMEDIATE = 2
    STATE_NAMES = {
        0: "missing",
        1: "queued",
        2: "decoding",
        3: "prepared",
        4: "failed",
    }

    def __init__(self, asset_api, logger=None, string_type=None,
                 long_type=None):
        self._api = asset_api
        self._log = logger or (lambda message: None)
        self._String = string_type or str
        self._Long = long_type or int
        self._bindings = {}
        self._callables = {}

    @classmethod
    def chat_key(cls, dialog_id):
        value = int(dialog_id)
        if value == 0:
            raise ValueError("dialog_id=0 is not a valid chat identity")
        return cls.PREFIX + ":chat:" + str(value)

    @classmethod
    def cache_key(cls, asset_id):
        value = str(asset_id).strip()
        if not value or len(value) > 512:
            raise ValueError("asset_id must be a non-empty stable key of at most 512 characters")
        return cls.PREFIX + ":asset:" + value

    def _invoke(self, name, *args):
        typed_name = {
            "assign": "asset_assign", "remove_assignment": "asset_remove_assignment",
            "activate": "asset_activate", "deactivate": "asset_deactivate",
            "preload": "asset_preload", "get": "asset_get", "state": "asset_state",
            "failure": "asset_failure", "invalidate": "asset_invalidate", "stats": "asset_stats",
        }.get(name)
        method = getattr(self._api, typed_name, None) if typed_name else None
        if not callable(method):
            raise RuntimeError("Typed Engine Asset Cache method is unavailable: " + str(typed_name or name))
        return method(*args)

    def bind(self, dialog_id, asset_id):
        dialog_id = int(dialog_id)
        chat_id = self.chat_key(dialog_id)
        key = self.cache_key(asset_id)
        current = self._bindings.get(dialog_id)
        if current is not None and current["cache_key"] == key:
            return current
        if current is not None:
            self.remove(dialog_id)
        generation = int(self._invoke(
            "assign", self._String(chat_id), self._String(key)
        ))
        if generation <= 0:
            raise RuntimeError("Engine Asset Cache rejected assignment for dialog " + str(dialog_id))
        binding = {
            "dialog_id": dialog_id,
            "asset_id": str(asset_id),
            "chat_key": chat_id,
            "cache_key": key,
            "generation": generation,
            "lease": None,
        }
        self._bindings[dialog_id] = binding
        self._log("Asset cache assignment: dialog=%d key=%s generation=%d" % (
            dialog_id, key, generation
        ))
        return binding

    def activate(self, dialog_id, asset_id):
        binding = self.bind(dialog_id, asset_id)
        if binding["lease"] is None:
            lease = int(self._invoke(
                "activate",
                self._String(binding["chat_key"]),
                int(binding["generation"]),
            ))
            if lease <= 0:
                raise RuntimeError("Engine Asset Cache failed to acquire active lease")
            binding["lease"] = lease
        return dict(binding)

    def preload(self, dialog_id, asset_id, decoder, priority=PRIORITY_NEAR_TERM):
        if decoder is None:
            raise ValueError("A Java Callable decoder is required")
        priority = int(priority)
        if priority < self.PRIORITY_BACKGROUND or priority > self.PRIORITY_IMMEDIATE:
            raise ValueError("Unsupported Asset Cache priority: " + str(priority))
        binding = self.bind(dialog_id, asset_id)
        token = (binding["dialog_id"], binding["generation"], binding["cache_key"])
        self._callables[token] = decoder
        try:
            accepted = bool(self._invoke(
                "preload",
                self._String(binding["chat_key"]),
                self._String(binding["cache_key"]),
                int(binding["generation"]),
                priority,
                decoder,
            ))
        except Exception:
            self._callables.pop(token, None)
            raise
        if accepted:
            self._log("Asset cache preload queued: dialog=%d priority=%d key=%s" % (
                binding["dialog_id"], priority, binding["cache_key"]
            ))
        else:
            self._callables.pop(token, None)
            self._log("Asset cache preload rejected: dialog=%d key=%s" % (
                binding["dialog_id"], binding["cache_key"]
            ))
        return accepted

    def state(self, dialog_id):
        binding = self._bindings.get(int(dialog_id))
        if binding is None:
            return 0
        value = int(self._invoke("state", self._String(binding["cache_key"])))
        if value not in (1, 2):
            self._callables.pop((
                binding["dialog_id"], binding["generation"], binding["cache_key"]
            ), None)
        return value

    def state_name(self, dialog_id):
        return self.STATE_NAMES.get(self.state(dialog_id), "unknown")

    def get(self, dialog_id):
        binding = self._bindings.get(int(dialog_id))
        if binding is None:
            return None
        return self._invoke("get", self._String(binding["cache_key"]))

    def failure(self, dialog_id):
        binding = self._bindings.get(int(dialog_id))
        if binding is None:
            return None
        value = self._invoke("failure", self._String(binding["cache_key"]))
        return None if value is None else str(value)

    def release(self, dialog_id):
        dialog_id = int(dialog_id)
        binding = self._bindings.get(dialog_id)
        if binding is None or binding["lease"] is None:
            return True
        lease = binding["lease"]
        released = bool(self._invoke(
            "deactivate",
            self._String(binding["chat_key"]),
            int(binding["generation"]),
            int(lease),
        ))
        binding["lease"] = None
        if not released:
            self._log("Asset cache lease was already stale: dialog=%d generation=%d lease=%d" % (
                dialog_id, binding["generation"], lease
            ))
        return released

    def remove(self, dialog_id):
        dialog_id = int(dialog_id)
        binding = self._bindings.get(dialog_id)
        if binding is None:
            return False
        try:
            self.release(dialog_id)
        except Exception as error:
            # remove_assignment also clears Engine-side active leases; do not leak
            # this Consumer's assignment if a separate deactivate call fails.
            self._log("Asset cache lease release warning before removal: dialog=%d error=%s" % (
                dialog_id, error
            ))
        self._invoke("remove_assignment", self._String(binding["chat_key"]))
        self._bindings.pop(dialog_id, None)
        self._callables.pop((
            binding["dialog_id"], binding["generation"], binding["cache_key"]
        ), None)
        self._log("Asset cache assignment removed: dialog=%d" % dialog_id)
        return True

    def decoder_finished(self, dialog_id, generation, cache_key):
        self._callables.pop((int(dialog_id), int(generation), str(cache_key)), None)

    def invalidate(self, asset_id):
        key = self.cache_key(asset_id)
        self._invoke("invalidate", self._String(key))
        for token in list(self._callables.keys()):
            if token[2] == key:
                self._callables.pop(token, None)

    def stats(self):
        value = self._invoke("stats")
        return str(value)

    def close(self):
        for dialog_id in list(self._bindings.keys()):
            try:
                self.remove(dialog_id)
            except Exception as error:
                self._log("Asset cache cleanup failed for dialog=%d: %s" % (
                    dialog_id, error
                ))
        self._callables.clear()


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


class _MessageDrawableBubbleHook(MethodHook):
    """Applies bubble preferences around the exact drawCached overload called by ChatMessageCell."""

    def __init__(self, plugin):
        super().__init__()
        self.plugin = plugin
        self._states = {}

    @staticmethod
    def _param_key(param):
        return int(jclass("java.lang.System").identityHashCode(param))

    def before_hooked_method(self, param):
        if not self.plugin._bubble_hook_status:
            return
        self.plugin._bubble_draw_calls += 1
        try:
            state = self.plugin._begin_message_bubble_draw(param.thisObject)
            if state is not None:
                self._states[self._param_key(param)] = state
                self.plugin._bubble_applied += 1
            else:
                self.plugin._bubble_skipped += 1
            self.plugin._log_bubble_hook_stats_if_needed()
        except Exception as error:
            self.plugin._bubble_errors += 1
            self.plugin._bubble_hook_status = False
            self.plugin.log_exception("message bubble hook disabled after pre-draw failure", error)

    def after_hooked_method(self, param):
        state = self._states.pop(self._param_key(param), None)
        try:
            self.plugin._capture_message_bubble_geometry(param)
        except Exception as error:
            # Geometry is diagnostic-only; it must never disable the working bubble hook.
            self.plugin.log_exception("message bubble geometry probe sample failed", error)
        if state is None:
            return
        try:
            self.plugin._end_message_bubble_draw(param.thisObject, state)
        except Exception as error:
            self.plugin._bubble_errors += 1
            self.plugin._bubble_hook_status = False
            self.plugin.log_exception("message bubble hook disabled after restore failure", error)


class _MessageBubbleFactoryHook(MethodHook):
    """Returns a per-ChatMessageCell native MessageDrawable at the host drawable lookup point."""

    def __init__(self, plugin):
        super().__init__()
        self.plugin = plugin

    def after_hooked_method(self, param):
        if not self.plugin._bubble_factory_hook_status or self.plugin._unloading:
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
            self.plugin._bubble_factory_errors += 1
            self.plugin._bubble_factory_hook_status = False
            self.plugin.log_exception("message bubble factory disabled after lookup failure", error)


class _BubbleOpacitySeekBarDelegate(dynamic_proxy(jclass("org.telegram.ui.Components.SeekBarView$SeekBarViewDelegate"))):
    """Telegram-native stepped seek bar delegate for one bubble direction."""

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
    """Commits staged opacity through the Android View listener accepted by Telegram's dialog button."""

    def __init__(self, plugin, delegate, dialog):
        super().__init__()
        self.plugin = plugin
        self.delegate = delegate
        self.dialog = dialog

    def onClick(self, view):
        try:
            self.plugin._set_bubble_opacity(self.delegate.direction, self.delegate.pending_value)
            self.dialog.dismiss()
        except Exception as error:
            self.plugin.log_exception("message bubble opacity dialog callback", error)


class _PhotoViewerFullscreenHook(MethodHook):
    """Logs both sides of Telegram PhotoViewer transitions without changing playback."""

    def __init__(self, plugin, event):
        super().__init__()
        self.plugin = plugin
        self.event = event

    def before_hooked_method(self, param):
        if self.plugin._unloading:
            return
        try:
            self.plugin._log_photo_viewer_hook(param, self.event, "before")
        except Exception as error:
            self.plugin.log_exception("PhotoViewer fullscreen before " + self.event, error)

    def after_hooked_method(self, param):
        if self.plugin._unloading:
            return
        try:
            self.plugin._on_photo_viewer_fullscreen_state(param, self.event)
        except Exception as error:
            self.plugin.log_exception("PhotoViewer fullscreen after " + self.event, error)


class _RoundVideoDiagnosticRunnable(dynamic_proxy(jclass("java.lang.Runnable"))):
    """Main-thread polling callback for read-only round-video diagnostics."""

    def __init__(self, plugin):
        super().__init__()
        self.plugin = plugin

    def run(self):
        if self.plugin._unloading:
            return
        self.plugin._poll_round_video_diagnostics()


class _MediaPickerResultHook(MethodHook):
    """Receives Android SAF results through the supported BasePlugin hook API."""

    def __init__(self, plugin):
        super().__init__()
        self.plugin = plugin

    def after_hooked_method(self, param):
        if self.plugin._unloading:
            return
        try:
            self.plugin._on_media_picker_result(param)
        except Exception as error:
            self.plugin.log_exception("media picker result callback", error)


class EngineRuntime(object):
    """Validated, lease-scoped typed view of the already-loaded ChatWallEngine API."""
    CONSUMER_ID = "chat_live_wallpapers_next"
    REQUIRED_METHODS = (
        "create_renderer", "destroy_renderer", "attach_surface", "detach_surface",
        "create_texture", "delete_texture", "upload_bitmap", "render_scene",
        "asset_assign", "asset_remove_assignment", "asset_activate", "asset_deactivate",
        "asset_preload", "asset_get", "asset_state", "asset_failure",
        "asset_invalidate", "asset_stats", "close",
    )
    VIDEO_METHODS = (
        "create_video_engine", "create_video_source", "create_video_session_from_source",
        "video_on_prepared", "video_mark_error", "video_control", "delete_video_source",
    )
    MEDIA_CODEC_METHODS = (
        "create_media_codec_video_engine", "create_video_source",
        "create_media_codec_video_session_from_source", "video_media_codec_control",
        "video_media_codec_info", "video_media_codec_stats", "video_media_codec_error",
        "delete_video_source",
    )

    def __init__(self, module, runtime_info):
        self.module = module
        self.runtime_info = runtime_info
        self.api = runtime_info.get("runtime")
        self.capabilities = dict(runtime_info.get("capabilities") or {})
        self.engine_version = str(getattr(module, "__version__", "unknown"))
        self.native_core_version = str(runtime_info.get("version", "unknown"))

    @classmethod
    def resolve(cls):
        module = sys.modules.get("chatwall_engine")
        engine = getattr(module, "_ACTIVE_INSTANCE", None) if module is not None else None
        getter = getattr(engine, "get_runtime_api", None) if engine is not None else None
        info = getter(cls.CONSUMER_ID) if callable(getter) else None
        if not isinstance(info, dict):
            raise RuntimeContractError("ChatWallEngine typed Runtime API недоступен. Проверь загрузку Engine.")
        if int(info.get("api_version", 0)) != 1 or int(info.get("api_revision", 0)) < 2:
            raise RuntimeContractError("Требуется ChatWallEngine typed Runtime API v1 revision 2 или новее.")
        result = cls(module, info)
        if result.api is None:
            raise RuntimeContractError("Engine не выдал lease-scoped Runtime facade.")
        missing = [name for name in cls.REQUIRED_METHODS
                   if not callable(getattr(result.api, name, None))]
        if missing:
            raise RuntimeContractError("В typed Runtime facade отсутствуют методы: " + ", ".join(missing))
        if not result.capabilities.get("renderer.consumer_leases"):
            raise RuntimeContractError("Engine не подтвердил изоляцию renderer leases.")
        if not result.capabilities.get("renderer.atomic_scene"):
            raise RuntimeContractError("Engine не поддерживает атомарную отправку сцены.")
        if result.engine_version == "unknown" or result.native_core_version == "unknown":
            raise RuntimeContractError("Engine или Native Core не сообщил свою версию.")
        return result

    def require_video_bridge(self):
        if not self.capabilities.get("video.texture_bridge"):
            raise RuntimeContractError("Installed Engine does not expose video.texture_bridge")
        missing = [name for name in self.VIDEO_METHODS
                   if not callable(getattr(self.api, name, None))]
        if missing:
            raise RuntimeContractError("Typed Engine Video Texture Bridge is incomplete: " + ", ".join(missing))
        return True

    @property
    def video_diagnostics_available(self):
        return (bool(self.capabilities.get("video.texture_bridge.diagnostics"))
                and bool(self.capabilities.get("video.texture_bridge.playback_position_diagnostics"))
                and all(
            callable(getattr(self.api, name, None))
            for name in ("video_source_stats", "video_frame_listener_stats")
        ))

    @property
    def media_codec_video_available(self):
        return (bool(self.capabilities.get("video.mediacodec_loop_backend"))
                and all(callable(getattr(self.api, name, None))
                        for name in self.MEDIA_CODEC_METHODS))

    @property
    def media_codec_video_diagnostics_available(self):
        return (self.media_codec_video_available
                and bool(self.capabilities.get("video.texture_bridge.diagnostics"))
                and callable(getattr(self.api, "video_source_stats", None)))

    def close(self):
        if self.api is None:
            return False
        api, self.api = self.api, None
        return bool(api.close())


_SourcePickerClickIface = jclass("android.content.DialogInterface$OnClickListener")


class _SourcePickerDialogClick(dynamic_proxy(_SourcePickerClickIface)):
    """Keeps a typed Android list-dialog callback alive while the picker is shown."""

    def __init__(self, plugin, source_ids, assignment_target=None):
        super().__init__()
        self.plugin = plugin
        self.source_ids = list(source_ids)
        self.assignment_target = assignment_target

    def onClick(self, dialog, which):
        try:
            index = int(which)
            if index < 0 or index >= len(self.source_ids):
                return
            source_id = self.source_ids[index]
            if not self.plugin._select_media_source(source_id):
                return
            if self.assignment_target == "global":
                self.plugin.set_global_assignment(source_id)
                message = "Обои назначены для всех чатов"
            elif self.assignment_target is not None:
                self.plugin.set_chat_assignment(int(self.assignment_target), source_id)
                message = "Обои назначены для этого чата"
            else:
                return
            jclass("android.widget.Toast").makeText(self.plugin.ctx, message, 0).show()
            self.plugin.log("Chat menu assignment applied: target=%s source=%s" % (
                str(self.assignment_target), str(source_id)
            ))
        except Exception as error:
            self.plugin.log_exception("media source selection callback", error)


class _ActionMenuDialogClick(dynamic_proxy(_SourcePickerClickIface)):
    """Retains callbacks for the per-chat wallpaper action dialog."""
    def __init__(self, plugin, actions):
        super().__init__()
        self.plugin = plugin
        self.actions = list(actions)
    def onClick(self, dialog, which):
        try:
            index = int(which)
            if 0 <= index < len(self.actions):
                self.actions[index]()
        except Exception as error:
            self.plugin.log_exception("chat menu callback", error)



class EngineNativeRendererClient(object):
    """Consumer-owned renderer adapter using only the typed, lease-scoped Engine facade."""
    FIT_COVER = 2

    def __init__(self, runtime_api, logger):
        required = ("create_renderer", "attach_surface", "create_texture", "upload_bitmap",
                    "render_scene", "delete_texture", "detach_surface", "destroy_renderer")
        missing = [name for name in required if not callable(getattr(runtime_api, name, None))]
        if missing:
            raise RuntimeContractError("Typed native presentation API is incomplete: " + repr(missing))
        self._api, self._log = runtime_api, logger
        self._lock = threading.RLock()
        self._renderer_id = int(runtime_api.create_renderer())
        if self._renderer_id <= 0:
            raise RuntimeError("ChatWallEngine refused to create a leased renderer")
        self._surface_attached, self._texture_id, self._closed = False, 0, False

    @property
    def renderer_id(self):
        return self._renderer_id

    @staticmethod
    def _await(value, label):
        if value is None:
            raise RuntimeError("ChatWallEngine returned no result for " + label)
        getter = getattr(value, "get", None)
        return getter() if callable(getter) else value

    @staticmethod
    def _primitive_array(component_type, values, setter):
        Array = jclass("java.lang.reflect.Array")
        result = Array.newInstance(component_type, len(values))
        write = getattr(Array, setter)
        for index, value in enumerate(values):
            write(result, index, value)
        return result

    def attach_surface(self, surface):
        with self._lock:
            if self._closed or self._surface_attached or surface is None:
                raise RuntimeError("Renderer closed, already attached, or Surface missing")
            attached = self._await(self._api.attach_surface(self._renderer_id, surface), "attach_surface")
            if int(attached or 0) <= 0:
                raise RuntimeError("ChatWallEngine Surface attachment failed")
            self._surface_attached = True
            try:
                self._texture_id = int(self._await(self._api.create_texture(self._renderer_id), "create_texture") or 0)
                if self._texture_id <= 0:
                    raise RuntimeError("ChatWallEngine texture allocation failed")
            except Exception:
                try:
                    self._await(self._api.detach_surface(self._renderer_id), "detach_surface")
                finally:
                    self._surface_attached = False
                raise
            self._log("Typed Runtime Surface attached; renderer=%d texture=%d" % (self._renderer_id, self._texture_id))
            return self._texture_id

    def _present_texture_locked(self, texture_id):
        texture_id = int(texture_id)
        if texture_id <= 0:
            raise ValueError("A valid Engine texture ID is required")
        Long, Float, Integer = jclass("java.lang.Long"), jclass("java.lang.Float"), jclass("java.lang.Integer")
        texture_ids = self._primitive_array(Long.TYPE, [texture_id], "setLong")
        layer_data = self._primitive_array(Float.TYPE, [0.0, 0.0, 1.0, 1.0, 0.0, 1.0], "setFloat")
        fit_modes = self._primitive_array(Integer.TYPE, [self.FIT_COVER], "setInt")
        rendered = self._await(self._api.render_scene(
            self._renderer_id, (0.0, 0.0, 0.0, 1.0), texture_ids, layer_data, fit_modes
        ), "render_scene")
        if not bool(rendered):
            raise RuntimeError("ChatWallEngine atomic COVER scene render failed")
        self._log("Typed Runtime atomic scene submitted: renderer=%d texture=%d layers=1 fit=cover" %
                  (self._renderer_id, texture_id))
        return True

    def present_texture(self, texture_id):
        """Submit an Engine-owned RGBA texture without uploading or taking ownership of it."""
        with self._lock:
            if self._closed or not self._surface_attached:
                raise RuntimeError("Renderer is not ready to present an Engine-owned texture")
            return self._present_texture_locked(texture_id)

    def present_bitmap(self, bitmap):
        with self._lock:
            if self._closed or not self._surface_attached or self._texture_id <= 0 or bitmap is None:
                raise RuntimeError("Renderer is not ready for a prepared Bitmap")
            uploaded = self._await(self._api.upload_bitmap(self._renderer_id, self._texture_id, bitmap), "upload_bitmap")
            if not bool(uploaded):
                raise RuntimeError("ChatWallEngine Bitmap texture upload failed")
            return self._present_texture_locked(self._texture_id)

    def detach_surface(self):
        with self._lock:
            if self._closed:
                return False
            if not self._surface_attached:
                return True
            texture_id, self._texture_id = self._texture_id, 0
            delete_error = None
            if texture_id > 0:
                try:
                    if not bool(self._await(self._api.delete_texture(self._renderer_id, texture_id), "delete_texture")):
                        raise RuntimeError("ChatWallEngine texture deletion failed")
                except Exception as error:
                    delete_error = error
            try:
                if not bool(self._await(self._api.detach_surface(self._renderer_id), "detach_surface")):
                    raise RuntimeError("ChatWallEngine Surface detach failed")
            finally:
                self._surface_attached = False
            if delete_error is not None:
                raise delete_error
            self._log("Typed Runtime Surface detached: renderer=%d" % self._renderer_id)
            return True

    def close(self):
        with self._lock:
            if self._closed:
                return
            try:
                self.detach_surface()
            finally:
                self._closed = True
                try:
                    self._api.destroy_renderer(self._renderer_id)
                finally:
                    self._renderer_id = 0


class EngineVideoSessionClient(object):
    """Owns one lease-scoped Engine video session and its output texture reference."""

    MAX_OUTPUT_DIMENSION = MAX_VIDEO_OUTPUT_DIMENSION

    def __init__(self, runtime_api, renderer_id, path, width, height,
                 prepared, size_changed, error, frame_available, logger=None,
                 diagnostics_enabled=False, backend="mediaplayer"):
        self._api = runtime_api
        self._renderer_id = int(renderer_id)
        self._log = logger or (lambda message: None)
        self._video_engine_id = 0
        self._source_id = 0
        self.texture_id = 0
        self._closed = False
        self._backend = str(backend)
        self._diagnostics_enabled = bool(diagnostics_enabled)
        self._callbacks = (prepared, size_changed, error, frame_available)
        width, height = int(width), int(height)
        if self._renderer_id <= 0 or not path:
            raise ValueError("A renderer and private MP4 path are required")
        if (width <= 0 or height <= 0 or width > self.MAX_OUTPUT_DIMENSION
                or height > self.MAX_OUTPUT_DIMENSION):
            raise ValueError("Video output dimensions must be within the 2048 px limit")
        if self._backend == "mediacodec":
            if prepared is None or error is None or frame_available is None:
                raise ValueError("MediaCodec prepared, error and frame callbacks must be retained")
            required = (
                "create_media_codec_video_engine", "create_video_source",
                "create_media_codec_video_session_from_source",
                "video_media_codec_control", "delete_video_source",
            )
        elif self._backend == "mediaplayer":
            if any(callback is None for callback in self._callbacks):
                raise ValueError("All MediaPlayer VideoEngine callbacks must be retained")
            required = (
                "create_video_engine", "create_video_source", "create_video_session_from_source",
                "video_control", "delete_video_source",
            )
        else:
            raise ValueError("Unknown Engine video backend: " + self._backend)
        missing = [name for name in required if not callable(getattr(self._api, name, None))]
        if missing:
            raise RuntimeContractError("Typed Engine video facade is incomplete: " + ", ".join(missing))
        try:
            if self._backend == "mediacodec":
                self._video_engine_id = int(self._api.create_media_codec_video_engine(self._renderer_id))
            else:
                self._video_engine_id = int(self._api.create_video_engine(self._renderer_id))
            if self._video_engine_id <= 0:
                raise RuntimeError("Engine refused to create a video engine for this renderer")
            handles = self._await(
                self._api.create_video_source(self._renderer_id, width, height),
                "create_video_source",
            )
            if handles is None or len(handles) != 2:
                raise RuntimeError("Engine returned an invalid video source handle pair")
            self._source_id, self.texture_id = int(handles[0]), int(handles[1])
            if self._source_id <= 0 or self.texture_id <= 0:
                raise RuntimeError("Engine returned zero video source/output texture handles")
            if self._backend == "mediacodec":
                created = self._api.create_media_codec_video_session_from_source(
                    self._video_engine_id, str(path), self._source_id,
                    prepared, error, frame_available,
                )
            else:
                created = self._api.create_video_session_from_source(
                    self._video_engine_id, str(path), self._source_id,
                    prepared, size_changed, error, frame_available, 0.0,
                )
            if not bool(created):
                detail = ""
                if self._backend == "mediacodec":
                    try:
                        detail = ": " + str(self._api.video_media_codec_error(self._video_engine_id))
                    except Exception:
                        pass
                raise RuntimeError("Engine could not prepare the MP4 source using " + self._backend + detail)
            self._log("Typed Runtime video session created: backend=%s renderer=%d source=%d texture=%d size=%dx%d" % (
                self._backend, self._renderer_id, self._source_id, self.texture_id, width, height
            ))
        except Exception:
            self.close()
            raise

    @staticmethod
    def _await(value, label):
        if value is None:
            raise RuntimeError("ChatWallEngine returned no result for " + label)
        getter = getattr(value, "get", None)
        return getter() if callable(getter) else value

    @property
    def source_id(self):
        return self._source_id

    @property
    def backend(self):
        return self._backend

    @property
    def diagnostics_enabled(self):
        return not self._closed and self._diagnostics_enabled

    def diagnostic_snapshot(self):
        if not self.diagnostics_enabled:
            return None
        source_stats = self._await(
            self._api.video_source_stats(self._video_engine_id),
            "video_source_stats",
        )
        if source_stats is None:
            return None
        if self._backend == "mediacodec":
            codec_stats = self._api.video_media_codec_stats(self._video_engine_id)
            if codec_stats is None:
                return None
            return ([int(value) for value in source_stats],
                    [int(value) for value in codec_stats])
        listener_stats = self._api.video_frame_listener_stats(self._video_engine_id)
        if listener_stats is None:
            return None
        return ([int(value) for value in source_stats],
                [int(value) for value in listener_stats])

    def video_info(self):
        if self._closed or self._video_engine_id <= 0 or self._backend != "mediacodec":
            return None
        values = self._api.video_media_codec_info(self._video_engine_id)
        return [int(value) for value in values] if values is not None else None

    def video_error(self):
        if self._closed or self._video_engine_id <= 0 or self._backend != "mediacodec":
            return "MediaCodec session is unavailable"
        return str(self._api.video_media_codec_error(self._video_engine_id))

    def on_prepared(self, width, height):
        if self._closed or self._video_engine_id <= 0:
            return False
        if self._backend == "mediacodec":
            return True
        return bool(self._api.video_on_prepared(self._video_engine_id, int(width), int(height)))

    def mark_error(self):
        if self._closed or self._video_engine_id <= 0:
            return False
        if self._backend == "mediacodec":
            return True
        self._api.video_mark_error(self._video_engine_id)
        return True

    def pause(self):
        if self._closed or self._video_engine_id <= 0:
            return False
        if self._backend == "mediacodec":
            return bool(self._api.video_media_codec_control("pause", self._video_engine_id))
        self._api.video_control("pause", self._video_engine_id)
        return True

    def resume(self):
        if self._closed or self._video_engine_id <= 0:
            return False
        if self._backend == "mediacodec":
            return bool(self._api.video_media_codec_control("resume", self._video_engine_id))
        return bool(self._api.video_control("resume", self._video_engine_id))

    def close(self):
        if self._closed:
            return
        self._closed = True
        video_id, source_id = self._video_engine_id, self._source_id
        self._video_engine_id = 0
        self._source_id = 0
        self.texture_id = 0
        self._callbacks = ()
        if video_id > 0:
            try:
                if self._backend == "mediacodec":
                    self._api.video_media_codec_control("destroy", video_id)
                else:
                    self._api.video_control("destroy", video_id)
            except Exception as error:
                self._log("Video engine destroy warning: " + str(error))
        if source_id > 0:
            try:
                deleted = self._await(
                    self._api.delete_video_source(self._renderer_id, source_id),
                    "delete_video_source",
                )
                if deleted is False:
                    self._log("Video source was already released by VideoEngine teardown: source=%d" % source_id)
            except Exception as error:
                self._log("Video source cleanup warning: " + str(error))


_SurfaceTextureListenerIface = jclass("android.view.TextureView$SurfaceTextureListener")
_MediaPlayerPreparedIface = jclass("android.media.MediaPlayer$OnPreparedListener")
_MediaPlayerSizeChangedIface = jclass("android.media.MediaPlayer$OnVideoSizeChangedListener")
_MediaPlayerErrorIface = jclass("android.media.MediaPlayer$OnErrorListener")
_VideoFrameRunnableIface = jclass("java.lang.Runnable")


class _ChatWallpaperVideoPreparedCallback(dynamic_proxy(_MediaPlayerPreparedIface)):
    def __init__(self, host, token):
        super().__init__()
        self.host, self.token = host, token

    def onPrepared(self, player):
        try:
            self.host._on_video_prepared(
                self.token, int(player.getVideoWidth()), int(player.getVideoHeight())
            )
        except Exception as error:
            self.host.plugin.log_exception("MP4 prepared callback failed", error)


class _ChatWallpaperVideoSizeCallback(dynamic_proxy(_MediaPlayerSizeChangedIface)):
    def __init__(self, host, token):
        super().__init__()
        self.host, self.token = host, token

    def onVideoSizeChanged(self, player, width, height):
        self.host._on_video_size_changed(self.token, int(width), int(height))


class _ChatWallpaperVideoErrorCallback(dynamic_proxy(_MediaPlayerErrorIface)):
    def __init__(self, host, token):
        super().__init__()
        self.host, self.token = host, token

    def onError(self, player, what, extra):
        self.host._on_video_error(self.token, int(what), int(extra))
        return True


class _ChatWallpaperVideoFrameCallback(dynamic_proxy(_VideoFrameRunnableIface)):
    def __init__(self, host, token):
        super().__init__()
        self.host, self.token = host, token

    def run(self):
        self.host._on_video_frame(self.token)


class _ChatWallpaperCodecPreparedCallback(dynamic_proxy(_VideoFrameRunnableIface)):
    def __init__(self, host, token):
        super().__init__()
        self.host, self.token = host, token

    def run(self):
        self.host._on_video_codec_prepared(self.token)


class _ChatWallpaperCodecErrorCallback(dynamic_proxy(_VideoFrameRunnableIface)):
    def __init__(self, host, token):
        super().__init__()
        self.host, self.token = host, token

    def run(self):
        self.host._on_video_codec_error(self.token)


_ViewLayoutChangeListenerIface = jclass("android.view.View$OnLayoutChangeListener")


class _ChatWallpaperTextureCallback(dynamic_proxy(_SurfaceTextureListenerIface)):
    def __init__(self, host):
        super().__init__()
        self.host = host

    def onSurfaceTextureAvailable(self, surface_texture, width, height):
        self.host.on_surface_available(surface_texture, width, height)

    def onSurfaceTextureSizeChanged(self, surface_texture, width, height):
        self.host.on_surface_size_changed(surface_texture, width, height)

    def onSurfaceTextureDestroyed(self, surface_texture):
        self.host.on_surface_destroyed()
        return True

    def onSurfaceTextureUpdated(self, surface_texture):
        pass


class _ChatWallpaperLayoutCallback(dynamic_proxy(_ViewLayoutChangeListenerIface)):
    def __init__(self, host):
        super().__init__()
        self.host = host

    def onLayoutChange(self, view, left, top, right, bottom,
                       old_left, old_top, old_right, old_bottom):
        self.host.fit()


def _video_position_observation(diag, duration_ms, position_ms, playing, sample_ns):
    duration_ms = int(duration_ms)
    position_ms = int(position_ms)
    playing = int(playing)
    sample_ns = int(sample_ns)
    previous_position_ms = int(diag.get("last_player_position_ms", -1))
    previous_sample_ns = int(diag.get("last_player_position_sample_ns", 0))
    sample_gap_ms = (
        max(0, sample_ns - previous_sample_ns) / 1000000.0
        if previous_sample_ns > 0 else -1.0
    )
    position_regressed = (
        previous_position_ms >= 0 and position_ms >= 0
        and position_ms + 500 < previous_position_ms
    )
    tolerance_ms = max(500, min(1500, duration_ms // 10)) if duration_ms > 0 else 0
    loop_boundary_candidate = (
        position_regressed and duration_ms > 0
        and previous_position_ms >= duration_ms - tolerance_ms
        and position_ms <= tolerance_ms
    )
    if position_ms >= 0:
        diag["last_player_position_ms"] = position_ms
        diag["last_player_position_sample_ns"] = sample_ns
    remaining_ms = duration_ms - position_ms if duration_ms > 0 and position_ms >= 0 else -1
    return {
        "duration_ms": duration_ms,
        "position_ms": position_ms,
        "remaining_ms": remaining_ms,
        "playing": playing,
        "previous_position_ms": previous_position_ms,
        "sample_gap_ms": sample_gap_ms,
        "position_regressed": position_regressed,
        "loop_boundary_candidate": loop_boundary_candidate,
    }



def _video_engine_regression_observation(diag, source_stats, sample_ns):
    """Return the latest Engine PTS discontinuity and whether it is newly observed."""
    if source_stats is None or len(source_stats) < 18:
        return None
    count = int(source_stats[6])
    regression_realtime_ns = int(source_stats[14])
    if count <= 0 or regression_realtime_ns <= 0:
        return None
    last_logged_ns = int(diag.get("last_logged_engine_regression_realtime_ns", 0))
    is_new = regression_realtime_ns > last_logged_ns
    if is_new:
        diag["last_logged_engine_regression_realtime_ns"] = regression_realtime_ns
    last_frame_arrival_ns = int(source_stats[17])
    sample_ns = int(sample_ns)
    return {
        "count": count,
        "is_new": is_new,
        "previous_pts_ms": int(source_stats[15]) / 1000000.0,
        "next_pts_ms": int(source_stats[16]) / 1000000.0,
        "frame_gap_ms": int(source_stats[12]) / 1000000.0,
        "max_regression_gap_ms": int(source_stats[13]) / 1000000.0,
        "regression_age_ms": max(0, sample_ns - regression_realtime_ns) / 1000000.0,
        "last_frame_arrival_age_ms": (
            max(0, sample_ns - last_frame_arrival_ns) / 1000000.0
            if last_frame_arrival_ns > 0 else -1.0
        ),
    }

VIDEO_INTERNAL_TRANSITION_MS = (2000, 4000)
VIDEO_INTERNAL_TRANSITION_WINDOW_MS = 250
VIDEO_PROBE_ARM_WINDOW_MS = 800


def _video_probe_cadence(position_ms, duration_ms):
    position_ms = int(position_ms)
    duration_ms = int(duration_ms)
    if position_ms < 0:
        return 12
    if position_ms <= VIDEO_PROBE_ARM_WINDOW_MS:
        return 2
    if duration_ms > 0 and position_ms >= duration_ms - VIDEO_PROBE_ARM_WINDOW_MS:
        return 2
    if any(abs(position_ms - target) <= VIDEO_PROBE_ARM_WINDOW_MS
           for target in VIDEO_INTERNAL_TRANSITION_MS):
        return 2
    return 12


def _video_internal_transition_probe(position_ms):
    position_ms = int(position_ms)
    if position_ms < 0:
        return None
    for index, target in enumerate(VIDEO_INTERNAL_TRANSITION_MS, 1):
        delta_ms = position_ms - target
        if abs(delta_ms) <= VIDEO_INTERNAL_TRANSITION_WINDOW_MS:
            return ("internal_cycle_%d" % index, delta_ms)
    return None


def _new_video_diagnostic_state():
    return {
        "callbacks": 0, "coalesced": 0, "last_callback_ns": 0,
        "last_callback_gap_ns": 0, "max_callback_gap_ns": 0,
        "last_present_ns": 0, "last_present_gap_ns": 0, "max_present_gap_ns": 0,
        "last_callback_to_present_ns": 0, "total_callback_to_present_ns": 0,
        "max_callback_to_present_ns": 0, "last_worker_start_delay_ns": 0,
        "total_worker_start_delay_ns": 0, "max_worker_start_delay_ns": 0,
        "last_render_lock_wait_ns": 0, "total_render_lock_wait_ns": 0,
        "max_render_lock_wait_ns": 0, "last_present_call_ns": 0,
        "total_present_call_ns": 0, "max_present_call_ns": 0,
        "last_logged_engine_regression_realtime_ns": 0,
        "stats_pending": False, "stats_samples": 0, "timestamp_regressions": 0,
        "catalog_duration_ms": -1, "last_player_position_ms": -1,
        "last_player_position_sample_ns": 0, "player_position_regressions": 0,
    }


class ChatWallpaperSurfaceHost(object):
    """TextureView host only; renderer, EGL/GLES and GPU resources remain Engine-owned."""

    def __init__(self, plugin, fragment, dialog_id, asset_id):
        self.plugin = plugin
        self.fragment = fragment
        self.dialog_id = int(dialog_id)
        self.fragment_key = plugin._fragment_key(fragment)
        self.asset_id = str(asset_id)
        self.root = self.parent = self.anchor = None
        self.box = self.view = self.texture_callback = self.layout_callback = None
        self.surface = None
        self.renderer = None
        self.renderer_generation = -1
        self.generation = 0
        self.asset_generation = 0
        self.closed = False
        self._visible = True
        self._lock = threading.RLock()
        self._render_lock = threading.Lock()
        self.video_session = None
        self.video_asset_id = None
        self.video_token = None
        self._video_frame_pending = False
        self._video_codec_prepared_pending = None
        self._video_codec_error_pending = None
        self._video_present_count = 0
        self._video_diag = _new_video_diagnostic_state()

    def attach(self):
        if self.closed or self.box is not None:
            return
        root = self.fragment.getFragmentView()
        if root is None:
            raise RuntimeError("ChatActivityFragmentView is not available")
        anchor = self.plugin._find_background_anchor(root)
        if anchor is None:
            raise RuntimeError("Telegram BackgroundView anchor was not found")
        parent = anchor.getParent()
        if parent is None:
            raise RuntimeError("Telegram BackgroundView has no parent ViewGroup")

        FrameLayout = jclass("android.widget.FrameLayout")
        FrameLP = jclass("android.widget.FrameLayout$LayoutParams")
        ViewGroupLP = jclass("android.view.ViewGroup$LayoutParams")
        TextureView = jclass("android.view.TextureView")
        box = FrameLayout(root.getContext())
        box.setBackgroundColor(jclass("android.graphics.Color").BLACK)
        box.setAlpha(0.0)
        view = TextureView(root.getContext())
        view.setOpaque(True)
        view.setFocusable(False)
        view.setFocusableInTouchMode(False)
        view.setClickable(False)
        callback = _ChatWallpaperTextureCallback(self)
        view.setSurfaceTextureListener(callback)
        box.addView(view, FrameLP(-1, -1))

        index = int(parent.indexOfChild(anchor))
        if index < 0:
            raise RuntimeError("Telegram BackgroundView is no longer attached")
        parent.addView(box, index + 1, ViewGroupLP(-1, -1))
        layout_callback = _ChatWallpaperLayoutCallback(self)
        anchor.addOnLayoutChangeListener(layout_callback)
        box.addOnLayoutChangeListener(layout_callback)
        self.root, self.parent, self.anchor = root, parent, anchor
        self.box, self.view = box, view
        self.texture_callback, self.layout_callback = callback, layout_callback
        self.fit()
        self.plugin.log("GPU chat host inserted: dialog=%d anchor=%s index=%d" % (
            self.dialog_id, str(anchor.getClass().getName()), index
        ))
        try:
            if bool(view.isAvailable()):
                texture = view.getSurfaceTexture()
                if texture is not None:
                    self.on_surface_available(texture, int(view.getWidth()), int(view.getHeight()))
        except Exception as error:
            self.plugin.log("GPU TextureView initial availability check: " + str(error))

    def fit(self):
        box, anchor, parent = self.box, self.anchor, self.parent
        if box is None or anchor is None or parent is None or self.closed:
            return
        try:
            if anchor.getParent() is not parent:
                return
            width, height = int(anchor.getWidth()), int(anchor.getHeight())
            if width <= 0 or height <= 0:
                return
            lp = box.getLayoutParams()
            if lp is not None and (int(lp.width) != width or int(lp.height) != height):
                lp.width, lp.height = width, height
                box.setLayoutParams(lp)
            box.setTranslationX(float(anchor.getX()) - float(box.getLeft()))
            box.setTranslationY(float(anchor.getY()) - float(box.getTop()))
            box.setScaleX(float(anchor.getScaleX()))
            box.setScaleY(float(anchor.getScaleY()))
            box.setRotation(float(anchor.getRotation()))
            box.setPivotX(float(anchor.getPivotX()))
            box.setPivotY(float(anchor.getPivotY()))
        except Exception as error:
            self.plugin.log("GPU chat host fit failed: " + str(error))

    def set_visible(self, visible):
        """Hide/show the Android wrapper without detaching its Surface or Engine renderer."""
        with self._lock:
            if self.closed:
                return
            self._visible = bool(visible)
            box = self.box
            video_session = self.video_session
        if video_session is not None:
            try:
                if visible:
                    video_session.resume()
                else:
                    video_session.pause()
            except Exception as error:
                self.plugin.log("Video wallpaper visibility transition failed: " + str(error))
        if box is None:
            return

        def apply_visibility():
            with self._lock:
                if self.closed or self.box is not box:
                    return
                current_visible = self._visible
            try:
                box.setAlpha(1.0 if current_visible else 0.0)
            except Exception as error:
                self.plugin.log("GPU chat host visibility update failed: " + str(error))

        run_on_ui_thread(apply_visibility)

    def _spawn(self, name, target, *args):
        worker = threading.Thread(target=target, args=args, name=name)
        worker.daemon = True
        worker.start()

    def on_surface_available(self, surface_texture, width, height):
        try:
            surface_texture.setDefaultBufferSize(max(1, int(width)), max(1, int(height)))
            surface = jclass("android.view.Surface")(surface_texture)
            with self._lock:
                if self.closed:
                    surface.release()
                    return
                self.generation += 1
                generation = self.generation
                self.surface = surface
                asset_generation = self.asset_generation
            self.plugin.log("GPU Surface available: dialog=%d size=%dx%d generation=%d" % (
                self.dialog_id, int(width), int(height), generation
            ))
            self._spawn("ChatWallpaperGPUAttach", self._attach_worker,
                        generation, asset_generation, surface)
        except Exception as error:
            self.plugin.log_exception("GPU Surface creation failed", error)

    def on_surface_size_changed(self, surface_texture, width, height):
        try:
            surface_texture.setDefaultBufferSize(max(1, int(width)), max(1, int(height)))
        except Exception as error:
            self.plugin.log("GPU Surface buffer resize failed: " + str(error))
        with self._lock:
            if self.closed:
                return
            generation, asset_generation = self.generation, self.asset_generation
        self._spawn("ChatWallpaperGPURedraw", self._refresh_worker,
                    generation, asset_generation)

    def on_surface_destroyed(self):
        with self._lock:
            if self.closed:
                return
            old_generation = self.generation
            old_surface = self.surface
            self.surface = None
            self.generation += 1
            next_generation = self.generation
        self.plugin.log("GPU Surface destroyed: dialog=%d generation=%d" % (
            self.dialog_id, next_generation
        ))
        self._spawn("ChatWallpaperGPUDetach", self._cleanup_worker,
                    old_generation, old_surface, False)

    def set_asset(self, asset_id):
        with self._lock:
            if self.closed:
                return
            self.asset_id = str(asset_id)
            self.asset_generation += 1
            generation, asset_generation = self.generation, self.asset_generation
        self._spawn("ChatWallpaperGPURefresh", self._refresh_worker,
                    generation, asset_generation)

    def _is_current(self, generation, asset_generation):
        with self._lock:
            return (not self.closed and self.generation == generation
                    and self.asset_generation == asset_generation)

    def _wait_for_bitmap(self, generation, asset_generation):
        for _ in range(200):
            if not self._is_current(generation, asset_generation):
                return None
            client = self.plugin.asset_client
            if client is None:
                return None
            state = client.state(self.dialog_id)
            if state == 3:
                bitmap = client.get(self.dialog_id)
                if bitmap is not None:
                    return bitmap
            elif state == 4:
                raise RuntimeError("Engine Asset Cache decode failed: " + str(client.failure(self.dialog_id)))
            elif state == 0:
                raise RuntimeError("Engine Asset Cache binding disappeared before GPU upload")
            time.sleep(0.1)
        raise RuntimeError("Timed out waiting for Engine Asset Cache Bitmap preparation")

    def _attach_worker(self, generation, asset_generation, surface):
        with self._render_lock:
            if not self._is_current(generation, asset_generation):
                try:
                    surface.release()
                except Exception:
                    pass
                return
            with self._lock:
                renderer = self.renderer
                renderer_generation = self.renderer_generation
            if renderer is not None and renderer_generation != generation:
                self._close_video_session_locked()
                try:
                    renderer.close()
                except Exception as error:
                    self.plugin.log("GPU stale renderer cleanup failed: " + str(error))
                with self._lock:
                    if self.renderer is renderer:
                        self.renderer = None
                        self.renderer_generation = -1
                renderer = None
            if renderer is None:
                try:
                    runtime = self.plugin.engine_runtime
                    if runtime is None:
                        raise RuntimeError("ChatWallEngine Runtime API is unavailable")
                    renderer = EngineNativeRendererClient(runtime.api, self.plugin.log)
                    renderer.attach_surface(surface)
                    if not self._is_current(generation, asset_generation):
                        renderer.close()
                        surface.release()
                        return
                    with self._lock:
                        self.renderer = renderer
                        self.renderer_generation = generation
                except Exception as error:
                    self.plugin.log_exception("GPU renderer attach failed", error)
                    try:
                        if renderer is not None:
                            renderer.close()
                    except Exception:
                        pass
                    try:
                        surface.release()
                    except Exception:
                        pass
                    return
            self._present_locked(renderer, generation, asset_generation)

    def _refresh_worker(self, generation, asset_generation):
        with self._render_lock:
            if not self._is_current(generation, asset_generation):
                return
            with self._lock:
                renderer = self.renderer
                renderer_generation = self.renderer_generation
            if renderer is None or renderer_generation != generation:
                return
            self._present_locked(renderer, generation, asset_generation)

    def _present_locked(self, renderer, generation, asset_generation):
        try:
            source = self.plugin.source_catalog.get(self.asset_id) if self.plugin.source_catalog is not None else None
            if source is None:
                raise RuntimeError("Assigned media source disappeared from catalog")
            if source.get("kind") == "video":
                self._present_video_locked(renderer, source, generation, asset_generation)
                return
            self._close_video_session_locked()
            bitmap = self._wait_for_bitmap(generation, asset_generation)
            if bitmap is None or not self._is_current(generation, asset_generation):
                return
            renderer.present_bitmap(bitmap)
            self.plugin.log("GPU wallpaper frame presented: dialog=%d bitmap=%dx%d generation=%d" % (
                self.dialog_id, int(bitmap.getWidth()), int(bitmap.getHeight()), generation
            ))
            box = self.box
            if box is not None:
                def reveal_presented_frame():
                    if not self._is_current(generation, asset_generation):
                        return
                    with self._lock:
                        current_visible = self._visible
                        current_box = self.box
                    if current_box is box:
                        box.setAlpha(1.0 if current_visible else 0.0)
                run_on_ui_thread(reveal_presented_frame)
        except Exception as error:
            self.plugin.log_exception("GPU wallpaper presentation failed", error)

    def _close_video_session_locked(self):
        with self._lock:
            session = self.video_session
            self.video_session = None
            self.video_asset_id = None
            self.video_token = None
            self._video_frame_pending = False
            self._video_codec_prepared_pending = None
            self._video_codec_error_pending = None
        if session is not None:
            session.close()

    def _present_video_locked(self, renderer, source, generation, asset_generation):
        source_id = str(source.get("source_id", ""))
        token = (int(generation), int(asset_generation), source_id)
        if self.video_session is not None and self.video_token == token:
            return
        self._close_video_session_locked()
        runtime = self.plugin.engine_runtime
        if runtime is None:
            raise RuntimeError("ChatWallEngine Runtime API is unavailable for MP4 playback")
        runtime.require_video_bridge()
        source_path = self.plugin._absolute_source_path(source["relative_path"])
        if not os.path.isfile(source_path):
            raise RuntimeError("Imported MP4 file is missing: " + source_id)

        session = None
        if runtime.media_codec_video_available:
            codec_callbacks = (
                _ChatWallpaperCodecPreparedCallback(self, token),
                _ChatWallpaperCodecErrorCallback(self, token),
                _ChatWallpaperVideoFrameCallback(self, token),
            )
            try:
                session = EngineVideoSessionClient(
                    runtime.api, renderer.renderer_id, source_path,
                    int(source["output_width"]), int(source["output_height"]),
                    codec_callbacks[0], None, codec_callbacks[1], codec_callbacks[2],
                    logger=self.plugin.log,
                    diagnostics_enabled=runtime.media_codec_video_diagnostics_available,
                    backend="mediacodec",
                )
            except Exception as error:
                self.plugin.log("MediaCodec backend setup failed; falling back to MediaPlayer: " + str(error))

        if session is None:
            callbacks = (
                _ChatWallpaperVideoPreparedCallback(self, token),
                _ChatWallpaperVideoSizeCallback(self, token),
                _ChatWallpaperVideoErrorCallback(self, token),
                _ChatWallpaperVideoFrameCallback(self, token),
            )
            session = EngineVideoSessionClient(
                runtime.api, renderer.renderer_id, source_path,
                int(source["output_width"]), int(source["output_height"]),
                callbacks[0], callbacks[1], callbacks[2], callbacks[3],
                logger=self.plugin.log,
                diagnostics_enabled=runtime.video_diagnostics_available,
                backend="mediaplayer",
            )

        if not self._is_current(generation, asset_generation):
            session.close()
            return
        with self._lock:
            self.video_session = session
            self.video_asset_id = source_id
            self.video_token = token
            self._video_present_count = 0
            self._video_diag = _new_video_diagnostic_state()
            self._video_diag["catalog_duration_ms"] = int(source.get("duration_ms", -1))
            visible = self._visible
            prepared_pending = self._video_codec_prepared_pending == token
            error_pending = self._video_codec_error_pending == token
            self._video_codec_prepared_pending = None
            self._video_codec_error_pending = None
        if prepared_pending:
            self._on_video_codec_prepared(token)
        if error_pending:
            self._on_video_codec_error(token)
        if not visible:
            session.pause()
        self.plugin.log("MP4 wallpaper preparation submitted: backend=%s dialog=%d source=%s duration_ms=%d output=%dx%d generation=%d" % (
            session.backend, self.dialog_id, source_id, int(source["duration_ms"]),
            int(source["output_width"]), int(source["output_height"]), generation,
        ))

    def _video_callback_is_current(self, token):
        if token is None or len(token) != 3:
            return False
        return self._is_current(token[0], token[1]) and self.asset_id == token[2]

    def _on_video_prepared(self, token, width, height):
        if not self._video_callback_is_current(token):
            return
        with self._lock:
            session = self.video_session
        if session is None:
            return
        try:
            if not session.on_prepared(width, height):
                raise RuntimeError("Engine VideoEngine rejected prepared MP4 callback")
            self.plugin.log("MP4 wallpaper prepared: dialog=%d decoded=%dx%d" % (
                self.dialog_id, width, height
            ))
        except Exception as error:
            self.plugin.log_exception("MP4 prepared handoff failed", error)

    def _on_video_codec_prepared(self, token):
        if not self._video_callback_is_current(token):
            return
        with self._lock:
            session = self.video_session
            if session is None:
                self._video_codec_prepared_pending = token
                return
        if session.backend != "mediacodec":
            return
        try:
            info = session.video_info()
            if info is None or len(info) < 2 or info[0] <= 0 or info[1] <= 0:
                raise RuntimeError("MediaCodec returned invalid decoded dimensions")
            self.plugin.log("MP4 MediaCodec wallpaper prepared: dialog=%d decoded=%dx%d" % (
                self.dialog_id, info[0], info[1]
            ))
        except Exception as error:
            self.plugin.log_exception("MediaCodec prepared callback failed", error)

    def _on_video_codec_error(self, token):
        if not self._video_callback_is_current(token):
            return
        with self._lock:
            session = self.video_session
            if session is None:
                self._video_codec_error_pending = token
                return
        detail = session.video_error()
        self.plugin.log("MP4 MediaCodec wallpaper playback error: dialog=%d error=%s" % (
            self.dialog_id, detail
        ))

    def _on_video_size_changed(self, token, width, height):
        if self._video_callback_is_current(token):
            self.plugin.log("MP4 decoded video size changed: dialog=%d size=%dx%d" % (
                self.dialog_id, width, height
            ))

    def _on_video_error(self, token, what, extra):
        if not self._video_callback_is_current(token):
            return
        with self._lock:
            session = self.video_session
        if session is not None:
            try:
                session.mark_error()
            except Exception as error:
                self.plugin.log("MP4 VideoEngine error handoff failed: " + str(error))
        self.plugin.log("MP4 wallpaper playback error: dialog=%d what=%d extra=%d" % (
            self.dialog_id, what, extra
        ))

    def _on_video_frame(self, token):
        if not self._video_callback_is_current(token):
            return
        callback_ns = time.monotonic_ns()
        with self._lock:
            diag = self._video_diag
            diag["callbacks"] += 1
            if diag["last_callback_ns"]:
                callback_gap_ns = max(0, callback_ns - diag["last_callback_ns"])
                diag["last_callback_gap_ns"] = callback_gap_ns
                diag["max_callback_gap_ns"] = max(
                    diag["max_callback_gap_ns"], callback_gap_ns
                )
            diag["last_callback_ns"] = callback_ns
            if self._video_frame_pending:
                diag["coalesced"] += 1
                return
            self._video_frame_pending = True
            callback_seq = diag["callbacks"]
        self._spawn("ChatWallpaperVideoPresent", self._present_video_frame_worker,
                    token, callback_ns, callback_seq)

    def _present_video_frame_worker(self, token, callback_ns, callback_seq):
        worker_start_ns = time.monotonic_ns()
        try:
            with self._render_lock:
                lock_acquired_ns = time.monotonic_ns()
                if not self._video_callback_is_current(token):
                    return
                with self._lock:
                    renderer = self.renderer
                    session = self.video_session
                if renderer is None or session is None:
                    return
                present_start_ns = time.monotonic_ns()
                renderer.present_texture(session.texture_id)
                present_end_ns = time.monotonic_ns()
                with self._lock:
                    self._video_present_count += 1
                    count = self._video_present_count
                    diag = self._video_diag
                    callback_to_present_ns = max(0, present_end_ns - callback_ns)
                    worker_start_delay_ns = max(0, worker_start_ns - callback_ns)
                    render_lock_wait_ns = max(0, lock_acquired_ns - worker_start_ns)
                    present_call_ns = max(0, present_end_ns - present_start_ns)
                    if diag["last_present_ns"]:
                        present_gap_ns = max(0, present_end_ns - diag["last_present_ns"])
                        diag["last_present_gap_ns"] = present_gap_ns
                        diag["max_present_gap_ns"] = max(
                            diag["max_present_gap_ns"], present_gap_ns
                        )
                    diag["last_present_ns"] = present_end_ns
                    diag["last_callback_to_present_ns"] = callback_to_present_ns
                    diag["last_worker_start_delay_ns"] = worker_start_delay_ns
                    diag["last_render_lock_wait_ns"] = render_lock_wait_ns
                    diag["last_present_call_ns"] = present_call_ns
                    diag["total_callback_to_present_ns"] += callback_to_present_ns
                    diag["max_callback_to_present_ns"] = max(
                        diag["max_callback_to_present_ns"], callback_to_present_ns
                    )
                    diag["total_worker_start_delay_ns"] += worker_start_delay_ns
                    diag["max_worker_start_delay_ns"] = max(
                        diag["max_worker_start_delay_ns"], worker_start_delay_ns
                    )
                    diag["total_render_lock_wait_ns"] += render_lock_wait_ns
                    diag["max_render_lock_wait_ns"] = max(
                        diag["max_render_lock_wait_ns"], render_lock_wait_ns
                    )
                    diag["total_present_call_ns"] += present_call_ns
                    diag["max_present_call_ns"] = max(
                        diag["max_present_call_ns"], present_call_ns
                    )
                    probe_cadence = _video_probe_cadence(
                        diag.get("last_player_position_ms", -1),
                        diag.get("catalog_duration_ms", -1),
                    )
                    sample_stats = (
                        count % probe_cadence == 0 and session.diagnostics_enabled
                        and not diag["stats_pending"]
                    )
                    if sample_stats:
                        diag["stats_pending"] = True
                    avg_callback_to_present_ms = (
                        diag["total_callback_to_present_ns"] / max(1, count) / 1000000.0
                    )
                    max_callback_gap_ms = diag["max_callback_gap_ns"] / 1000000.0
                    max_present_gap_ms = diag["max_present_gap_ns"] / 1000000.0
                    max_worker_start_ms = diag["max_worker_start_delay_ns"] / 1000000.0
                    max_render_lock_wait_ms = diag["max_render_lock_wait_ns"] / 1000000.0
                    max_present_call_ms = diag["max_present_call_ns"] / 1000000.0
                    max_callback_to_present_ms = diag["max_callback_to_present_ns"] / 1000000.0
                    coalesced = diag["coalesced"]
                    callbacks = diag["callbacks"]
                if count == 1 or count % 120 == 0:
                    self.plugin.log(
                        "MP4 consumer frame timing: dialog=%d source=%s presentations=%d callbacks=%d "
                        "coalesced=%d callback_gap_max_ms=%.2f present_gap_max_ms=%.2f "
                        "callback_to_present_avg_ms=%.2f callback_to_present_max_ms=%.2f "
                        "worker_start_max_ms=%.2f render_lock_wait_max_ms=%.2f present_call_max_ms=%.2f" % (
                            self.dialog_id, token[2], count, callbacks, coalesced,
                            max_callback_gap_ms, max_present_gap_ms, avg_callback_to_present_ms,
                            max_callback_to_present_ms, max_worker_start_ms,
                            max_render_lock_wait_ms, max_present_call_ms,
                        )
                    )
                if sample_stats:
                    self._spawn("ChatWallpaperVideoStats", self._video_stats_worker,
                                token, callback_seq)
                box = self.box
                if box is not None and count == 1:
                    def reveal_video_frame():
                        if not self._video_callback_is_current(token):
                            return
                        with self._lock:
                            current_visible = self._visible
                            current_box = self.box
                        if current_box is box:
                            box.setAlpha(1.0 if current_visible else 0.0)
                    run_on_ui_thread(reveal_video_frame)
        except Exception as error:
            self.plugin.log_exception("MP4 wallpaper frame presentation failed", error)
        finally:
            with self._lock:
                self._video_frame_pending = False

    def _video_stats_worker(self, token, callback_seq):
        try:
            if not self._video_callback_is_current(token):
                return
            with self._lock:
                session = self.video_session
            if session is None or not session.diagnostics_enabled:
                return
            snapshot = session.diagnostic_snapshot()
            if snapshot is None:
                return
            source_stats, listener_stats = snapshot
            if session.backend == "mediacodec":
                if len(source_stats) < 18 or len(listener_stats) < 16:
                    self.plugin.log(
                        "MP4 MediaCodec diagnostics unavailable: dialog=%d source_stats=%d codec_stats=%d" % (
                            self.dialog_id, len(source_stats), len(listener_stats)
                        )
                    )
                    return
                with self._lock:
                    diag = self._video_diag
                    diag["stats_samples"] += 1
                    sample_number = diag["stats_samples"]
                if sample_number == 1 or sample_number % 4 == 0:
                    self.plugin.log(
                        "MP4 MediaCodec decoder stats: dialog=%d source=%s state=%d active=%d "
                        "decoded=%dx%d loops=%d input_samples=%d output_frames=%d pts_regressions=%d "
                        "max_output_gap_ms=%.3f max_loop_gap_ms=%.3f engine_notifications=%d "
                        "engine_updates=%d engine_conversions=%d frame_pump_failures=%d pauses=%d" % (
                            self.dialog_id, token[2], listener_stats[0], listener_stats[1],
                            listener_stats[3], listener_stats[4], listener_stats[6],
                            listener_stats[7], listener_stats[8], listener_stats[9],
                            listener_stats[10] / 1000000.0, listener_stats[11] / 1000000.0,
                            source_stats[0], source_stats[1], source_stats[10],
                            listener_stats[14], listener_stats[15],
                        )
                    )
                return
            if len(source_stats) < 18 or len(listener_stats) < 29:
                self.plugin.log(
                    "MP4 Engine diagnostics unavailable: dialog=%d source_stats=%d listener_stats=%d" % (
                        self.dialog_id, len(source_stats), len(listener_stats)
                    )
                )
                return
            regressions = source_stats[6]
            sample_time_ns = time.monotonic_ns()
            with self._lock:
                diag = self._video_diag
                regression = _video_engine_regression_observation(
                    diag, source_stats, sample_time_ns
                )
                diag["timestamp_regressions"] = regressions
                diag["stats_samples"] += 1
                sample_number = diag["stats_samples"]
                presentations = self._video_present_count
                coalesced = diag["coalesced"]
                callbacks = diag["callbacks"]
                callback_gap_ms = diag["last_callback_gap_ns"] / 1000000.0
                present_gap_ms = diag["last_present_gap_ns"] / 1000000.0
                callback_to_present_ms = diag["last_callback_to_present_ns"] / 1000000.0
                worker_start_delay_ms = diag["last_worker_start_delay_ns"] / 1000000.0
                render_lock_wait_ms = diag["last_render_lock_wait_ns"] / 1000000.0
                present_call_ms = diag["last_present_call_ns"] / 1000000.0
                catalog_duration_ms = int(diag.get("catalog_duration_ms", -1))
                position = _video_position_observation(
                    diag, listener_stats[26], listener_stats[27], listener_stats[28], sample_time_ns
                )
                if position["position_regressed"]:
                    diag["player_position_regressions"] += 1
                position_regressions = diag["player_position_regressions"]
            internal_probe = _video_internal_transition_probe(position["position_ms"])
            if internal_probe is not None:
                self.plugin.log(
                    "MP4 source-internal transition probe: dialog=%d source=%s phase=%s "
                    "sample_monotonic_ns=%d player_position_ms=%d target_delta_ms=%d "
                    "player_duration_ms=%d surface_pts_ms=%.3f surface_frame_interval_ms=%.3f "
                    "engine_notifications=%d engine_updates=%d engine_conversions=%d "
                    "listener_callbacks=%d callback_gap_ms=%.3f present_gap_ms=%.3f "
                    "callback_to_present_ms=%.3f worker_start_ms=%.3f "
                    "render_lock_wait_ms=%.3f present_call_ms=%.3f" % (
                        self.dialog_id, token[2], internal_probe[0], sample_time_ns,
                        position["position_ms"], internal_probe[1], position["duration_ms"],
                        source_stats[8] / 1000000.0, source_stats[11] / 1000000.0,
                        source_stats[0], source_stats[1], source_stats[10],
                        listener_stats[0], callback_gap_ms, present_gap_ms,
                        callback_to_present_ms, worker_start_delay_ms,
                        render_lock_wait_ms, present_call_ms,
                    )
                )
            if (position["duration_ms"] > 0
                    and (position["position_ms"] <= 250
                         or position["position_ms"] >= position["duration_ms"] - 250)):
                loop_phase = ("after_wrap" if position["position_ms"] <= 250
                              else "before_wrap")
                self.plugin.log(
                    "MP4 media-loop edge probe: dialog=%d source=%s phase=%s "
                    "sample_monotonic_ns=%d player_position_ms=%d player_duration_ms=%d "
                    "surface_pts_ms=%.3f surface_frame_interval_ms=%.3f "
                    "engine_notifications=%d engine_updates=%d engine_conversions=%d "
                    "listener_callbacks=%d callback_gap_ms=%.3f present_gap_ms=%.3f "
                    "callback_to_present_ms=%.3f worker_start_ms=%.3f "
                    "render_lock_wait_ms=%.3f present_call_ms=%.3f" % (
                        self.dialog_id, token[2], loop_phase, sample_time_ns,
                        position["position_ms"], position["duration_ms"],
                        source_stats[8] / 1000000.0, source_stats[11] / 1000000.0,
                        source_stats[0], source_stats[1], source_stats[10],
                        listener_stats[0], callback_gap_ms, present_gap_ms,
                        callback_to_present_ms, worker_start_delay_ms,
                        render_lock_wait_ms, present_call_ms,
                    )
                )
            if position["loop_boundary_candidate"]:
                self.plugin.log(
                    "MP4 MediaPlayer loop boundary candidate: dialog=%d source=%s "
                    "catalog_duration_ms=%d player_duration_ms=%d previous_position_ms=%d "
                    "position_ms=%d remaining_before_ms=%d remaining_after_ms=%d "
                    "sample_gap_ms=%.3f player_playing=%d timestamp_regressions=%d "
                    "previous_pts_ms=%.3f next_pts_ms=%.3f frame_gap_ms=%.3f "
                    "regression_age_ms=%.3f last_frame_arrival_age_ms=%.3f "
                    "callback_gap_ms=%.3f present_gap_ms=%.3f callback_to_present_ms=%.3f "
                    "worker_start_ms=%.3f render_lock_wait_ms=%.3f present_call_ms=%.3f" % (
                        self.dialog_id, token[2], catalog_duration_ms,
                        position["duration_ms"], position["previous_position_ms"],
                        position["position_ms"],
                        max(-1, position["duration_ms"] - position["previous_position_ms"]),
                        position["remaining_ms"], position["sample_gap_ms"],
                        position["playing"], regressions,
                        regression["previous_pts_ms"] if regression else -1.0,
                        regression["next_pts_ms"] if regression else -1.0,
                        regression["frame_gap_ms"] if regression else -1.0,
                        regression["regression_age_ms"] if regression else -1.0,
                        regression["last_frame_arrival_age_ms"] if regression else -1.0,
                        callback_gap_ms, present_gap_ms, callback_to_present_ms,
                        worker_start_delay_ms, render_lock_wait_ms, present_call_ms,
                    )
                )
            elif position["position_regressed"]:
                self.plugin.log(
                    "MP4 MediaPlayer position regression: dialog=%d source=%s "
                    "catalog_duration_ms=%d player_duration_ms=%d previous_position_ms=%d "
                    "position_ms=%d sample_gap_ms=%.3f player_playing=%d count=%d" % (
                        self.dialog_id, token[2], catalog_duration_ms,
                        position["duration_ms"], position["previous_position_ms"],
                        position["position_ms"], position["sample_gap_ms"],
                        position["playing"], position_regressions,
                    )
                )
            if regression is not None and regression["is_new"]:
                self.plugin.log(
                    "MP4 Engine timestamp regression: dialog=%d source=%s count=%d "
                    "previous_pts_ms=%.3f next_pts_ms=%.3f frame_gap_ms=%.3f "
                    "max_regression_gap_ms=%.3f regression_age_ms=%.3f "
                    "last_frame_arrival_age_ms=%.3f engine_notifications=%d engine_updates=%d "
                    "engine_conversions=%d consumer_callbacks=%d consumer_coalesced=%d "
                    "consumer_presentations=%d callback_seq=%d listener_callbacks=%d "
                    "listener_dispatch_failures=%d player_duration_ms=%d position_ms=%d "
                    "remaining_ms=%d catalog_duration_ms=%d callback_gap_ms=%.3f "
                    "present_gap_ms=%.3f callback_to_present_ms=%.3f worker_start_ms=%.3f "
                    "render_lock_wait_ms=%.3f present_call_ms=%.3f" % (
                        self.dialog_id, token[2], regression["count"],
                        regression["previous_pts_ms"], regression["next_pts_ms"],
                        regression["frame_gap_ms"], regression["max_regression_gap_ms"],
                        regression["regression_age_ms"], regression["last_frame_arrival_age_ms"],
                        source_stats[0], source_stats[1], source_stats[10],
                        callbacks, coalesced, presentations, callback_seq,
                        listener_stats[0], listener_stats[8],
                        position["duration_ms"], position["position_ms"],
                        position["remaining_ms"], catalog_duration_ms,
                        callback_gap_ms, present_gap_ms, callback_to_present_ms,
                        worker_start_delay_ms, render_lock_wait_ms, present_call_ms,
                    )
                )
            elif sample_number == 1 or sample_number % 4 == 0:
                self.plugin.log(
                    "MP4 Engine pipeline sample: dialog=%d source=%s samples=%d "
                    "notifications=%d updates=%d update_failures=%d coalesced=%d "
                    "distinct_timestamps=%d duplicate_timestamps=%d timestamp_regressions=%d "
                    "last_frame_interval_ms=%.3f listener_callbacks=%d listener_dispatch_failures=%d "
                    "catalog_duration_ms=%d player_duration_ms=%d position_ms=%d remaining_ms=%d "
                    "player_playing=%d position_regressions=%d" % (
                        self.dialog_id, token[2], sample_number,
                        source_stats[0], source_stats[1], source_stats[2], source_stats[3],
                        source_stats[4], source_stats[5], source_stats[6],
                        source_stats[11] / 1000000.0, listener_stats[0], listener_stats[8],
                        catalog_duration_ms, position["duration_ms"], position["position_ms"],
                        position["remaining_ms"], position["playing"], position_regressions,
                    )
                )
        except Exception as error:
            self.plugin.log_exception("MP4 video diagnostics sampling failed", error)
        finally:
            with self._lock:
                if self.video_token == token:
                    self._video_diag["stats_pending"] = False

    def _cleanup_worker(self, renderer_generation, surface, force):
        with self._render_lock:
            with self._lock:
                renderer = self.renderer
                should_close = renderer is not None and (
                    force or self.renderer_generation == renderer_generation
                )
                if should_close:
                    self.renderer = None
                    self.renderer_generation = -1
            if should_close:
                self._close_video_session_locked()
                try:
                    renderer.close()
                except Exception as error:
                    self.plugin.log("GPU renderer cleanup failed: " + str(error))
            if surface is not None:
                try:
                    surface.release()
                except Exception:
                    pass

    def close(self):
        with self._lock:
            if self.closed:
                return
            self.closed = True
            old_generation = self.generation
            old_surface = self.surface
            self.surface = None
            self.generation += 1
        try:
            if self.view is not None and self.texture_callback is not None:
                self.view.setSurfaceTextureListener(None)
            if self.anchor is not None and self.layout_callback is not None:
                self.anchor.removeOnLayoutChangeListener(self.layout_callback)
            if self.box is not None and self.layout_callback is not None:
                self.box.removeOnLayoutChangeListener(self.layout_callback)
        except Exception as error:
            self.plugin.log("GPU chat host listener cleanup: " + str(error))
        box = self.box
        if box is not None:
            def remove_view():
                try:
                    parent = box.getParent()
                    if parent is not None:
                        parent.removeView(box)
                except Exception as error:
                    self.plugin.log("GPU chat host view removal failed: " + str(error))
            run_on_ui_thread(remove_view)
        self._spawn("ChatWallpaperGPUClose", self._cleanup_worker,
                    old_generation, old_surface, True)
        self.plugin.log("GPU chat host closed: dialog=%d" % self.dialog_id)


class ChatLiveWallpapersNextPlugin(BasePlugin):
    """Consumer foundation. It never loads, shuts down or owns the Engine."""

    def __init__(self):
        super().__init__()
        self.ctx = None
        self.engine_runtime = None
        self.engine_status = "Engine ещё не проверен"
        self.log_buffer = DiagnosticLogBuffer(500)
        self.chat_registry = ChatSessionRegistry()
        self.assignment_store = None
        self.asset_client = None
        self.source_catalog = None
        self._surface_hosts = {}
        self._fullscreen_video_active = False
        self._round_diag_handler = None
        self._round_diag_callback = None
        self._round_diag_last_signature = None
        self._round_diag_poll_count = 0
        self._round_layer_methods = None
        self._round_layer_moves = {}
        self._round_layer_last_attempt = {}
        self._source_picker_callback = None
        self._pending_assignment_target = None
        self._pending_media_kind = "image"
        self._last_picker_result_signature = None
        self._last_picker_result_time = None
        self._chat_menu_item = None
        self._chat_menu_registered = False
        self._picker_hooked_classes = set()
        self._picker_hooks = []
        self._import_generation = 0
        self._import_lock = threading.RLock()
        self._hooks = []
        self._hook_status = {}
        self._bubble_hooks = []
        self._bubble_hook_status = False
        self._bubble_factory_hooks = []
        self._bubble_factory_hook_status = False
        self._bubble_factory_calls = 0
        self._bubble_factory_replacements = 0
        self._bubble_factory_created = 0
        self._bubble_factory_style_applied = 0
        self._bubble_factory_rounding_supported = False
        self._bubble_factory_cache_hits = 0
        self._bubble_factory_skipped = 0
        self._bubble_factory_errors = 0
        self._bubble_drawable_cache = jclass("java.util.WeakHashMap")()
        self._bubble_reflection_fields = {}
        self._bubble_in_opacity = 100
        self._bubble_out_opacity = 100
        self._bubble_draw_calls = 0
        self._bubble_applied = 0
        self._bubble_skipped = 0
        self._bubble_errors = 0
        self._bubble_geometry_probe_remaining = 8
        self._bubble_geometry_probe_samples = 0
        self._bubble_geometry_probe_rejections = {
            "no_active_dialog": 0,
            "no_wallpaper_host": 0,
            "texture_not_found": 0,
            "texture_unmeasured": 0,
            "path_unavailable": 0,
        }
        self._bubble_opacity_dialog_callback = None
        self._settings_build_calls = 0
        self._settings_last_row_count = 0
        self._settings_last_bubble_row_count = 0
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
            "Hooks: " + hooks + "\n"
            "Bubble factory: installed=%s calls=%d returned=%d created=%d cache_hits=%d styled=%d rounding=%.2f skipped=%d errors=%d\n"
            % (str(self._bubble_factory_hook_status), self._bubble_factory_calls,
               self._bubble_factory_replacements, self._bubble_factory_created,
               self._bubble_factory_cache_hits, self._bubble_factory_style_applied,
               MESSAGE_BUBBLE_FACTORY_ROUNDING, self._bubble_factory_skipped,
               self._bubble_factory_errors)
            + "Bubble draw hook: installed=%s calls=%d applied=%d skipped=%d errors=%d\n"
            % (str(self._bubble_hook_status), self._bubble_draw_calls, self._bubble_applied,
               self._bubble_skipped, self._bubble_errors)
            + "Bubble geometry probe: samples=%d remaining=%d rejections=%s\n"
            % (
                self._bubble_geometry_probe_samples,
                self._bubble_geometry_probe_remaining,
                ",".join("%s:%d" % (key, self._bubble_geometry_probe_rejections[key])
                         for key in sorted(self._bubble_geometry_probe_rejections)),
            )
            + "Settings: calls=%d rows=%d bubble_rows=%d\n"
            % (self._settings_build_calls, self._settings_last_row_count,
               self._settings_last_bubble_row_count)
            + "---- LOG ----\n"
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
        self.assignment_store = ChatAssignmentStore(
            lambda: self.get_setting("assignments_v1", ""),
            lambda raw: self.set_setting("assignments_v1", raw),
            logger=self.log,
        )
        self.source_catalog = MediaSourceCatalog(
            lambda: self.get_setting("media_sources_v1", ""),
            lambda raw: self.set_setting("media_sources_v1", raw),
            logger=self.log,
        )
        with self._import_lock:
            self._import_generation += 1
        self._picker_hooked_classes.clear()
        source_state = self.source_catalog.snapshot()
        self.log("MediaSourceCatalog ready: schema=%d sources=%d" % (
            source_state["schema_version"], source_state["source_count"]
        ))
        assignment_state = self.assignment_store.snapshot()
        self._cleanup_unreferenced_media_sources()
        self.log(
            "AssignmentStore ready: schema=%d global=%s chat_overrides=%d" % (
                assignment_state["schema_version"],
                assignment_state["has_global"],
                assignment_state["chat_overrides"],
            )
        )
        self.refresh_engine_runtime()
        self._load_bubble_preferences()
        self._install_chat_hooks()
        self._install_message_bubble_factory_hook()
        self._install_message_drawable_hooks()
        self._install_photo_viewer_hooks()
        self._register_chat_menu_item()
        self._seed_current_chat()
        self._start_round_video_diagnostics()
        self.log("Loaded; legacy ChatLiveWallpapers and Engine source are not modified.")

    def _load_bubble_preferences(self):
        for direction in ("in", "out"):
            setting_key = (
                "message_bubble_in_opacity_v1" if direction == "in"
                else "message_bubble_out_opacity_v1"
            )
            try:
                opacity = int(self.get_setting(setting_key, 100))
            except Exception:
                opacity = 100
            opacity = max(20, min(100, opacity))
            if direction == "in":
                self._bubble_in_opacity = opacity
            else:
                self._bubble_out_opacity = opacity

    def _factory_message_bubble_drawable(self, cell, key, original):
        """Clone only ExteraGram's shared default bubble drawable, once per cell and theme generation."""
        key = str(key)
        spec = MESSAGE_BUBBLE_FACTORY_SPECS.get(key)
        if spec is None or self._unloading:
            return None

        self._bubble_factory_calls += 1
        if original is None:
            self._bubble_factory_skipped += 1
            return None

        Theme = jclass("org.telegram.ui.ActionBar.Theme")
        default_drawable = Theme.getThemeDrawable(key)
        if default_drawable is None:
            self._bubble_factory_skipped += 1
            return None

        if not bool(original.equals(default_drawable)):
            # A ResourcesProvider supplied this drawable. Preserve its custom implementation.
            self._bubble_factory_skipped += 1
            return None
        if str(original.getClass().getName()) != "org.telegram.ui.ActionBar.MessageDrawable":
            self._bubble_factory_skipped += 1
            return None

        cell_cache = self._bubble_drawable_cache.get(cell)
        if cell_cache is None:
            cell_cache = jclass("java.util.HashMap")()
            self._bubble_drawable_cache.put(cell, cell_cache)

        # Keep source instances as IdentityHashMap keys: identity hashes can collide, while
        # theme reloads naturally produce a distinct source drawable object.
        source_cache = cell_cache.get(key)
        if source_cache is None:
            source_cache = jclass("java.util.IdentityHashMap")()
            cell_cache.put(key, source_cache)
        cached = source_cache.get(default_drawable)
        if cached is not None:
            self._bubble_factory_cache_hits += 1
            self._bubble_factory_replacements += 1
            return cached

        drawable_class = jclass("org.telegram.ui.ActionBar.MessageDrawable")
        drawable = drawable_class(int(spec[0]), bool(spec[1]), bool(spec[2]))
        drawable.setRoundingRadius(float(MESSAGE_BUBBLE_FACTORY_ROUNDING))
        self._bubble_factory_style_applied += 1
        source_cache.put(default_drawable, drawable)
        self._bubble_factory_created += 1
        self._bubble_factory_replacements += 1
        return drawable

    def _install_message_bubble_factory_hook(self):
        try:
            loader = self.ctx.getClassLoader()
            cell_class = loader.loadClass("org.telegram.ui.Cells.ChatMessageCell")
            drawable_class = loader.loadClass("org.telegram.ui.ActionBar.MessageDrawable")
            rounding_supported = any(
                str(method.getName()) == "setRoundingRadius"
                and len(method.getParameterTypes()) == 1
                and str(method.getParameterTypes()[0].getName()) == "float"
                and str(method.getReturnType().getName()) == "void"
                for method in drawable_class.getDeclaredMethods()
            )
            if not rounding_supported:
                self._bubble_factory_rounding_supported = False
                self.log("MessageDrawable.setRoundingRadius(float) unavailable; factory probe not installed.")
                return False
            self._bubble_factory_rounding_supported = True
            string_name = "java.lang.String"
            drawable_name = "android.graphics.drawable.Drawable"
            installed = 0
            for method in cell_class.getDeclaredMethods():
                if str(method.getName()) != "getThemedDrawable":
                    continue
                parameters = method.getParameterTypes()
                if len(parameters) != 1:
                    continue
                if str(parameters[0].getName()) != string_name:
                    continue
                if str(method.getReturnType().getName()) != drawable_name:
                    continue
                callback = _MessageBubbleFactoryHook(self)
                self.hook_method(method, callback)
                self._bubble_factory_hooks.append(callback)
                self._hooks.append(callback)
                installed += 1
            self._bubble_factory_hook_status = installed == 1
            self.log("ChatMessageCell.getThemedDrawable(String) factory hook %s (matching overloads=%d)." % (
                "installed" if self._bubble_factory_hook_status else "unavailable", installed
            ))
            return self._bubble_factory_hook_status
        except Exception as error:
            self._bubble_factory_hook_status = False
            self.log_exception("message bubble factory hook installation failed", error)
            return False

    def _bubble_reflection_fields_for(self, drawable):
        class_name = str(drawable.getClass().getName())
        cached = self._bubble_reflection_fields.get(class_name)
        if cached is not None:
            return cached
        cls = drawable.getClass()
        fields = {}
        for name in ("currentType", "isOut"):
            field = cls.getDeclaredField(name)
            field.setAccessible(True)
            fields[name] = field
        self._bubble_reflection_fields[class_name] = fields
        return fields

    def _begin_message_bubble_draw(self, drawable):
        if self._unloading or drawable is None:
            return None
        fields = self._bubble_reflection_fields_for(drawable)
        if int(fields["currentType"].getInt(drawable)) not in (0, 1):
            return None
        is_out = bool(fields["isOut"].getBoolean(drawable))
        opacity = self._bubble_out_opacity if is_out else self._bubble_in_opacity
        if opacity >= 100:
            return None
        old_alpha = int(drawable.paint.getAlpha())
        state = {"alpha": old_alpha}
        try:
            drawable.setAlpha(max(0, min(255, int(old_alpha * opacity / 100.0))))
            return state
        except Exception:
            try:
                drawable.setAlpha(old_alpha)
            except Exception:
                pass
            raise

    @staticmethod
    def _end_message_bubble_draw(drawable, state):
        drawable.setAlpha(state["alpha"])

    def _install_message_drawable_hooks(self):
        try:
            loader = self.ctx.getClassLoader()
            drawable_class = loader.loadClass("org.telegram.ui.ActionBar.MessageDrawable")
            canvas_name = "android.graphics.Canvas"
            params_name = "org.telegram.ui.ActionBar.MessageDrawable$PathDrawParams"
            # Target signature: MessageDrawable.drawCached(Canvas, PathDrawParams, boolean).
            boolean_name = "boolean"
            installed = 0
            for method in drawable_class.getDeclaredMethods():
                if str(method.getName()) != "drawCached":
                    continue
                parameters = method.getParameterTypes()
                if len(parameters) != 3:
                    continue
                names = tuple(str(parameters[index].getName()) for index in range(3))
                # ChatMessageCell calls this overload directly; Paint overload is only an internal delegate.
                if names != (canvas_name, params_name, boolean_name):
                    continue
                callback = _MessageDrawableBubbleHook(self)
                self.hook_method(method, callback)
                self._bubble_hooks.append(callback)
                self._hooks.append(callback)
                installed += 1
            self._bubble_hook_status = installed == 1
            self.log("MessageDrawable.drawCached hook target=(Canvas, PathDrawParams, boolean) %s (matching overloads=%d)." % (
                "installed" if self._bubble_hook_status else "unavailable", installed
            ))
            return self._bubble_hook_status
        except Exception as error:
            self._bubble_hook_status = False
            self.log_exception("message bubble hook installation failed", error)
            return False

    @staticmethod
    def _geometry_view_location(view):
        if view is None:
            return "none"
        try:
            location = jarray(jint)([0, 0])
            view.getLocationInWindow(location)
            return "%d,%d %dx%d" % (
                int(location[0]), int(location[1]),
                int(view.getWidth()), int(view.getHeight())
            )
        except Exception as error:
            return "unavailable:" + str(error)

    def _record_bubble_geometry_probe_rejection(self, reason):
        counts = self._bubble_geometry_probe_rejections
        if reason in counts:
            counts[reason] += 1

    def _capture_message_bubble_geometry(self, param):
        remaining = int(self._bubble_geometry_probe_remaining)
        if remaining <= 0 or self._unloading:
            return

        # Ignore draw calls made before a chat wallpaper host is active. The
        # probe budget belongs to real, host-backed samples, not plugin startup.
        args = param.args
        if args is None or len(args) < 2:
            self._record_bubble_geometry_probe_rejection("path_unavailable")
            return
        canvas, path_params = args[0], args[1]
        if canvas is None:
            return
        if path_params is None:
            self._record_bubble_geometry_probe_rejection("path_unavailable")
            return

        dialog_id = self.chat_registry.snapshot().get("active_dialog")
        if dialog_id is None:
            self._record_bubble_geometry_probe_rejection("no_active_dialog")
            return
        host = self._surface_hosts.get(int(dialog_id))
        if host is None:
            self._record_bubble_geometry_probe_rejection("no_wallpaper_host")
            return
        view = getattr(host, "view", None)
        if view is None:
            self._record_bubble_geometry_probe_rejection("texture_not_found")
            return
        try:
            if int(view.getWidth()) <= 0 or int(view.getHeight()) <= 0:
                self._record_bubble_geometry_probe_rejection("texture_unmeasured")
                return
        except Exception:
            self._record_bubble_geometry_probe_rejection("texture_unmeasured")
            return

        # Count only eligible host-backed attempts. Decrement before Path
        # access so exceptions remain bounded, but never spend attempts on
        # unrelated/startup draw calls without an active wallpaper Surface.
        self._bubble_geometry_probe_remaining = remaining - 1
        try:
            path = path_params.getPath()
        except Exception as error:
            self._record_bubble_geometry_probe_rejection("path_unavailable")
            self.log_exception("bubble geometry Path access failed", error)
            return
        if path is None:
            self._record_bubble_geometry_probe_rejection("path_unavailable")
            self.log("Bubble geometry probe skipped: Path unavailable dialog=%s" % str(dialog_id))
            return

        RectF = jclass("android.graphics.RectF")
        bounds = RectF()
        path.computeBounds(bounds, True)
        local_bounds = (float(bounds.left), float(bounds.top),
                        float(bounds.right), float(bounds.bottom))

        matrix_text = "unavailable"
        mapped_text = "unavailable"
        try:
            matrix = canvas.getMatrix()
            matrix_text = str(matrix.toShortString())
            mapped = RectF(bounds)
            matrix.mapRect(mapped)
            mapped_text = "%.1f,%.1f,%.1f,%.1f" % (
                float(mapped.left), float(mapped.top),
                float(mapped.right), float(mapped.bottom)
            )
        except Exception as error:
            matrix_text = "error:" + str(error)

        clip_text = "unavailable"
        try:
            clip = jclass("android.graphics.Rect")()
            if bool(canvas.getClipBounds(clip)):
                clip_text = "%d,%d,%d,%d" % (
                    int(clip.left), int(clip.top), int(clip.right), int(clip.bottom)
                )
            else:
                clip_text = "empty"
        except Exception as error:
            clip_text = "error:" + str(error)

        anchor = getattr(host, "anchor", None)
        root = getattr(host, "root", None)
        direction = "unknown"
        try:
            fields = self._bubble_reflection_fields_for(param.thisObject)
            direction = "out" if bool(fields["isOut"].getBoolean(param.thisObject)) else "in"
        except Exception:
            pass

        self._bubble_geometry_probe_samples += 1
        self.log(
            "Bubble geometry probe %d/8: direction=%s local=%.1f,%.1f,%.1f,%.1f "
            "canvasMapped=%s matrix=%s clip=%s hostView(window)=%s "
            "anchor(window)=%s root(window)=%s dialog=%s"
            % (
                self._bubble_geometry_probe_samples, direction,
                local_bounds[0], local_bounds[1], local_bounds[2], local_bounds[3],
                mapped_text, matrix_text, clip_text,
                self._geometry_view_location(view),
                self._geometry_view_location(anchor),
                self._geometry_view_location(root),
                str(dialog_id),
            )
        )

    def _log_bubble_hook_stats_if_needed(self):
        calls = self._bubble_draw_calls
        if calls == 1 or calls % 100 == 0:
            self.log(
                "Message bubble draw hook stats: calls=%d applied=%d skipped=%d errors=%d incoming=%d%% outgoing=%d%%"
                % (calls, self._bubble_applied, self._bubble_skipped, self._bubble_errors,
                   self._bubble_in_opacity, self._bubble_out_opacity)
            )

    def _bubble_activity(self):
        try:
            fragment = get_last_fragment()
            if fragment is not None:
                activity = fragment.getParentActivity()
                if activity is not None:
                    return activity
        except Exception:
            pass
        return self.ctx

    def _show_bubble_opacity_dialog(self, direction):
        if direction not in ("in", "out"):
            raise ValueError("Unknown bubble direction: " + str(direction))

        def show():
            try:
                activity = self._bubble_activity()
                value = self._bubble_in_opacity if direction == "in" else self._bubble_out_opacity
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
                # Telegram's positive-button overload expects its own OnButtonClickListener,
                # not DialogInterface.OnClickListener. Attach a normal Android View listener
                # after the dialog creates its buttons to avoid the incompatible bridge.
                builder.setPositiveButton("Готово", None)
                builder.setNegativeButton("Отмена", None)
                dialog = builder.show()
                positive_button = dialog.getButton(-1)
                if positive_button is None:
                    raise RuntimeError("Telegram dialog did not create its positive button")
                callback = _BubbleOpacityDialogButtonClick(self, delegate, dialog)
                self._bubble_opacity_dialog_callback = callback
                positive_button.setOnClickListener(callback)
            except Exception as error:
                self.log_exception("show bubble opacity dialog failed", error)
        run_on_ui_thread(show)

    def _set_bubble_opacity(self, direction, value):
        value = max(20, min(100, int(value)))
        if direction == "in":
            self._bubble_in_opacity = value
            setting_key = "message_bubble_in_opacity_v1"
        elif direction == "out":
            self._bubble_out_opacity = value
            setting_key = "message_bubble_out_opacity_v1"
        else:
            raise ValueError("Unknown bubble direction: " + str(direction))
        self.set_setting(setting_key, value)
        self.log("Message bubble %s opacity changed: %d%%" % (direction, value))

    def refresh_engine_runtime(self):
        try:
            runtime = EngineRuntime.resolve()
            if self.asset_client is not None:
                self.asset_client.close()
            self.engine_runtime = runtime
            self.asset_client = EngineAssetCacheClient(
                runtime.api,
                logger=self.log,
                string_type=jclass("java.lang.String"),
                long_type=jclass("java.lang.Long"),
            )
            self.engine_status = (
                "Runtime API v1 · Engine " + runtime.engine_version
                + " · Native Core " + runtime.native_core_version
            )
            self.log("Runtime API v1 validated; " + self.engine_status)
            return True
        except Exception as error:
            if self.engine_runtime is not None:
                try:
                    self.engine_runtime.close()
                except Exception as close_error:
                    self.log_exception("Engine lease cleanup after Runtime resolution failure", close_error)
            self.engine_runtime = None
            self.engine_status = str(error)
            self.log_exception("Engine Runtime API validation failed", error)
            return False

    def open_media_picker(self, assignment_target=None, media_kind="image"):
        """Open SAF picker for static images or MP4 catalog import."""
        try:
            if media_kind not in ("image", "video"):
                raise ValueError("Unsupported media picker kind: " + str(media_kind))
            self._pending_assignment_target = assignment_target
            self._pending_media_kind = media_kind
            fragment = get_last_fragment()
            if fragment is None:
                raise RuntimeError("Нет активного Telegram fragment")
            fragment_class = fragment.getClass()
            class_name = str(fragment_class.getName())
            if class_name not in self._picker_hooked_classes:
                method = self._find_activity_result_method(fragment_class)
                callback = _MediaPickerResultHook(self)
                self.hook_method(method, callback)
                self._picker_hooks.append(callback)
                self._picker_hooked_classes.add(class_name)
                self.log("Media picker result hook installed: %s.%s" % (
                    str(method.getDeclaringClass().getSimpleName()),
                    str(method.getName()),
                ))
            intent_class = jclass("android.content.Intent")
            intent = intent_class(intent_class.ACTION_OPEN_DOCUMENT)
            intent.addCategory(intent_class.CATEGORY_OPENABLE)
            intent.setType("image/*" if media_kind == "image" else "video/mp4")
            intent.addFlags(intent_class.FLAG_GRANT_READ_URI_PERMISSION)
            run_on_ui_thread(lambda: fragment.startActivityForResult(intent, SOURCE_PICKER_REQUEST))
            self.log("Media picker opened: %s import." % ("PNG/JPEG" if media_kind == "image" else "MP4"))
            return True
        except Exception as error:
            self._pending_assignment_target = None
            self._pending_media_kind = "image"
            self.log_exception("media picker open failed", error)
            return False

    def _on_media_picker_result(self, param):
        try:
            request_code, result_code, data = param.args
            if int(request_code) != SOURCE_PICKER_REQUEST:
                return
            if int(result_code) != -1 or data is None:
                self._pending_assignment_target = None
                self._pending_media_kind = "image"
                self.log("Media import cancelled.")
                return
            uri = data.getData()
            if uri is None:
                raise RuntimeError("Android вернул пустой URI")

            # ExteraGram may deliver the same Android result through the hooked
            # fragment callback more than once. Deduplicate before consuming the
            # assignment target, allocating an ID or starting an import worker.
            signature = str(request_code) + ":" + str(result_code) + ":" + str(uri.toString())
            now = time.monotonic()
            with self._import_lock:
                if is_duplicate_picker_result(
                    signature, now,
                    self._last_picker_result_signature,
                    self._last_picker_result_time,
                ):
                    self.log("Duplicate media picker result ignored: uri=%s" % str(uri))
                    return
                self._last_picker_result_signature = signature
                self._last_picker_result_time = now
                generation = self._import_generation
                assignment_target = self._pending_assignment_target
                media_kind = self._pending_media_kind
                self._pending_assignment_target = None
                self._pending_media_kind = "image"

            resolver = self.ctx.getContentResolver()
            try:
                declared_mime = normalize_media_mime(resolver.getType(uri))
            except Exception as mime_error:
                declared_mime = ""
                self.log("Media provider MIME unavailable; content decoder will determine format: " + str(mime_error))
            source_id = uuid.uuid4().hex
            display_name = str(uri.getLastPathSegment() or ("image-" + source_id[:8]))
            worker = threading.Thread(
                target=self._import_source_worker,
                args=(self.ctx, uri, declared_mime, source_id, display_name, generation, assignment_target, media_kind),
                name="ChatWallMediaImport",
            )
            worker.daemon = True
            worker.start()
            self.log("Media import started: source=%s declared_mime=%s" % (source_id, declared_mime or "unknown"))
        except Exception as error:
            self.log_exception("media picker result failed", error)

    def _notify_unsupported_media_format(self):
        """Show a user-facing explanation when decoded media is not PNG/JPEG."""
        def show():
            try:
                if self.ctx is None or self._unloading:
                    return
                jclass("android.widget.Toast").makeText(
                    self.ctx,
                    "Формат не поддерживается. Выберите статическое PNG/JPEG изображение или MP4 видео.",
                    1,
                ).show()
            except Exception as error:
                self.log_exception("unsupported media format notification failed", error)
        run_on_ui_thread(show)

    def _import_source_worker(self, context, uri, declared_mime, source_id, display_name, generation,
                              assignment_target=None, media_kind="image"):
        temp_path = None
        final_path = None
        input_stream = None
        output_stream = None
        try:
            root = os.path.join(
                str(context.getFilesDir().getAbsolutePath()),
                "chat_live_wallpapers_next",
                "sources",
            )
            os.makedirs(root, exist_ok=True)
            temp_path = os.path.join(root, source_id + ".tmp")
            input_stream = context.getContentResolver().openInputStream(uri)
            if input_stream is None:
                raise RuntimeError("ContentResolver returned no input stream")
            channels = jclass("java.nio.channels.Channels")
            byte_buffer = jclass("java.nio.ByteBuffer")
            source_channel = channels.newChannel(input_stream)
            output_stream = jclass("java.io.FileOutputStream")(temp_path)
            output_channel = output_stream.getChannel()
            buffer = byte_buffer.allocate(65536)
            total = 0
            zero_reads = 0
            while True:
                with self._import_lock:
                    if self._unloading or generation != self._import_generation:
                        raise RuntimeError("media import cancelled by lifecycle change")
                buffer.clear()
                count = int(source_channel.read(buffer))
                if count < 0:
                    break
                if count == 0:
                    zero_reads += 1
                    if zero_reads > 100:
                        raise RuntimeError("ContentResolver stream stopped making progress")
                    continue
                zero_reads = 0
                total += count
                size_limit = MAX_VIDEO_SOURCE_BYTES if media_kind == "video" else MAX_SOURCE_BYTES
                if total > size_limit:
                    raise ValueError("Исходный файл превышает лимит %d MiB" % (size_limit // (1024 * 1024)))
                buffer.flip()
                while buffer.hasRemaining():
                    written = int(output_channel.write(buffer))
                    if written <= 0:
                        raise RuntimeError("Unable to write imported media bytes")
            output_stream.flush()
            output_stream.close()
            output_stream = None
            input_stream.close()
            input_stream = None
            if total <= 0:
                raise ValueError("Выбран пустой файл")

            duration_ms = rotation_degrees = 0
            if media_kind == "video":
                with open(temp_path, "rb") as media_file:
                    header = media_file.read(64)
                if not is_mp4_container_header(header):
                    raise ValueError("Файл не содержит корректную сигнатуру контейнера MP4")
                retriever = jclass("android.media.MediaMetadataRetriever")()
                try:
                    retriever.setDataSource(temp_path)
                    width = int(retriever.extractMetadata(18) or 0)
                    height = int(retriever.extractMetadata(19) or 0)
                    duration_ms = int(retriever.extractMetadata(9) or 0)
                    rotation_degrees = int(retriever.extractMetadata(24) or 0) % 360
                finally:
                    retriever.release()
                if width <= 0 or height <= 0 or duration_ms <= 0:
                    raise ValueError("MP4 metadata has invalid dimensions or duration")
                output_width, output_height = compute_video_output_size(
                    width, height, rotation_degrees
                )
                actual_mime = "video/mp4"
                extension = ".mp4"
            else:
                options_class = jclass("android.graphics.BitmapFactory$Options")
                bitmap_factory = jclass("android.graphics.BitmapFactory")
                bounds = options_class()
                bounds.inJustDecodeBounds = True
                bitmap_factory.decodeFile(temp_path, bounds)
                width = int(bounds.outWidth)
                height = int(bounds.outHeight)
                actual_mime = normalize_media_mime(bounds.outMimeType)
                if width <= 0 or height <= 0:
                    raise ValueError("Файл не является корректным PNG/JPEG изображением")
                if width > 32768 or height > 32768 or width * height > 536870912:
                    raise ValueError("Размеры изображения превышают безопасные пределы")
                extension = media_extension_for_detected_mime(actual_mime)
            final_path = os.path.join(root, source_id + extension)
            self.log("Media MIME verified: source=%s declared=%s detected=%s" % (
                source_id, declared_mime or "unknown", actual_mime
            ))
            with self._import_lock:
                if self._unloading or generation != self._import_generation:
                    raise RuntimeError("media import cancelled before catalog commit")
            os.replace(temp_path, final_path)
            temp_path = None
            relative_path = "chat_live_wallpapers_next/sources/" + source_id + extension
            record = {
                "source_id": source_id,
                "relative_path": relative_path,
                "mime_type": actual_mime,
                "kind": media_kind,
                "display_name": display_name,
                "size_bytes": total,
                "width": width,
                "height": height,
                "created_at": datetime.datetime.utcnow().isoformat(),
            }
            if media_kind == "video":
                record.update({
                    "duration_ms": duration_ms,
                    "rotation_degrees": rotation_degrees,
                    "output_width": output_width,
                    "output_height": output_height,
                })
            run_on_ui_thread(
                lambda: self._finish_source_import(record, final_path, generation, assignment_target)
            )
        except Exception as error:
            for path in (temp_path, final_path):
                if path and os.path.exists(path):
                    try:
                        os.remove(path)
                    except Exception:
                        pass
            with self._import_lock:
                cancelled = self._unloading or generation != self._import_generation
            if not cancelled:
                self.log_exception("media import worker failed", error)
                if (isinstance(error, ValueError)
                        and (str(error).startswith("Поддерживаются только PNG/JPEG и MP4;")
                             or str(error).startswith("Файл не содержит корректную сигнатуру контейнера MP4")
                             or str(error) == "Файл не является корректным PNG/JPEG изображением")):
                    self._notify_unsupported_media_format()
        finally:
            for stream in (input_stream, output_stream):
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass

    def _finish_source_import(self, record, final_path, generation, assignment_target=None):
        with self._import_lock:
            stale = self._unloading or generation != self._import_generation
        if stale or self.source_catalog is None:
            try:
                if os.path.exists(final_path):
                    os.remove(final_path)
            except Exception:
                pass
            return
        if record.get("kind") == "video":
            previous_assignment = None
            previous_selected = str(self.get_setting("selected_media_source_id_v1", "") or "")
            assignment_dialog_id = None
            assignment_committed = False
            try:
                if assignment_target == "global":
                    previous_assignment = self.assignment_store.load()["global"]
                elif assignment_target is not None:
                    assignment_dialog_id = _coerce_java_int(assignment_target, "assignment_target")
                    previous_assignment = self.assignment_store.get_chat_override(assignment_dialog_id)
                self.source_catalog.add(record)
                self.set_setting("selected_media_source_id_v1", str(record["source_id"]))
                if assignment_target == "global":
                    assignment_committed = True
                    self.set_global_assignment(record["source_id"])
                    self.log("Imported MP4 assigned globally: source=%s" % record["source_id"])
                elif assignment_target is not None:
                    assignment_committed = True
                    self.set_chat_assignment(assignment_dialog_id, record["source_id"])
                    self.log("Imported MP4 assigned to chat: dialog=%d source=%s" % (
                        assignment_dialog_id, record["source_id"]
                    ))
                self._cleanup_unreferenced_media_sources()
                self.log("MP4 source imported: id=%s name=%s size=%d duration_ms=%d source=%dx%d output=%dx%d rotation=%d" % (
                    record["source_id"], record["display_name"], record["size_bytes"],
                    record["duration_ms"], record["width"], record["height"],
                    record["output_width"], record["output_height"], record["rotation_degrees"],
                ))
            except Exception as error:
                if assignment_committed:
                    try:
                        if assignment_target == "global":
                            self.assignment_store.set_global(previous_assignment)
                        elif assignment_dialog_id is not None:
                            if previous_assignment is None:
                                self.assignment_store.clear_chat(assignment_dialog_id)
                            else:
                                self.assignment_store.set_chat(assignment_dialog_id, previous_assignment)
                    except Exception as rollback_error:
                        self.log_exception("MP4 assignment rollback failed", rollback_error)
                try:
                    self.source_catalog.remove(record["source_id"])
                except Exception:
                    pass
                try:
                    self.set_setting("selected_media_source_id_v1", previous_selected)
                except Exception:
                    pass
                try:
                    if os.path.exists(final_path):
                        os.remove(final_path)
                except Exception:
                    pass
                self.log_exception("MP4 media catalog commit failed", error)
            return
        previous_assignment = None
        assignment_dialog_id = None
        if assignment_target is not None and assignment_target != "global":
            assignment_dialog_id = _coerce_java_int(assignment_target, "assignment_target")
        try:
            if assignment_target == "global":
                previous_assignment = self.assignment_store.load()["global"]
            elif assignment_target is not None:
                previous_assignment = self.assignment_store.get_chat_override(assignment_dialog_id)
            else:
                raise RuntimeError("Media picker requires an explicit global or chat target")
            self.source_catalog.add(record)
            # Commit the replacement first; only then collect sources no longer
            # referenced by any global or per-chat slot.
            if assignment_target == "global":
                self.set_global_assignment(record["source_id"])
                self.log("Imported image assigned globally: source=%s" % str(record["source_id"]))
            else:
                self.set_chat_assignment(assignment_dialog_id, record["source_id"])
                self.log("Imported image assigned to chat: dialog=%d source=%s" % (
                    assignment_dialog_id, str(record["source_id"])
                ))
            self._cleanup_unreferenced_media_sources()
            self.log("Media source imported and selected: id=%s name=%s mime=%s size=%d dimensions=%dx%d" % (
                record["source_id"], record["display_name"], record["mime_type"],
                record["size_bytes"], record["width"], record["height"],
            ))
        except Exception as error:
            # Restore the previous slot if assignment failed after persistence.
            try:
                if assignment_target == "global":
                    self.assignment_store.set_global(previous_assignment)
                elif assignment_target is not None:
                    if previous_assignment is None:
                        self.assignment_store.clear_chat(assignment_dialog_id)
                    else:
                        self.assignment_store.set_chat(assignment_dialog_id, previous_assignment)
                self.source_catalog.remove(record["source_id"])
            except Exception as rollback_error:
                self.log_exception("media replacement rollback failed", rollback_error)
            try:
                if os.path.exists(final_path):
                    os.remove(final_path)
            except Exception:
                pass
            self.log_exception("media catalog commit failed", error)

    def _absolute_source_path(self, relative_path):
        if self.ctx is None:
            raise RuntimeError("Consumer context is unavailable")
        files_dir = str(self.ctx.getFilesDir().getAbsolutePath())
        root = os.path.abspath(os.path.join(files_dir, "chat_live_wallpapers_next", "sources"))
        candidate = os.path.abspath(os.path.join(files_dir, *str(relative_path).split("/")))
        if not candidate.startswith(root + os.sep):
            raise ValueError("Media source path escaped the private catalog")
        return candidate

    @staticmethod
    def _decode_static_bitmap(path):
        bitmap_factory = jclass("android.graphics.BitmapFactory")
        options_class = jclass("android.graphics.BitmapFactory$Options")
        bounds = options_class()
        bounds.inJustDecodeBounds = True
        bitmap_factory.decodeFile(path, bounds)
        width = int(bounds.outWidth)
        height = int(bounds.outHeight)
        if width <= 0 or height <= 0:
            raise ValueError("BitmapFactory could not read source dimensions")
        sample = compute_bitmap_sample_size(width, height)
        options = options_class()
        options.inSampleSize = sample
        options.inPreferredConfig = jclass("android.graphics.Bitmap$Config").ARGB_8888
        options.inMutable = False
        bitmap = bitmap_factory.decodeFile(path, options)
        if bitmap is None:
            raise RuntimeError("BitmapFactory returned null for imported static image")
        try:
            size_bytes = int(bitmap.getAllocationByteCount())
        except Exception:
            size_bytes = int(bitmap.getByteCount())
        if size_bytes <= 0 or size_bytes > MAX_DECODED_BITMAP_BYTES:
            try:
                bitmap.recycle()
            except Exception:
                pass
            raise RuntimeError("Decoded Bitmap exceeded the 16 MiB preparation budget")
        return bitmap

    def _create_bitmap_decoder(self, dialog_id, asset_id, source_path):
        client = self.asset_client
        binding = client._bindings[int(dialog_id)]
        generation = binding["generation"]
        cache_key = binding["cache_key"]
        callable_class = jclass("java.util.concurrent.Callable")
        plugin = self

        class StaticBitmapDecoder(dynamic_proxy(callable_class)):
            def call(self):
                try:
                    return plugin._decode_static_bitmap(source_path)
                finally:
                    client.decoder_finished(dialog_id, generation, cache_key)

        return StaticBitmapDecoder()

    def _assign_source_to_active_chat(self, source_id):
        state = self.chat_registry.snapshot()
        dialog_id = state["active_dialog"]
        if dialog_id is None:
            self.log("Cannot assign media source: no active chat.")
            return False
        self.set_chat_assignment(dialog_id, source_id)
        return True

    def _cleanup_unreferenced_media_sources(self):
        """Remove replaced imports only after no global/chat slot references them."""
        if self.source_catalog is None or self.assignment_store is None:
            return
        selected_id = str(self.get_setting("selected_media_source_id_v1", "") or "")
        for source in self.source_catalog.list_sources():
            source_id = source["source_id"]
            if (source_id == selected_id and source.get("kind") == "video"):
                continue
            if not self.assignment_store.is_referenced(source_id):
                self._remove_media_source(source_id)

    def _remove_media_source(self, source_id):
        if self.source_catalog is None:
            return False
        if self.assignment_store is not None and self.assignment_store.is_referenced(source_id):
            self.log("Media source removal blocked: clear its global/per-chat assignments first.")
            return False
        record = self.source_catalog.get(source_id)
        if record is None:
            return False
        if self.asset_client is not None:
            for dialog_id, binding in list(self.asset_client._bindings.items()):
                if binding["asset_id"] == source_id:
                    self.asset_client.remove(dialog_id)
            self.asset_client.invalidate(source_id)
        removed = self.source_catalog.remove(source_id)
        if removed is None:
            return False
        try:
            path = self._absolute_source_path(removed["relative_path"])
            if os.path.exists(path):
                os.remove(path)
        except Exception as error:
            self.log_exception("media source file removal failed", error)
        self.log("Media source removed: " + str(source_id))
        return True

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

    @staticmethod
    def _find_activity_result_method(fragment_class):
        """Find the exact SAF callback signature without private hook helpers."""
        current = fragment_class
        expected = ("int", "int", "android.content.Intent")
        while current is not None:
            for method in current.getDeclaredMethods():
                if str(method.getName()) != "onActivityResultFragment":
                    continue
                parameter_types = method.getParameterTypes()
                if len(parameter_types) != len(expected):
                    continue
                actual = tuple(str(parameter_types[index].getName())
                               for index in range(len(parameter_types)))
                if actual == expected:
                    return method
            current = current.getSuperclass()
        raise AttributeError(
            "No onActivityResultFragment(int, int, Intent) method found in fragment hierarchy"
        )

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
    def _find_photo_viewer_method(viewer_class, method_name, expected_parameters):
        """Find a specific PhotoViewer overload by stable Java parameter names."""
        current = viewer_class
        while current is not None:
            for method in current.getDeclaredMethods():
                if str(method.getName()) != method_name:
                    continue
                parameters = method.getParameterTypes()
                if len(parameters) != len(expected_parameters):
                    continue
                matched = True
                for index, expected in enumerate(expected_parameters):
                    parameter = parameters[index]
                    actual = (str(parameter.getSimpleName()) if expected == "PhotoViewerProvider"
                              else str(parameter.getName()))
                    if actual != expected:
                        matched = False
                        break
                if matched:
                    return method
            current = current.getSuperclass()
        raise AttributeError("No matching PhotoViewer method: " + method_name)

    def _install_photo_viewer_hooks(self):
        """Observe only the full-screen video PhotoViewer overload and its close/PiP exits."""
        try:
            loader = self.ctx.getClassLoader()
            viewer_class = loader.loadClass("org.telegram.ui.PhotoViewer")
            specs = (
                ("openPhoto", (
                    "org.telegram.messenger.MessageObject", "long", "long", "long",
                    "PhotoViewerProvider", "boolean"
                ), "open"),
                ("closePhoto", ("boolean", "boolean"), "close"),
                ("switchToPip", (), "pip"),
            )
            required = {"openPhoto", "closePhoto"}
            installed = set()
            for method_name, signature, event in specs:
                try:
                    method = self._find_photo_viewer_method(viewer_class, method_name, signature)
                    self.log("PhotoViewer hook target: event=%s signature=%s" % (
                        event, str(method.toGenericString())
                    ))
                    callback = _PhotoViewerFullscreenHook(self, event)
                    self.hook_method(method, callback)
                    self._hooks.append(callback)
                    installed.add(method_name)
                    self.log("PhotoViewer hook installed: %s" % method_name)
                except Exception as error:
                    self.log("PhotoViewer hook unavailable: %s: %s" % (method_name, error))
            ready = required.issubset(installed)
            self._hook_status["photoViewerFullscreen"] = ready
            self.log("PhotoViewer fullscreen observer %s; PiP=%s" % (
                "ready" if ready else "partial",
                "available" if "switchToPip" in installed else "unavailable",
            ))
            return ready
        except Exception as error:
            self._hook_status["photoViewerFullscreen"] = False
            self.log_exception("PhotoViewer hook installation failed", error)
            return False

    @staticmethod
    def _photo_viewer_method_label(param):
        try:
            method = param.method
            return str(method.toGenericString())
        except Exception:
            return "method-unavailable"

    @staticmethod
    def _photo_viewer_args_label(param, event):
        try:
            args = param.args
            values = []
            for index in range(len(args)):
                value = args[index]
                if value is None:
                    label = "null"
                elif event == "open" and index == 5:
                    label = "boolean=" + str(bool(value))
                else:
                    try:
                        label = str(value.getClass().getName())
                    except Exception:
                        label = str(type(value).__name__)
                values.append("%d:%s" % (index, label))
            return "[" + ", ".join(values) + "]"
        except Exception as error:
            return "args-unavailable:" + str(error)

    def _log_photo_viewer_hook(self, param, event, phase):
        viewer = param.thisObject
        try:
            active = bool(viewer.isOpenedFullScreenVideo())
            state = str(active)
        except Exception as error:
            state = "query-error:" + str(error)
        try:
            viewer_class = str(viewer.getClass().getName())
        except Exception:
            viewer_class = "viewer-class-unavailable"
        self.log("PhotoViewer hook observed: phase=%s event=%s method=%s viewer=%s fullscreen=%s args=%s" % (
            str(phase), str(event), self._photo_viewer_method_label(param),
            viewer_class, state, self._photo_viewer_args_label(param, event)
        ))

    def _on_photo_viewer_fullscreen_state(self, param, event):
        if self._unloading:
            return
        viewer = param.thisObject
        try:
            active = bool(viewer.isOpenedFullScreenVideo())
        except Exception as error:
            self.log_exception("PhotoViewer fullscreen state query failed: event=" + str(event), error)
            return
        self._log_photo_viewer_hook(param, event, "after")
        self._set_fullscreen_video_active(active, event)

    def _set_fullscreen_video_active(self, active, event):
        active = bool(active)
        changed = self._fullscreen_video_active != active
        hosts = list(self._surface_hosts.items())
        self.log("Fullscreen video state observed: active=%s event=%s changed=%s hosts=%d" % (
            str(active), str(event), str(changed), len(hosts)
        ))
        if not changed:
            return
        self._fullscreen_video_active = active
        for dialog_id, host in hosts:
            host.set_visible(not active)
        self.log("Fullscreen video visibility applied: active=%s affected_hosts=%d" % (
            str(active), len(hosts)
        ))

    def _start_round_video_diagnostics(self):
        """Start read-only MediaController/View hierarchy sampling on Android's main thread."""
        try:
            Handler = jclass("android.os.Handler")
            Looper = jclass("android.os.Looper")
            self._round_diag_handler = Handler(Looper.getMainLooper())
            self._round_diag_callback = _RoundVideoDiagnosticRunnable(self)
            self._round_diag_last_signature = None
            self._round_diag_poll_count = 0
            self._round_diag_handler.postDelayed(self._round_diag_callback, 250)
            self._hook_status["roundVideoHierarchy"] = True
            self.log("Round-video hierarchy diagnostics started: interval=250ms mode=read-only")
            return True
        except Exception as error:
            self._hook_status["roundVideoHierarchy"] = False
            self.log_exception("Round-video hierarchy diagnostics start failed", error)
            return False

    def _stop_round_video_diagnostics(self):
        handler = self._round_diag_handler
        callback = self._round_diag_callback
        self._round_diag_handler = None
        self._round_diag_callback = None
        if handler is not None and callback is not None:
            try:
                handler.removeCallbacks(callback)
            except Exception as error:
                self.log("Round-video diagnostics callback cleanup failed: " + str(error))
        self._round_diag_last_signature = None
        self._round_layer_methods = None
        self._round_layer_moves.clear()
        self._round_layer_last_attempt.clear()

    @staticmethod
    def _round_diag_class_name(view):
        try:
            return str(view.getClass().getName()).rsplit(".", 1)[-1]
        except Exception:
            return "class-unavailable"

    @staticmethod
    def _round_diag_field(fragment, field_name):
        current = fragment.getClass()
        while current is not None:
            try:
                field = current.getDeclaredField(field_name)
                field.setAccessible(True)
                return field.get(fragment)
            except Exception:
                try:
                    current = current.getSuperclass()
                except Exception:
                    current = None
        return None

    def _round_diag_media_state(self, fragment):
        try:
            controller_class = jclass("org.telegram.messenger.MediaController")
            controller = controller_class.getInstance()
            message = controller.getPlayingMessageObject() if controller is not None else None
            if message is None:
                return "message=null round=false dialog=null"
            try:
                round_video = bool(message.isRoundVideo())
            except Exception as error:
                round_video = "query-error:" + str(error)
            try:
                playing_dialog = int(message.getDialogId())
            except Exception:
                playing_dialog = "unknown"
            try:
                message_class = str(message.getClass().getName())
            except Exception:
                message_class = "class-unavailable"
            try:
                current_dialog = int(fragment.getDialogId())
            except Exception:
                current_dialog = "unknown"
            return "message=%s round=%s dialog=%s chat=%s matches=%s" % (
                message_class, str(round_video), str(playing_dialog),
                str(current_dialog),
                str(playing_dialog == current_dialog) if isinstance(playing_dialog, int) and isinstance(current_dialog, int) else "unknown",
            )
        except Exception as error:
            return "query-error=" + str(error)

    def _round_diag_hierarchy(self, fragment):
        host = None
        try:
            dialog_id = int(fragment.getDialogId())
            host = self._surface_hosts.get(dialog_id)
        except Exception:
            pass
        if host is None or host.box is None:
            return "host=missing", None

        parent = host.parent
        if parent is None:
            return "parent=missing", None
        try:
            count = int(parent.getChildCount())
            width, height = int(parent.getWidth()), int(parent.getHeight())
            wallpaper_index = int(parent.indexOfChild(host.box))
            background_index = -1
            round_view = self._round_diag_field(fragment, "roundVideoContainer")
            round_index = int(parent.indexOfChild(round_view)) if round_view is not None else -1
            round_class = self._round_diag_class_name(round_view) if round_view is not None else "missing"
            children = []
            fallback_candidates = []
            for index in range(count):
                child = parent.getChildAt(index)
                if child is None:
                    children.append("%d:null" % index)
                    continue
                name = self._round_diag_class_name(child)
                child_width, child_height = int(child.getWidth()), int(child.getHeight())
                visibility = int(child.getVisibility())
                if "BackgroundView" in name:
                    background_index = index
                if ("ChatActivity$" in name and child_width > 0
                        and abs(child_width - child_height) <= 2
                        and child_width >= width * 0.4 and visibility == 0):
                    fallback_candidates.append("%s@%d:%dx%d" % (name, index, child_width, child_height))
                children.append("%d:%s:v%d:%dx%d" % (
                    index, name, visibility, child_width, child_height
                ))
            summary = (
                "parent=%s:%dx%d children=%d wallpaper=%d background=%d "
                "roundField=%s@%d fallbackCandidates=[%s] hierarchy=[%s]"
            ) % (
                self._round_diag_class_name(parent), width, height, count,
                wallpaper_index, background_index, round_class, round_index,
                ",".join(fallback_candidates), ";".join(children),
            )
            return summary, round_view
        except Exception as error:
            return "hierarchy-query-error=" + str(error), None

    def _round_diag_is_round_video_for_chat(self, fragment):
        try:
            controller = jclass("org.telegram.messenger.MediaController").getInstance()
            message = controller.getPlayingMessageObject() if controller is not None else None
            if message is None or not bool(message.isRoundVideo()):
                return False
            return int(message.getDialogId()) == int(fragment.getDialogId())
        except Exception as error:
            self.log("Round-video layer state unavailable: " + str(error))
            return False

    def _round_diag_find_round_container(self, fragment, host):
        parent = host.parent
        if parent is None or host.box is None:
            return None, "parent-or-host-missing"
        host_index = int(parent.indexOfChild(host.box))
        if host_index < 0:
            return None, "wallpaper-not-attached"
        round_view = self._round_diag_field(fragment, "roundVideoContainer")
        if round_view is not None:
            try:
                if round_view.getParent() == parent and int(parent.indexOfChild(round_view)) >= 0:
                    return round_view, "roundVideoContainer"
            except Exception:
                pass
        try:
            parent_width = int(parent.getWidth())
            for index in range(host_index):
                candidate = parent.getChildAt(index)
                if candidate is None:
                    continue
                name = self._round_diag_class_name(candidate)
                width, height = int(candidate.getWidth()), int(candidate.getHeight())
                if ("ChatActivity$" in name and width > 0
                        and abs(width - height) <= 2
                        and width >= parent_width * 0.4
                        and int(candidate.getVisibility()) == 0):
                    return candidate, "geometry-fallback"
        except Exception as error:
            self.log("Round-video container fallback failed: " + str(error))
        return None, "container-not-found"

    def _round_layer_move_host(self, host, target_index, reason):
        parent, box = host.parent, host.box
        if parent is None or box is None:
            return False
        current_index = int(parent.indexOfChild(box))
        target_index = int(target_index)
        if current_index < 0 or target_index < 0 or target_index >= current_index:
            return False
        dialog_id = int(host.dialog_id)
        if self._round_layer_moves.get(dialog_id, 0) >= 8:
            return False
        signature = "%s:%d:%d:%s" % (
            str(host.fragment_key), current_index, target_index, str(reason)
        )
        if self._round_layer_last_attempt.get(dialog_id) == signature:
            return False
        self._round_layer_last_attempt[dialog_id] = signature
        try:
            if self._round_layer_methods is None:
                loader = self.ctx.getClassLoader()
                ViewGroup = loader.loadClass("android.view.ViewGroup")
                View = loader.loadClass("android.view.View")
                LayoutParams = loader.loadClass("android.view.ViewGroup$LayoutParams")
                detach = ViewGroup.getDeclaredMethod("detachViewFromParent", View)
                attach = ViewGroup.getDeclaredMethod(
                    "attachViewToParent", View, jclass("java.lang.Integer").TYPE, LayoutParams
                )
                detach.setAccessible(True)
                attach.setAccessible(True)
                self._round_layer_methods = (detach, attach)
            detach, attach = self._round_layer_methods
            layout_params = box.getLayoutParams()
            detach.invoke(parent, box)
            attach.invoke(parent, box, jint(target_index), layout_params)
            parent.requestLayout()
            parent.invalidate()
            self._round_layer_moves[dialog_id] = self._round_layer_moves.get(dialog_id, 0) + 1
            self.log("Round-video layer order corrected: dialog=%d wallpaper=%d->%d below=%s moves=%d" % (
                dialog_id, current_index, target_index, str(reason),
                self._round_layer_moves[dialog_id],
            ))
            return True
        except Exception as error:
            self.log_exception("Round-video wallpaper host reorder failed; Surface left attached", error)
            return False

    def _ensure_round_video_layer_order(self, fragment):
        if not self._round_diag_is_round_video_for_chat(fragment):
            try:
                dialog_id = int(fragment.getDialogId())
                self._round_layer_moves.pop(dialog_id, None)
                self._round_layer_last_attempt.pop(dialog_id, None)
            except Exception:
                pass
            return
        try:
            dialog_id = int(fragment.getDialogId())
            host = self._surface_hosts.get(dialog_id)
            if host is None or host.box is None or host.fragment_key != self._fragment_key(fragment):
                return
            round_view, reason = self._round_diag_find_round_container(fragment, host)
            if round_view is None:
                return
            parent = host.parent
            round_index = int(parent.indexOfChild(round_view))
            wallpaper_index = int(parent.indexOfChild(host.box))
            if round_index >= 0 and wallpaper_index > round_index:
                self._round_layer_move_host(host, round_index, reason)
        except Exception as error:
            self.log_exception("Round-video layer ordering check failed", error)

    def _poll_round_video_diagnostics(self):
        """Sample playback identity and the host's sibling ViewGroup; never mutates the hierarchy."""
        handler = self._round_diag_handler
        callback = self._round_diag_callback
        if self._unloading or handler is None or callback is None:
            return
        try:
            fragment = get_last_fragment()
            if fragment is None or str(fragment.getClass().getSimpleName()) != "ChatActivity":
                signature = "fragment=not-chat"
                if signature != self._round_diag_last_signature:
                    self._round_diag_last_signature = signature
                    self.log("Round-video diagnostic state: " + signature)
            else:
                media = self._round_diag_media_state(fragment)
                hierarchy, round_view = self._round_diag_hierarchy(fragment)
                self._ensure_round_video_layer_order(fragment)
                try:
                    round_geometry = (
                        "%s:%dx%d:%d,%d:visibility=%d" % (
                            self._round_diag_class_name(round_view),
                            int(round_view.getWidth()), int(round_view.getHeight()),
                            int(round_view.getLeft()), int(round_view.getTop()),
                            int(round_view.getVisibility()),
                        ) if round_view is not None else "missing"
                    )
                except Exception as error:
                    round_geometry = "geometry-error:" + str(error)
                signature = "media={" + media + "} roundGeometry={" + round_geometry + "} " + hierarchy
                if signature != self._round_diag_last_signature:
                    self._round_diag_last_signature = signature
                    self.log("Round-video diagnostic state changed: " + signature)
            self._round_diag_poll_count += 1
        except Exception as error:
            self.log_exception("Round-video diagnostic poll failed", error)
        finally:
            if not self._unloading and self._round_diag_handler is handler:
                try:
                    active = False
                    try:
                        current = get_last_fragment()
                        active = (
                            current is not None
                            and str(current.getClass().getSimpleName()) == "ChatActivity"
                            and self._round_diag_is_round_video_for_chat(current)
                        )
                    except Exception:
                        pass
                    handler.postDelayed(callback, 100 if active else 250)
                except Exception as error:
                    self.log("Round-video diagnostics reschedule failed: " + str(error))

    @staticmethod
    def _fragment_key(fragment):
        return int(jclass("java.lang.System").identityHashCode(fragment))

    @staticmethod
    def _dialog_id(fragment):
        dialog_id = int(fragment.getDialogId())
        if dialog_id == 0:
            raise ValueError("ChatActivity returned invalid dialog_id=0")
        return dialog_id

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
            "Chat lifecycle: event=%s dialog=%d fragment=%d active=%s generation=%d tracked=%d" % (
                event,
                dialog_id,
                fragment_key,
                str(state["active_fragment"]),
                state["generation"],
                state["known_fragments"],
            )
        )
        try:
            if self.asset_client is not None:
                if event == "resume":
                    self._activate_chat_asset(dialog_id, fragment)
                elif event == "pause":
                    # Ignore a late pause if another fragment for this same dialog is active.
                    if state["active_dialog"] != dialog_id:
                        self._release_chat_surface(dialog_id)
                        self.asset_client.release(dialog_id)
                elif event == "destroy":
                    # Keep the runtime assignment while another fragment for this dialog survives.
                    if dialog_id not in self.chat_registry.fragments.values():
                        self._release_chat_surface(dialog_id)
                        self.asset_client.remove(dialog_id)
        except Exception as error:
            self.log_exception("Asset Cache lifecycle " + event, error)

    def _find_background_anchor(self, root):
        """Find Telegram's own BackgroundView without replacing its chat layout."""
        def walk(view, depth):
            if view is None or depth > 4:
                return None
            try:
                if "BackgroundView" in str(view.getClass().getName()):
                    return view
                count = int(view.getChildCount())
            except Exception:
                return None
            for index in range(count):
                found = walk(view.getChildAt(index), depth + 1)
                if found is not None:
                    return found
            return None
        return walk(root, 0)

    def _ensure_chat_surface(self, fragment, dialog_id, asset_id):
        if fragment is None or self._unloading:
            return
        fragment_key = self._fragment_key(fragment)
        current = self._surface_hosts.get(int(dialog_id))
        if current is not None and current.fragment_key == fragment_key:
            current.set_asset(asset_id)
            return
        if current is not None:
            current.close()
        host = ChatWallpaperSurfaceHost(self, fragment, dialog_id, asset_id)
        if self._fullscreen_video_active:
            host.set_visible(False)
        self._surface_hosts[int(dialog_id)] = host

        def attach():
            if self._unloading or self._surface_hosts.get(int(dialog_id)) is not host:
                host.close()
                return
            try:
                host.attach()
            except Exception as error:
                self.log_exception("GPU chat host attach failed", error)
                if self._surface_hosts.get(int(dialog_id)) is host:
                    self._surface_hosts.pop(int(dialog_id), None)
                host.close()
        run_on_ui_thread(attach)

    def _release_chat_surface(self, dialog_id):
        host = self._surface_hosts.pop(int(dialog_id), None)
        if host is not None:
            host.close()

    def _active_fragment_for_dialog(self, dialog_id):
        try:
            fragment = get_last_fragment()
            if (fragment is not None
                    and str(fragment.getClass().getSimpleName()) == "ChatActivity"
                    and self._dialog_id(fragment) == int(dialog_id)):
                return fragment
        except Exception:
            pass
        return None

    def _activate_chat_asset(self, dialog_id, fragment=None):
        dialog_id = int(dialog_id)
        if self.asset_client is None or self.assignment_store is None:
            return
        asset_id = self.assignment_store.resolve(dialog_id)
        if asset_id is None:
            self.asset_client.remove(dialog_id)
            self._release_chat_surface(dialog_id)
            self.log("Asset cache: no wallpaper assigned for dialog=%d" % dialog_id)
            return
        source = self.source_catalog.get(asset_id) if self.source_catalog is not None else None
        if source is None:
            self.log("Asset cache source missing from MediaSourceCatalog: dialog=%d asset=%s" % (
                dialog_id, str(asset_id)
            ))
            self.asset_client.remove(dialog_id)
            self._release_chat_surface(dialog_id)
            return
        if source.get("kind") == "video":
            self.asset_client.remove(dialog_id)
            self.log("MP4 wallpaper assignment active: dialog=%d source=%s" % (
                dialog_id, str(asset_id)
            ))
            fragment = fragment or self._active_fragment_for_dialog(dialog_id)
            if fragment is not None:
                self._ensure_chat_surface(fragment, dialog_id, asset_id)
            else:
                host = self._surface_hosts.get(dialog_id)
                if host is not None:
                    host.set_asset(asset_id)
            return
        try:
            source_path = self._absolute_source_path(source["relative_path"])
        except Exception as error:
            self.log_exception("media source path validation failed", error)
            self.asset_client.remove(dialog_id)
            self._release_chat_surface(dialog_id)
            return
        if not os.path.isfile(source_path):
            self.log("Media source file is missing: source=%s" % str(asset_id))
            self.asset_client.remove(dialog_id)
            self._release_chat_surface(dialog_id)
            return
        binding = self.asset_client.activate(dialog_id, asset_id)
        state_value = self.asset_client.state(dialog_id)
        if state_value == 0:
            decoder = self._create_bitmap_decoder(dialog_id, asset_id, source_path)
            accepted = self.asset_client.preload(
                dialog_id, asset_id, decoder,
                EngineAssetCacheClient.PRIORITY_IMMEDIATE,
            )
            state_value = self.asset_client.state(dialog_id)
            if not accepted:
                self.log("Asset Cache rejected static image preload: dialog=%d source=%s" % (
                    dialog_id, str(asset_id)
                ))
        state_name = EngineAssetCacheClient.STATE_NAMES.get(state_value, "unknown")
        if state_value == 3:
            bitmap = self.asset_client.get(dialog_id)
            if bitmap is None:
                self.log("Asset Cache reports prepared but returned no Bitmap: source=%s" % str(asset_id))
            else:
                self.log("Static image prepared in Engine Asset Cache: dialog=%d source=%s size=%dx%d" % (
                    dialog_id, str(asset_id), int(bitmap.getWidth()), int(bitmap.getHeight())
                ))
        elif state_value == 4:
            self.log("Static image preparation failed: source=%s reason=%s" % (
                str(asset_id), str(self.asset_client.failure(dialog_id))
            ))
        else:
            self.log("Static image preparation state: dialog=%d source=%s state=%s" % (
                dialog_id, str(asset_id), state_name
            ))
        self.log(
            "Asset cache active: dialog=%d asset=%s state=%s generation=%d lease=%d" % (
                dialog_id, str(asset_id), state_name,
                binding["generation"], binding["lease"],
            )
        )
        fragment = fragment or self._active_fragment_for_dialog(dialog_id)
        if fragment is not None:
            self._ensure_chat_surface(fragment, dialog_id, asset_id)
        else:
            host = self._surface_hosts.get(dialog_id)
            if host is not None:
                host.set_asset(asset_id)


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

    def set_global_assignment(self, asset_id):
        if self.assignment_store is None:
            raise RuntimeError("AssignmentStore is not initialized")
        if asset_id is not None and (self.source_catalog is None or self.source_catalog.get(asset_id) is None):
            raise ValueError("Global assignment must reference an imported MediaSourceCatalog entry")
        self.assignment_store.set_global(asset_id)
        self.log("Assignment changed: global=%s" % (str(asset_id) if asset_id else "none"))
        active_dialog = self.chat_registry.snapshot()["active_dialog"]
        if active_dialog is not None:
            self._activate_chat_asset(active_dialog)

    def set_chat_assignment(self, dialog_id, asset_id):
        if self.assignment_store is None:
            raise RuntimeError("AssignmentStore is not initialized")
        if self.source_catalog is None or self.source_catalog.get(asset_id) is None:
            raise ValueError("Chat assignment must reference an imported MediaSourceCatalog entry")
        self.assignment_store.set_chat(dialog_id, asset_id)
        self.log("Assignment changed: dialog=%d asset=%s" % (int(dialog_id), asset_id))
        if self.chat_registry.snapshot()["active_dialog"] == int(dialog_id):
            self._activate_chat_asset(dialog_id)

    def clear_chat_assignment(self, dialog_id):
        if self.assignment_store is None:
            raise RuntimeError("AssignmentStore is not initialized")
        self.assignment_store.clear_chat(dialog_id)
        self.log("Assignment override cleared: dialog=%d" % int(dialog_id))
        if self.chat_registry.snapshot()["active_dialog"] == int(dialog_id):
            self._activate_chat_asset(dialog_id)

    def _selected_media_source(self):
        source_id = str(self.get_setting("selected_media_source_id_v1", "") or "")
        if not source_id or self.source_catalog is None:
            return None
        source = self.source_catalog.get(source_id)
        if source is None:
            self.log("Selected media source is no longer in the catalog: " + source_id)
            return None
        return source

    def _select_media_source(self, source_id):
        source = self.source_catalog.get(source_id) if self.source_catalog is not None else None
        if source is None:
            self.log("Cannot select missing media source: " + str(source_id))
            return False
        self.set_setting("selected_media_source_id_v1", str(source_id))
        self.log("Selected media source: %s (%s)" % (str(source_id), source["display_name"]))
        try:
            jclass("android.widget.Toast").makeText(
                self.ctx, "Выбрано: " + str(source["display_name"]), 0
            ).show()
        except Exception:
            pass
        return True

    def _show_media_source_selector(self, assignment_target=None):
        sources = self.source_catalog.list_sources() if self.source_catalog is not None else []
        if not sources:
            self.log("Media source selector opened with an empty catalog")
            try:
                jclass("android.widget.Toast").makeText(self.ctx, "Медиатека пуста", 0).show()
            except Exception:
                pass
            return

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
                    activity = jclass("org.telegram.ui.LaunchActivity").instance
                if activity is None:
                    raise RuntimeError("Не удалось получить Activity для выбора изображения")

                labels = [
                    "%s · %dx%d · %s" % (
                        source["display_name"], source["width"], source["height"],
                        source["mime_type"]
                    )
                    for source in sources
                ]
                source_ids = [source["source_id"] for source in sources]
                builder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")(activity)
                builder.setTitle(
                    "Выбрать общие обои" if assignment_target == "global"
                    else "Выбрать обои для чата" if assignment_target is not None
                    else "Выбрать изображение"
                )
                callback = _SourcePickerDialogClick(self, source_ids, assignment_target)
                self._source_picker_callback = callback
                builder.setItems(jarray(jclass("java.lang.String"))(labels), callback)
                builder.setNegativeButton("Отмена", None)
                builder.show()
                self.log("Media source selector shown: sources=%d target=%s" % (
                    len(sources), str(assignment_target)
                ))
            except Exception as error:
                self.log_exception("show media source selector failed", error)
        run_on_ui_thread(show)

    def _current_chat_dialog_id(self):
        try:
            fragment = get_last_fragment()
            if fragment is not None and str(fragment.getClass().getSimpleName()) == "ChatActivity":
                dialog_id = int(fragment.getDialogId())
                return dialog_id if dialog_id != 0 else None
        except Exception as error:
            self.log("Current chat lookup failed: " + str(error))
        state = self.chat_registry.snapshot()
        return state["active_dialog"] if state["active_dialog"] is not None else state["last_dialog"]

    def _register_chat_menu_item(self):
        """Expose the Consumer in Telegram's native per-chat three-dot action menu."""
        try:
            from base_plugin import MenuItemData, MenuItemType

            def on_click(context):
                dialog_id = None
                try:
                    if isinstance(context, dict) and context.get("dialog_id") is not None:
                        dialog_id = int(context.get("dialog_id"))
                except Exception:
                    dialog_id = None
                if dialog_id is None:
                    dialog_id = self._current_chat_dialog_id()
                if dialog_id is None or int(dialog_id) == 0:
                    self.log("Chat action menu clicked without a resolvable dialog ID")
                    return
                run_on_ui_thread(lambda: self.open_chat_menu(int(dialog_id)))

            try:
                item = MenuItemData(
                    menu_type=MenuItemType.CHAT_ACTION_MENU,
                    text="Живые обои",
                    on_click=on_click,
                    item_id="chat_live_wallpapers_next_menu",
                    icon="msg_photos",
                )
            except TypeError:
                item = MenuItemData(
                    menu_type=MenuItemType.CHAT_ACTION_MENU,
                    text="Живые обои",
                    on_click=on_click,
                )
            self._chat_menu_item = item
            self.add_menu_item(item)
            self._chat_menu_registered = True
            self.log("Chat action menu item registered: Живые обои")
            return True
        except Exception as error:
            self._chat_menu_registered = False
            self.log_exception("chat action menu registration failed", error)
            return False

    def _dialog_title(self, dialog_id):
        try:
            user_config = jclass("org.telegram.messenger.UserConfig")
            messages_controller = jclass("org.telegram.messenger.MessagesController")
            controller = messages_controller.getInstance(user_config.selectedAccount)
            if int(dialog_id) > 0:
                user = controller.getUser(jclass("java.lang.Long").valueOf(int(dialog_id)).longValue())
                if user is not None:
                    name = ((str(user.first_name or "")) + " " + (str(user.last_name or ""))).strip()
                    if name:
                        return name
            else:
                chat = controller.getChat(jclass("java.lang.Long").valueOf(-int(dialog_id)).longValue())
                if chat is not None and chat.title:
                    return str(chat.title)
        except Exception:
            pass
        return "ID " + str(int(dialog_id))

    def open_chat_menu(self, dialog_id):
        dialog_id = int(dialog_id)
        if dialog_id == 0:
            self.log("Refusing to open chat wallpaper menu for dialog_id=0")
            return
        override = self.assignment_store.get_chat_override(dialog_id)
        effective = self.assignment_store.resolve(dialog_id)
        source = self.source_catalog.get(effective) if effective and self.source_catalog is not None else None
        if override == ChatAssignmentStore.OFF:
            state = "отключены"
        elif override is not None:
            state = "индивидуальные"
        elif effective is not None:
            state = "общие"
        else:
            state = "не заданы"
        title = "Обои чата «%s» — %s" % (self._dialog_title(dialog_id), state)
        items = []
        items.append(("📁 Выбрать обои для этого чата", lambda d=dialog_id: self.open_media_picker(d)))
        items.append(("🎞️ Выбрать MP4 для этого чата", lambda d=dialog_id: self.open_media_picker(d, "video")))
        if override is not None:
            items.append(("↩️ Вернуть общие обои", lambda d=dialog_id: self._clear_chat_from_menu(d)))
        if override != ChatAssignmentStore.OFF:
            items.append(("🚫 Отключить обои в этом чате", lambda d=dialog_id: self._disable_chat_from_menu(d)))
        else:
            items.append(("▶️ Включить наследование общих обоев", lambda d=dialog_id: self._clear_chat_from_menu(d)))
        if source is not None:
            items.append(("Сейчас: " + str(source["display_name"]), lambda: None))
        self._show_action_menu(title, items)

    def _clear_chat_from_menu(self, dialog_id):
        self.clear_chat_assignment(dialog_id)
        jclass("android.widget.Toast").makeText(self.ctx, "Чат использует общие обои", 0).show()

    def _disable_chat_from_menu(self, dialog_id):
        self.assignment_store.set_chat(dialog_id, ChatAssignmentStore.OFF)
        self.log("Assignment changed from chat menu: dialog=%d state=off" % int(dialog_id))
        jclass("android.widget.Toast").makeText(self.ctx, "Обои отключены в этом чате", 0).show()
        if self.chat_registry.snapshot()["active_dialog"] == int(dialog_id) and self.asset_client is not None:
            self.asset_client.remove(dialog_id)

    def _show_action_menu(self, title, items):
        def show():
            try:
                fragment = get_last_fragment()
                activity = fragment.getParentActivity() if fragment is not None else None
                if activity is None:
                    activity = jclass("org.telegram.ui.LaunchActivity").instance
                if activity is None:
                    raise RuntimeError("Не удалось получить Activity для меню обоев")
                labels = [label for label, callback in items]
                callbacks = [callback for label, callback in items]
                builder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")(activity)
                builder.setTitle(title)
                # Keep the Java listener strongly referenced for the lifetime of the dialog.
                self._chat_menu_callback = _ActionMenuDialogClick(self, callbacks)
                builder.setItems(jarray(jclass("java.lang.String"))(labels), self._chat_menu_callback)
                builder.setNegativeButton("Отмена", None)
                builder.show()
                self.log("Chat wallpaper menu shown: entries=%d" % len(items))
            except Exception as error:
                self.log_exception("chat wallpaper menu display failed", error)
        run_on_ui_thread(show)

    def _assign_selected_globally(self):
        source = self._selected_media_source()
        if source is None:
            raise RuntimeError("Сначала выбери изображение в медиатеке")
        self.set_global_assignment(source["source_id"])

    def _assign_selected_to_last_chat(self):
        source = self._selected_media_source()
        if source is None:
            raise RuntimeError("Сначала выбери изображение в медиатеке")
        dialog_id = self.chat_registry.snapshot()["last_dialog"]
        if dialog_id is None:
            self.log("Cannot assign media source: no previously opened chat.")
            raise RuntimeError("Сначала открой чат, которому нужно назначить обои")
        self.set_chat_assignment(dialog_id, source["source_id"])
        self.log("Selected image assigned to last opened chat: dialog=%d" % int(dialog_id))

    def _remove_selected_media_source(self):
        source = self._selected_media_source()
        if source is None:
            raise RuntimeError("Сначала выбери изображение в медиатеке")
        source_id = source["source_id"]
        if not self._remove_media_source(source_id):
            raise RuntimeError("Источник не удалён: сначала сбрось его назначения")
        self.set_setting("selected_media_source_id_v1", "")
        self.log("Selected media source removed and selection cleared: " + str(source_id))

    def _make_source_action_handler(self, action):
        """Create a Text.on_click callback with the documented single-View signature."""
        def handle_click(view):
            self.log("Settings action clicked: %s" % str(action))
            try:
                if action == "import_picker":
                    self.open_media_picker("global")
                    return
                elif action == "import_video_picker":
                    self.open_media_picker("global", "video")
                    return
                elif action == "refresh_last_chat":
                    self._refresh_active_asset()
                    return
                elif action == "assign_global_selected":
                    self._assign_selected_globally()
                    message = "Изображение назначено глобально"
                elif action == "assign_last_chat_selected":
                    self._assign_selected_to_last_chat()
                    message = "Изображение назначено последнему открытому чату"
                elif action == "remove_selected":
                    self._remove_selected_media_source()
                    message = "Источник удалён"
                elif action == "clear_global":
                    self.set_global_assignment(None)
                    message = "Глобальное назначение сброшено"
                elif action == "clear_last_chat":
                    if not self._clear_last_chat_assignment():
                        raise RuntimeError("Нет ранее открытого чата")
                    message = "Назначение последнего чата сброшено"
                else:
                    raise ValueError("Unknown settings action: " + str(action))
                self.log("Settings action completed: %s" % str(action))
                jclass("android.widget.Toast").makeText(self.ctx, message, 0).show()
            except Exception as error:
                self.log_exception("settings action failed: " + str(action), error)
                try:
                    jclass("android.widget.Toast").makeText(
                        self.ctx, "Не удалось выполнить действие: " + str(error), 0
                    ).show()
                except Exception:
                    pass
        return handle_click

    def _media_settings_rows(self):
        # Keep settings action-oriented: no passive status rows or counters.
        return [
            Header(text="Общие обои (для всех чатов)"),
            Text(
                text="Выбрать общие обои",
                subtext="Выбор PNG/JPEG сразу применит файл и заменит предыдущие общие обои.",
                on_click=self._make_source_action_handler("import_picker"),
            ),
            Text(
                text="Выбрать общие MP4-обои",
                subtext="Импорт, проверка и назначение видео всем чатам через Engine Video Texture Bridge.",
                on_click=self._make_source_action_handler("import_video_picker"),
            ),
            Text(
                text="Сбросить общие обои",
                on_click=self._make_source_action_handler("clear_global"),
            ),
            Divider(),
            Header(text="Обои отдельных чатов"),
            Text(
                text="Индивидуальные обои выбираются в меню ⋮ → «Живые обои» нужного чата.",
            ),
        ]

    def _refresh_active_asset(self):
        state = self.chat_registry.snapshot()
        dialog_id = state["active_dialog"] if state["active_dialog"] is not None else state["last_dialog"]
        if dialog_id is None:
            self.log("Asset Cache refresh skipped: no previously opened chat.")
            return
        asset_id = self.assignment_store.resolve(dialog_id) if self.assignment_store is not None else None
        if asset_id is not None and self.asset_client is not None:
            if self.asset_client.state(dialog_id) == 4:
                self.asset_client.invalidate(asset_id)
                self.log("Retrying failed static image preparation: source=%s" % str(asset_id))
        self._activate_chat_asset(dialog_id)

    def _clear_last_chat_assignment(self):
        dialog_id = self.chat_registry.snapshot()["last_dialog"]
        if dialog_id is None:
            self.log("Cannot clear chat assignment: no previously opened chat.")
            return False
        self.clear_chat_assignment(dialog_id)
        return True

    def create_settings(self):
        self._settings_build_calls += 1
        self.log("create_settings entered: call=%d" % self._settings_build_calls)
        bubble_stats = (
            "вызовы %d · изменено %d · пропущено %d · ошибок %d"
            % (self._bubble_draw_calls, self._bubble_applied, self._bubble_skipped, self._bubble_errors)
        )
        rows = [
            Header(text="Chat Live Wallpapers"),
        ] + self._media_settings_rows() + [
            Divider(),
            Header(text="Панели сообщений"),
            Text(
                text="Прозрачность входящих: %d%%" % self._bubble_in_opacity,
                subtext="Ползунок с делениями от 20 до 100%.",
                on_click=lambda *args: self._show_bubble_opacity_dialog("in"),
            ),
            Text(
                text="Прозрачность исходящих: %d%%" % self._bubble_out_opacity,
                subtext="Ползунок с делениями от 20 до 100%.",
                on_click=lambda *args: self._show_bubble_opacity_dialog("out"),
            ),
            Text(
                text="Состояние отрисовки: " + ("перехват установлен" if self._bubble_hook_status else "перехват недоступен"),
                subtext=bubble_stats,
            ),
            Divider(),
            Header(text="Отладка и логи"),
            Text(
                text="Показать логи плагина",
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
            Text(text="Очистить логи",
                 on_click=lambda *args: self.clear_logs()),
            Divider(),
            Text("Consumer " + __version__ + " · " + __build_marker__),
            Text(
                text="Текущий этап: PNG/JPEG и Engine-backed MP4.",
                subtext="MP4 декодируется Engine Video Texture Bridge; размер выходной текстуры ограничен 2048 px.",
            ),
        ]
        self._settings_last_row_count = len(rows)
        bubble_labels = (
            "Прозрачность входящих: ",
            "Прозрачность исходящих: ",
            "Состояние отрисовки: ",
        )
        self._settings_last_bubble_row_count = sum(
            1 for row in rows
            if any(str(getattr(row, "text", "")).startswith(label) for label in bubble_labels)
        )
        self.log(
            "create_settings returned: rows=%d bubble_rows=%d expected_bubble_rows=3"
            % (self._settings_last_row_count, self._settings_last_bubble_row_count)
        )
        return rows


    def on_plugin_unload(self):
        self._unloading = True
        self._stop_round_video_diagnostics()
        with self._import_lock:
            self._import_generation += 1
        self.chat_registry.clear()
        self._fullscreen_video_active = False
        for dialog_id in list(self._surface_hosts.keys()):
            self._release_chat_surface(dialog_id)
        self._surface_hosts.clear()
        if self.asset_client is not None:
            self.asset_client.close()
            self.asset_client = None
        if self.engine_runtime is not None:
            try:
                self.engine_runtime.close()
                self.log("Typed Engine Runtime lease released.")
            except Exception as error:
                self.log_exception("Typed Engine Runtime lease release failed", error)
            self.engine_runtime = None
        self.assignment_store = None
        self.source_catalog = None
        self._source_picker_callback = None
        self._chat_menu_item = None
        self._chat_menu_callback = None
        self._chat_menu_registered = False
        self._picker_hooked_classes.clear()
        self._picker_hooks[:] = []
        self._bubble_hooks[:] = []
        self._bubble_factory_hooks[:] = []
        self._bubble_drawable_cache.clear()
        self._bubble_factory_hook_status = False
        self._bubble_factory_rounding_supported = False
        self._bubble_hook_status = False
        self._bubble_reflection_fields.clear()
        self.ctx = None
        self.log("Unloaded; Consumer Asset Cache assignments were released; Engine remains loaded and shared resources stay Engine-owned.")


__all__ = ["ChatLiveWallpapersNextPlugin"]
