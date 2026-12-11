# Appended by package_chat_live_wallpapers.py. Native still-image chat SurfaceView host.
DEX_BEGIN = "# === CHATWALL DEX BEGIN ==="
DEX_END = "# === CHATWALL DEX END ==="
NATIVE_BEGIN = "# === CHATWALL NATIVE BEGIN ==="
NATIVE_END = "# === CHATWALL NATIVE END ==="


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


_TextureListenerIface = jclass("android.view.TextureView$SurfaceTextureListener")
_NativeLayoutIface = jclass("android.view.View$OnLayoutChangeListener")
_AssetCallableIface = jclass("java.util.concurrent.Callable")


def _asset_cache_key_for_path(path):
    try:
        canonical = os.path.realpath(str(path))
        stat = os.stat(canonical)
        modified = getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1000000000))
        return "still:%s:%d:%d" % (canonical, int(stat.st_size), int(modified))
    except Exception:
        return None


def _decode_asset_bitmap(path):
    BitmapFactory = jclass("android.graphics.BitmapFactory")
    Options = jclass("android.graphics.BitmapFactory$Options")
    bounds = Options()
    bounds.inJustDecodeBounds = True
    BitmapFactory.decodeFile(path, bounds)
    sw, sh = int(bounds.outWidth), int(bounds.outHeight)
    if sw <= 0 or sh <= 0:
        raise RuntimeError("BitmapFactory could not read image bounds")
    sample = 1
    while max(sw // sample, sh // sample) > 4096 or (sw // sample) * (sh // sample) > 4 * 1024 * 1024:
        sample *= 2
    opts = Options()
    opts.inSampleSize = sample
    opts.inPreferredConfig = jclass("android.graphics.Bitmap$Config").ARGB_8888
    bitmap = BitmapFactory.decodeFile(path, opts)
    if bitmap is None:
        raise RuntimeError("BitmapFactory.decodeFile returned null")
    w, h, size = int(bitmap.getWidth()), int(bitmap.getHeight()), int(bitmap.getByteCount())
    if w <= 0 or h <= 0 or w > 4096 or h > 4096 or size > 16 * 1024 * 1024:
        try:
            bitmap.recycle()
        except Exception:
            pass
        raise RuntimeError("Decoded image exceeds 4096px / 16 MiB RGBA limits")
    return bitmap


class _AssetBitmapDecoder(dynamic_proxy(_AssetCallableIface)):
    def __init__(self, path):
        super().__init__()
        self.path = str(path)

    def call(self):
        return _decode_asset_bitmap(self.path)

# Small process-wide CPU bitmap cache. GPU texture handles remain renderer-owned.
_NATIVE_BITMAP_CACHE = {}
_NATIVE_BITMAP_CACHE_LOCK = threading.RLock()
_NATIVE_BITMAP_CACHE_BYTES = 0
_NATIVE_BITMAP_CACHE_LIMIT = 32 * 1024 * 1024


def _native_bitmap_cache_key(path):
    try:
        canonical = os.path.realpath(str(path))
        stat = os.stat(canonical)
        modified = getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1000000000))
        return (canonical, int(stat.st_size), int(modified))
    except Exception:
        return None


def _native_bitmap_cache_get(key):
    if key is None:
        return None
    with _NATIVE_BITMAP_CACHE_LOCK:
        entry = _NATIVE_BITMAP_CACHE.pop(key, None)
        if entry is None:
            return None
        _NATIVE_BITMAP_CACHE[key] = entry
        return entry[0]


def _native_bitmap_cache_put(key, bitmap):
    global _NATIVE_BITMAP_CACHE_BYTES
    if key is None or bitmap is None:
        return False
    try:
        size = int(bitmap.getByteCount())
    except Exception:
        return False
    if size <= 0 or size > _NATIVE_BITMAP_CACHE_LIMIT:
        return False
    with _NATIVE_BITMAP_CACHE_LOCK:
        previous = _NATIVE_BITMAP_CACHE.pop(key, None)
        if previous is not None:
            _NATIVE_BITMAP_CACHE_BYTES -= previous[1]
        _NATIVE_BITMAP_CACHE[key] = (bitmap, size)
        _NATIVE_BITMAP_CACHE_BYTES += size
        while _NATIVE_BITMAP_CACHE_BYTES > _NATIVE_BITMAP_CACHE_LIMIT and _NATIVE_BITMAP_CACHE:
            old_key = next(iter(_NATIVE_BITMAP_CACHE))
            old_bitmap, old_size = _NATIVE_BITMAP_CACHE.pop(old_key)
            _NATIVE_BITMAP_CACHE_BYTES -= old_size
    return True


def _invalidate_native_bitmap_cache(path):
    global _NATIVE_BITMAP_CACHE_BYTES
    try:
        canonical = os.path.realpath(str(path))
    except Exception:
        return
    with _NATIVE_BITMAP_CACHE_LOCK:
        for key in list(_NATIVE_BITMAP_CACHE):
            if key[0] == canonical:
                bitmap, size = _NATIVE_BITMAP_CACHE.pop(key)
                _NATIVE_BITMAP_CACHE_BYTES -= size


class _NativeTextureCb(dynamic_proxy(_TextureListenerIface)):
    def __init__(self, wall):
        super().__init__()
        self.wall = wall

    def onSurfaceTextureAvailable(self, surface_texture, width, height):
        try:
            self.wall.on_texture_available(surface_texture, int(width), int(height))
        except Exception as e:
            self.wall.log("native TextureView available: " + str(e))

    def onSurfaceTextureSizeChanged(self, surface_texture, width, height):
        try:
            self.wall.on_texture_size_changed(surface_texture, int(width), int(height))
        except Exception as e:
            self.wall.log("native TextureView sizeChanged: " + str(e))

    def onSurfaceTextureDestroyed(self, surface_texture):
        try:
            self.wall.on_texture_destroyed(surface_texture)
        except Exception as e:
            self.wall.log("native TextureView destroyed: " + str(e))
        return False

    def onSurfaceTextureUpdated(self, surface_texture):
        pass


class _NativeLayoutCb(dynamic_proxy(_NativeLayoutIface)):
    def __init__(self, wall):
        super().__init__()
        self.wall = wall

    def onLayoutChange(self, view, left, top, right, bottom,
                       old_left, old_top, old_right, old_bottom):
        try:
            self.wall.fit()
        except Exception as e:
            self.wall.log("native TextureView layout fit: " + str(e))


class _NativeStillWall:
    """Static PNG/JPEG wallpaper rendered by ChatWallCore GLES through TextureView."""
    # build12: TextureView is sized and positioned from Telegram backgroundView.
    def __init__(self, sig, path, dim, logger, plugin, matte=0, owner_id=None):
        self.sig, self.path = sig, path
        self.dim, self.matte = int(dim), int(matte)
        self.log, self.plugin = logger, plugin
        self.root = self.box = self.view = self.callback = self.layout_callback = None
        self.anchor = self.anchor_callback = None
        self.surface = self.surface_texture = None
        self._attached_surface = None
        self._surface_texture_to_release = None
        self.surface_valid = False
        self._attached = False
        self.active = True
        self.closed = False
        self.generation = 0
        self.renderer_id = int(plugin._native_call("create_renderer"))
        if self.renderer_id <= 0:
            raise RuntimeError("ChatWallCore createNativeRenderer returned 0")
        self.wallpaper_texture = self.overlay_texture = 0
        self._lock = threading.RLock()
        self._render_lock = threading.Lock()
        self._diag_seq = 0
        self.owner_id = int(owner_id) if owner_id is not None else -1
        self._perf_first_frame_logged = False
        self._perf_attach_at = None
        self._perf_decode_ms = -1
        self._perf_upload_ms = -1
        self._perf_bitmap_prepare_ms = -1
        self._perf_gpu_upload_wait_ms = -1
        self._perf_blur_ms = 0
        self._perf_bitmap_cache = "none"
        self._perf_texture_alloc_ms = 0
        self._perf_overlay_upload_ms = 0
        self._perf_overlay_draw_ms = 0
        self._ops = queue.Queue()
        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()

    def _diag_token(self, value):
        if value is None:
            return "none"
        try:
            return str(int(jclass("java.lang.System").identityHashCode(value)))
        except Exception:
            return str(id(value))

    def _diag(self, event, **fields):
        # Event-only trace: no per-frame/per-poll logging and no lifecycle mutation.
        self._diag_seq += 1
        with self._lock:
            generation = self.generation
            active, closed, valid = self.active, self.closed, self.surface_valid
            surface = self.surface
            texture = self.surface_texture
            attached_surface = self._attached_surface
        try:
            queued = self._ops.qsize()
        except Exception:
            queued = -1
        extras = " ".join("%s=%r" % (key, fields[key]) for key in sorted(fields))
        self.log(
            "SURFACE[%04d] event=%s chat=%d renderer=%d generation=%d "
            "active=%d closed=%d valid=%d attached=%d surface=%s "
            "attached_surface=%s texture=%s queued=%d thread=%s%s" %
            (self._diag_seq, event, self.owner_id, self.renderer_id, generation,
             int(bool(active)), int(bool(closed)), int(bool(valid)), int(bool(self._attached)),
             self._diag_token(surface), self._diag_token(attached_surface),
             self._diag_token(texture), queued, threading.current_thread().name,
             (" " + extras) if extras else "")
        )

    def _enqueue(self, fn, *args):
        # Serialize the closed check with detach(): no operation may slip
        # behind the worker's shutdown sentinel after renderer teardown.
        with self._lock:
            if not self.closed:
                self._ops.put((fn, args))

    def _worker_loop(self):
        while True:
            item = self._ops.get()
            if item is None:
                return
            fn, args = item
            try:
                fn(*args)
            except Exception as e:
                self._diag("worker-operation-error", operation=getattr(fn, "__name__", str(fn)), error=str(e))
                self.log("Native host worker error: " + str(e))

    def _invoke(self, name, *args):
        method = self.plugin._native_api.get(name)
        if method is None:
            raise RuntimeError("Missing native bridge method: " + name)
        return method.invoke(None, *args)

    def _future(self, name, *args):
        future = self._invoke(name, *args)
        if future is None:
            raise RuntimeError("Native operation returned no Future: " + name)
        return future.get()

    def attach(self, root, index, anchor=None):
        ctx = root.getContext()
        FrameLayout = jclass("android.widget.FrameLayout")
        LP = jclass("android.widget.FrameLayout$LayoutParams")
        TextureView = jclass("android.view.TextureView")
        box = FrameLayout(ctx)
        box.setBackgroundColor(jclass("android.graphics.Color").BLACK)
        view = TextureView(ctx)
        view.setOpaque(True)
        view.setFocusable(False)
        view.setFocusableInTouchMode(False)
        view.setClickable(False)
        callback = _NativeTextureCb(self)
        view.setSurfaceTextureListener(callback)
        box.addView(view, LP(-1, -1))
        count = int(root.getChildCount())
        if index < 0 or index > count:
            index = 0
        root.addView(box, index, LP(-1, -1))
        self.root, self.box, self.view = root, box, view
        self.anchor = anchor
        self.callback = callback
        self.layout_callback = _NativeLayoutCb(self)
        box.addOnLayoutChangeListener(self.layout_callback)
        if anchor is not None:
            try:
                if anchor.getParent() is root:
                    anchor.addOnLayoutChangeListener(self.layout_callback)
                else:
                    self.log("Native anchor rejected: backgroundView parent differs from overlay parent")
                    self.anchor = None
            except Exception as e:
                self.log("Native anchor listener failed: " + str(e))
                self.anchor = None
        self._last_geometry = None
        self._last_anchor_state = None
        self._hierarchy_logged = False
        self.log("Native chat host: TextureView inserted; anchor=%s" %
                 ("backgroundView" if self.anchor is not None else "parent fallback"))
        self._diag("host-attached", child_index=index, child_count=count,
                   anchor=("backgroundView" if self.anchor is not None else "fallback"))
        self._log_geometry("insert")
        self.fit()

    def _log_hierarchy(self):
        """One-shot post-layout view tree snapshot to identify the opaque chat header."""
        if getattr(self, "_hierarchy_logged", False) or self.root is None:
            return
        if int(self.root.getWidth()) <= 0 or int(self.root.getHeight()) <= 0:
            return
        self._hierarchy_logged = True
        rows = []
        def walk(view, depth):
            if view is None or len(rows) >= 100 or depth > 5:
                return
            try:
                cls = str(view.getClass().getName())
                bounds = "%d,%d,%d,%d" % (int(view.getLeft()), int(view.getTop()),
                                           int(view.getRight()), int(view.getBottom()))
                size = "%dx%d" % (int(view.getWidth()), int(view.getHeight()))
                visibility = int(view.getVisibility())
                alpha = float(view.getAlpha())
                vid = int(view.getId())
                id_name = ""
                if vid > 0:
                    try:
                        id_name = str(view.getResources().getResourceEntryName(vid))
                    except Exception:
                        id_name = str(vid)
                bg = view.getBackground()
                bg_name = "none" if bg is None else str(bg.getClass().getName())
                rows.append("%s%s size=%s bounds=%s vis=%d alpha=%.2f id=%s bg=%s" %
                            ("  " * depth, cls, size, bounds, visibility, alpha, id_name, bg_name))
                try:
                    count = int(view.getChildCount())
                except Exception:
                    count = 0
                for index in range(min(count, 30)):
                    walk(view.getChildAt(index), depth + 1)
            except Exception as e:
                rows.append("%s<view diagnostic error: %s>" % ("  " * depth, str(e)))
        walk(self.root, 0)
        self.log("Native chat view tree (post-layout): " + " || ".join(rows))

    def fit(self):
        """Match the native host to Telegram backgroundView in shared parent coordinates."""
        box, root, anchor = self.box, self.root, self.anchor
        if box is None or root is None:
            return
        if anchor is None:
            self._log_hierarchy()
            return
        try:
            if anchor.getParent() is not root:
                self.log("Native anchor detached or reparented; waiting for a valid Telegram backgroundView")
                return
            width, height = int(anchor.getWidth()), int(anchor.getHeight())
            if width <= 0 or height <= 0:
                return

            FrameLP = jclass("android.widget.FrameLayout$LayoutParams")
            Gravity = jclass("android.view.Gravity")
            lp = box.getLayoutParams()
            if lp is None:
                lp = FrameLP(width, height)
                box.setLayoutParams(lp)
            changed = (
                int(lp.width) != width or int(lp.height) != height or
                int(lp.leftMargin) != 0 or int(lp.topMargin) != 0 or
                int(lp.rightMargin) != 0 or int(lp.bottomMargin) != 0 or
                int(lp.gravity) != (Gravity.TOP | Gravity.LEFT)
            )
            if changed:
                lp.width, lp.height = width, height
                lp.setMargins(0, 0, 0, 0)
                lp.gravity = Gravity.TOP | Gravity.LEFT
                box.setLayoutParams(lp)

            # ChatActivityFragmentView applies its own content top offset to generic
            # children. Align against Telegram's real full-screen BackgroundView
            # in the same parent coordinate space instead of guessing pixel margins.
            target_x = float(anchor.getX())
            target_y = float(anchor.getY())
            box.setTranslationX(target_x - float(box.getLeft()))
            box.setTranslationY(target_y - float(box.getTop()))
            box.setScaleX(float(anchor.getScaleX()))
            box.setScaleY(float(anchor.getScaleY()))
            box.setRotation(float(anchor.getRotation()))
            box.setPivotX(float(anchor.getPivotX()))
            box.setPivotY(float(anchor.getPivotY()))

            state = (target_x, target_y, width, height, float(anchor.getScaleX()),
                     float(anchor.getScaleY()), float(anchor.getRotation()),
                     int(box.getLeft()), int(box.getTop()))
            if state != self._last_anchor_state:
                self._last_anchor_state = state
                self.log("Native anchor match: BackgroundView target=%.1f,%.1f size=%dx%d "
                         "hostLayout=%d,%d translation=%.1f,%.1f scale=%.3f,%.3f rotation=%.2f" %
                         (target_x, target_y, width, height,
                          int(box.getLeft()), int(box.getTop()),
                          float(box.getTranslationX()), float(box.getTranslationY()),
                          float(anchor.getScaleX()), float(anchor.getScaleY()),
                          float(anchor.getRotation())))
                self._log_geometry("anchor-match")
        except Exception as e:
            self.log("native anchor match failed: " + str(e))

    def on_texture_available(self, surface_texture, width, height):
        self.surface_texture = surface_texture
        self._diag("texture-available", width=width, height=height,
                   texture=self._diag_token(surface_texture))
        self._create_surface_wrapper(surface_texture, width, height)

    def on_texture_size_changed(self, surface_texture, width, height):
        self.surface_texture = surface_texture
        self._diag("texture-size-changed", width=width, height=height,
                   texture=self._diag_token(surface_texture))
        self._log_geometry("textureSizeChanged %dx%d" % (width, height))
        try:
            surface_texture.setDefaultBufferSize(max(1, width), max(1, height))
        except Exception as e:
            self.log("Native TextureView buffer resize: " + str(e))
        with self._lock:
            if self.closed or not self.surface_valid or not self.active:
                return
            generation = self.generation
        self._enqueue(self._render_worker, generation)

    def _create_surface_wrapper(self, surface_texture, width, height):
        try:
            Surface = jclass("android.view.Surface")
            surface_texture.setDefaultBufferSize(max(1, int(width)), max(1, int(height)))
            surface = Surface(surface_texture)
            self.log("Native TextureView Surface wrapper created: %dx%d" % (width, height))
            self._diag("surface-wrapper-created", width=width, height=height,
                       wrapper=self._diag_token(surface), texture=self._diag_token(surface_texture))
            self.on_surface_created(surface)
        except Exception as e:
            self._diag("surface-wrapper-create-error", width=width, height=height, error=str(e))
            self.log("Native TextureView Surface creation failed: " + str(e))

    def on_texture_destroyed(self, surface_texture=None):
        self._diag("texture-destroy-callback", texture=self._diag_token(surface_texture))
        with self._lock:
            if self.closed:
                return
            self.surface_valid = False
            self._surface_texture_to_release = surface_texture if surface_texture is not None else self.surface_texture
            self.surface_texture = None
            self.generation += 1
        self._diag("texture-invalidated")
        self._enqueue(self._detach_surface_worker, "texture-destroyed")

    def _log_geometry(self, reason):
        """Capture the full Android view-coordinate chain; diagnostics only."""

    def _log_geometry(self, reason):
        """Capture the full Android view-coordinate chain; diagnostics only."""
        try:
            def safe(call, fallback="?"):
                try:
                    return call()
                except Exception:
                    return fallback

            def describe(view):
                if view is None:
                    return "none"
                cls = safe(lambda: str(view.getClass().getName()), "<?>")
                screen = jarray(jint)([0, 0])
                window = jarray(jint)([0, 0])
                safe(lambda: view.getLocationOnScreen(screen))
                safe(lambda: view.getLocationInWindow(window))
                lp = safe(lambda: view.getLayoutParams(), None)
                margins = "-"
                if lp is not None:
                    margins = "%s,%s,%s,%s" % (
                        safe(lambda: int(lp.leftMargin), 0),
                        safe(lambda: int(lp.topMargin), 0),
                        safe(lambda: int(lp.rightMargin), 0),
                        safe(lambda: int(lp.bottomMargin), 0))
                matrix = safe(lambda: str(view.getMatrix().toShortString()), "?")
                return (
                    "%s size=%dx%d measured=%dx%d screen=%d,%d window=%d,%d "
                    "bounds=%d,%d,%d,%d xy=%.1f,%.1f trans=%.1f,%.1f "
                    "scroll=%d,%d pad=%d,%d,%d,%d margins=%s matrix=%s"
                ) % (
                    cls,
                    safe(lambda: int(view.getWidth()), 0),
                    safe(lambda: int(view.getHeight()), 0),
                    safe(lambda: int(view.getMeasuredWidth()), 0),
                    safe(lambda: int(view.getMeasuredHeight()), 0),
                    int(screen[0]), int(screen[1]), int(window[0]), int(window[1]),
                    safe(lambda: int(view.getLeft()), 0),
                    safe(lambda: int(view.getTop()), 0),
                    safe(lambda: int(view.getRight()), 0),
                    safe(lambda: int(view.getBottom()), 0),
                    safe(lambda: float(view.getX()), 0.0),
                    safe(lambda: float(view.getY()), 0.0),
                    safe(lambda: float(view.getTranslationX()), 0.0),
                    safe(lambda: float(view.getTranslationY()), 0.0),
                    safe(lambda: int(view.getScrollX()), 0),
                    safe(lambda: int(view.getScrollY()), 0),
                    safe(lambda: int(view.getPaddingLeft()), 0),
                    safe(lambda: int(view.getPaddingTop()), 0),
                    safe(lambda: int(view.getPaddingRight()), 0),
                    safe(lambda: int(view.getPaddingBottom()), 0),
                    margins, matrix
                )

            chain = []
            node = self.root
            for depth in range(8):
                if node is None:
                    break
                chain.append("#%d %s" % (depth, describe(node)))
                node = safe(lambda n=node: n.getParent(), None)
                if node is not None and not safe(lambda n=node: hasattr(n, "getLocationOnScreen"), False):
                    chain.append("#%d parent=%s" % (
                        depth + 1, safe(lambda n=node: str(n.getClass().getName()), "<?>")))
                    break

            decor = self.root.getRootView() if self.root is not None else None
            insets = "unavailable"
            if decor is not None:
                wi = safe(lambda: decor.getRootWindowInsets(), None)
                if wi is not None:
                    insets = "system=%s,%s,%s,%s stable=%s,%s,%s,%s" % (
                        safe(lambda: int(wi.getSystemWindowInsetLeft()), 0),
                        safe(lambda: int(wi.getSystemWindowInsetTop()), 0),
                        safe(lambda: int(wi.getSystemWindowInsetRight()), 0),
                        safe(lambda: int(wi.getSystemWindowInsetBottom()), 0),
                        safe(lambda: int(wi.getStableInsetLeft()), 0),
                        safe(lambda: int(wi.getStableInsetTop()), 0),
                        safe(lambda: int(wi.getStableInsetRight()), 0),
                        safe(lambda: int(wi.getStableInsetBottom()), 0))
            state = (
                "host=%s anchor=%s box=%s surface=%s decor=%s insets={%s} chain=[%s]"
                % (describe(self.root), describe(self.anchor), describe(self.box),
                   describe(self.view), describe(decor), insets, " || ".join(chain))
            )
            if state != self._last_geometry:
                self._last_geometry = state
                self.log("Native geometry (%s): %s" % (reason, state))
        except Exception as e:
            self.log("Native geometry diagnostic failed: " + str(e))

    def _decode_bitmap(self):
        return _decode_asset_bitmap(self.path)

    def _create_textures(self, count):
        Integer = jclass("java.lang.Integer")
        handles = self._future("create_textures", Integer(self.renderer_id), Integer(count))
        if handles is None:
            raise RuntimeError("Native texture batch allocation returned null")
        result = tuple(int(handles[i]) for i in range(count))
        if len(result) != count or any(handle <= 0 for handle in result):
            raise RuntimeError("Native texture batch allocation returned invalid handles")
        return result

    def _upload_solid(self, handle, rgba):
        ByteBuffer = jclass("java.nio.ByteBuffer")
        Integer = jclass("java.lang.Integer")
        Long = jclass("java.lang.Long")
        buffer = ByteBuffer.allocateDirect(4)
        for value in rgba:
            value = int(value)
            buffer.put(value if value < 128 else value - 256)
        buffer.flip()
        ok = bool(self._future("upload_texture", Integer(self.renderer_id), Long(handle),
                               buffer, Integer(1), Integer(1)))
        if not ok:
            raise RuntimeError("Native overlay upload failed: " + str(self._invoke("last_error")))

    def _ensure_textures(self, generation):
        decode_started = time.monotonic()
        cache_key = _native_bitmap_cache_key(self.path)
        engine_key = _asset_cache_key_for_path(self.path)
        bitmap = self.plugin._asset_get(engine_key, 1500) if engine_key else None
        engine_cache_hit = bitmap is not None
        if not engine_cache_hit:
            bitmap = _native_bitmap_cache_get(cache_key)
        local_cache_hit = bitmap is not None and not engine_cache_hit
        if bitmap is None:
            bitmap = self._decode_bitmap()
            _native_bitmap_cache_put(cache_key, bitmap)
        self._perf_decode_ms = int((time.monotonic() - decode_started) * 1000)
        self._perf_bitmap_cache = ("engine-hit" if engine_cache_hit else
                                   ("local-hit" if local_cache_hit else "miss"))
        self._diag("bitmap-ready", cache=self._perf_bitmap_cache,
                   elapsed_ms=self._perf_decode_ms,
                   width=int(bitmap.getWidth()), height=int(bitmap.getHeight()),
                   expected_generation=generation)
        if generation != self.generation or self.closed:
            return False
        Integer = jclass("java.lang.Integer")
        Long = jclass("java.lang.Long")
        texture_alloc_started = time.monotonic()
        (self.wallpaper_texture, self.overlay_texture) = self._create_textures(2)
        self._perf_texture_alloc_ms = int((time.monotonic() - texture_alloc_started) * 1000)
        # Bitmap conversion happens synchronously inside upload_bitmap before
        # its Future is returned; Future.get() then waits for queued GLES upload.
        upload_prepare_started = time.monotonic()
        upload_future = self._invoke("upload_bitmap", Integer(self.renderer_id),
                                     Long(self.wallpaper_texture), bitmap)
        self._perf_bitmap_prepare_ms = int((time.monotonic() - upload_prepare_started) * 1000)
        if upload_future is None:
            raise RuntimeError("Native Bitmap upload returned no Future")
        gpu_wait_started = time.monotonic()
        ok = bool(upload_future.get())
        self._perf_gpu_upload_wait_ms = int((time.monotonic() - gpu_wait_started) * 1000)
        self._perf_upload_ms = self._perf_bitmap_prepare_ms + self._perf_gpu_upload_wait_ms
        if not ok:
            raise RuntimeError("Native Bitmap upload failed: " + str(self._invoke("last_error")))
        if self.plugin._blur_enabled():
            radius = self.plugin._blur_radius_px()
            blur_started = time.monotonic()
            blurred = bool(self._future("blur_texture", Integer(self.renderer_id),
                                        Long(self.wallpaper_texture), Integer(radius)))
            self._perf_blur_ms = int((time.monotonic() - blur_started) * 1000)
            if blurred:
                self.log("Native Gaussian blur applied: separable GPU passes, radius=%d px" % radius)
            else:
                self.log("Native Gaussian blur failed; original image retained: " + str(self._invoke("last_error")))
        overlay_started = time.monotonic()
        self._upload_solid(self.overlay_texture, (255, 255, 255, 255))
        self._perf_overlay_upload_ms = int((time.monotonic() - overlay_started) * 1000)
        self.log("Native image uploaded: %dx%d ARGB_8888 -> RGBA8 GPU texture (%s cache)" %
                 (int(bitmap.getWidth()), int(bitmap.getHeight()), self._perf_bitmap_cache))
        return True

    def _render(self, generation):
        self._render_lock.acquire()
        try:
            if generation != self.generation or self.closed or not self.active or not self.surface_valid:
                return
            if self.wallpaper_texture <= 0 and not self._ensure_textures(generation):
                return
            matte = int(max(0, min(255, round(self.matte * 0.25 * 255.0 / 100.0))))
            dim = int(max(0, min(255, round(self.dim * 255.0 / 100.0))))
            Integer = jclass("java.lang.Integer")
            Float = jclass("java.lang.Float")
            Long = jclass("java.lang.Long")
            frame_begin_started = time.monotonic()
            if not bool(self._future("frame_begin", Integer(self.renderer_id),
                                     Float(0), Float(0), Float(0), Float(1))):
                raise RuntimeError("Native frame begin failed: " + str(self._invoke("last_error")))
            frame_begin_ms = int((time.monotonic() - frame_begin_started) * 1000)
            composition_started = time.monotonic()
            try:
                if not bool(self._future("draw_fit", Integer(self.renderer_id), Long(self.wallpaper_texture),
                                         Float(0), Float(0), Float(1), Float(1), Float(0), Float(1), Integer(2))):
                    raise RuntimeError("Native COVER draw failed: " + str(self._invoke("last_error")))
                overlay_draw_started = time.monotonic()
                if matte:
                    if not bool(self._future("draw_texture_tint", Integer(self.renderer_id),
                            Long(self.overlay_texture), Float(0), Float(0), Float(1), Float(1),
                            Float(0), Float(1), Float(1), Float(1), Float(1),
                            Float(matte / 255.0))):
                        raise RuntimeError("Native matte overlay draw failed: " + str(self._invoke("last_error")))
                if dim:
                    if not bool(self._future("draw_texture_tint", Integer(self.renderer_id),
                            Long(self.overlay_texture), Float(0), Float(0), Float(1), Float(1),
                            Float(0), Float(1), Float(0), Float(0), Float(0),
                            Float(dim / 255.0))):
                        raise RuntimeError("Native dim overlay draw failed: " + str(self._invoke("last_error")))
                overlay_draw_ms = int((time.monotonic() - overlay_draw_started) * 1000)
                self._perf_overlay_draw_ms = overlay_draw_ms
            finally:
                composition_ms = int((time.monotonic() - composition_started) * 1000)
                present_started = time.monotonic()
                presented = bool(self._future("frame_end", Integer(self.renderer_id)))
                present_ms = int((time.monotonic() - present_started) * 1000)
            if not presented:
                raise RuntimeError("Native frame present failed: " + str(self._invoke("last_error")))
            self.log("Native chat wallpaper frame presented: COVER + GPU dim/matte overlays")
            self._diag("frame-presented", expected_generation=generation,
                       first_frame=(not self._perf_first_frame_logged))
            if not self._perf_first_frame_logged:
                self._perf_first_frame_logged = True
                since_attach = -1 if self._perf_attach_at is None else int((time.monotonic() - self._perf_attach_at) * 1000)
                try:
                    bitmap_stage_stats = str(self._invoke("bitmap_upload_stats"))
                except Exception as stats_error:
                    bitmap_stage_stats = "bitmap_stages=unavailable(" + str(stats_error) + ")"
                self.log("PERF: native first frame decode=%dms bitmap_cache=%s bitmap_prepare=%dms "
                         "gpu_upload_wait=%dms bitmap_to_gpu=%dms texture_alloc=%dms overlay_upload=%dms overlay_draw=%dms "
                         "blur=%dms frame_begin=%dms composition=%dms first_present=%dms attach_to_present=%dms %s" %
                         (self._perf_decode_ms, self._perf_bitmap_cache,
                          self._perf_bitmap_prepare_ms, self._perf_gpu_upload_wait_ms, self._perf_upload_ms,
                          self._perf_texture_alloc_ms, self._perf_overlay_upload_ms, self._perf_overlay_draw_ms,
                          self._perf_blur_ms, frame_begin_ms, composition_ms, present_ms, since_attach,
                          bitmap_stage_stats))
        finally:
            self._render_lock.release()

    def _attach_worker(self, surface, generation):
        self._diag("attach-start", expected_generation=generation,
                   requested_surface=self._diag_token(surface))
        try:
            result = self._future("attach_surface", jclass("java.lang.Integer")(self.renderer_id), surface)
            if int(result or 0) <= 0:
                raise RuntimeError("nativeAttachSurface returned session 0")
            self._attached = True
            self._attached_surface = surface
            self._perf_attach_at = time.monotonic()
            self._diag("attach-complete", session=int(result),
                       attached_surface=self._diag_token(surface))
            if generation != self.generation or self.closed or not self.active:
                self._detach_surface_worker("stale-attach")
                return
            self._render(generation)
        except Exception as e:
            self._diag("attach-or-first-render-error", expected_generation=generation, error=str(e))
            self.log("Native chat renderer error: " + str(e))
            self._recover_lost_surface(generation, "attach-first-render-error")

    def on_surface_created(self, surface):
        self._diag("surface-created-callback", wrapper=self._diag_token(surface))
        with self._lock:
            if self.closed:
                try:
                    surface.release()
                except Exception:
                    pass
                return
            self.surface, self.surface_valid = surface, True
            self.generation += 1
            generation = self.generation
        self._diag("surface-created-accepted", expected_generation=generation,
                   wrapper=self._diag_token(surface))
        self._enqueue(self._attach_worker, surface, generation)

    def on_surface_changed(self, width, height):
        self._log_geometry("surfaceChanged %dx%d" % (width, height))
        with self._lock:
            if self.closed or not self.surface_valid or not self.active:
                return
            generation = self.generation
        self._enqueue(self._render_worker, generation)

    def _recover_lost_surface(self, generation, reason):
        if not self._attached or self._attached_surface is None:
            return False
        with self._lock:
            if (self.closed or not self.active or not self.surface_valid
                    or generation != self.generation):
                return False
            surface = self._attached_surface
        try:
            if not bool(surface.isValid()):
                self._diag("recovery-deferred", reason=reason, surface_valid=False)
                return False
            Integer = jclass("java.lang.Integer")
            state = int(self._future("session_state", Integer(self.renderer_id)))
            if state not in (1, 2):
                return False
            state_name = "surface-lost" if state == 1 else "context-lost"
            self._diag("recovery-start", reason=reason, failure=state_name,
                       surface=self._diag_token(surface))
            new_session = int(self._future(
                "recover_surface", Integer(self.renderer_id), surface) or 0)
            if new_session <= 0:
                # A zero result can mean either detach failed (old terminal session
                # is still owned) or the new attach failed (renderer now has no
                # session). Query the serialized renderer state before changing
                # Python's ownership flag so a later recovery attempt stays possible.
                try:
                    remaining_state = int(self._future(
                        "session_state", Integer(self.renderer_id)))
                except Exception as state_error:
                    remaining_state = -1
                    self._diag("recovery-state-query-error", error=str(state_error))
                # On a query error, fail closed: retain ownership and let a
                # later recovery attempt retry rather than issuing a duplicate attach.
                still_attached = remaining_state in (1, 2) or remaining_state < 0
                self._attached = still_attached
                if still_attached:
                    self._attached_surface = surface
                else:
                    self._attached_surface = None
                self.wallpaper_texture = self.overlay_texture = 0
                self._diag("recovery-attach-failed", failure=state_name,
                           remaining_state=remaining_state,
                           retryable=still_attached)
                return False
            # GPU handles belong to the old EGL context. Keep the CPU Bitmap cache,
            # but force all GPU resources to be recreated in the new session.
            self.wallpaper_texture = self.overlay_texture = 0
            self._attached = True
            self._attached_surface = surface
            self._perf_attach_at = time.monotonic()
            self._diag("recovery-complete", failure=state_name, session=new_session)
            self._render(generation)
            return True
        except Exception as e:
            self._diag("recovery-error", reason=reason, error=str(e))
            self.log("Native EGL recovery failed: " + str(e))
            return False

    def _render_worker(self, generation):
        with self._lock:
            can_attach = (not self.closed and self.active and self.surface_valid
                          and generation == self.generation and not self._attached)
            surface = self.surface
        if can_attach and surface is not None:
            self._attach_worker(surface, generation)
            return
        try:
            self._render(generation)
        except Exception as e:
            self._diag("render-error", expected_generation=generation, error=str(e))
            self.log("Native redraw error: " + str(e))
            self._recover_lost_surface(generation, "render-error")

    def on_surface_destroyed(self):
        self._diag("surface-destroyed-callback")
        with self._lock:
            if self.closed:
                return
            self.surface_valid = False
            self.generation += 1
        self._diag("surface-invalidated")
        self._enqueue(self._detach_surface_worker, "surface-destroyed")

    def _detach_surface_worker(self, reason="unspecified"):
        self._diag("detach-begin", reason=reason)
        if self._attached:
            try:
                self._future("detach_surface", jclass("java.lang.Integer")(self.renderer_id))
                self._diag("native-detach-complete", reason=reason)
            except Exception as e:
                self._diag("native-detach-error", reason=reason, error=str(e))
                self.log("Native surface detach: " + str(e))
            self._attached = False
        self.wallpaper_texture = self.overlay_texture = 0
        attached_surface, self._attached_surface = self._attached_surface, None
        if attached_surface is not None:
            try:
                attached_surface.release()
                self.log("Native TextureView Surface wrapper released")
            except Exception as e:
                self.log("Native TextureView Surface release: " + str(e))
            if self.surface is attached_surface:
                self.surface = None
        texture, self._surface_texture_to_release = self._surface_texture_to_release, None
        if texture is not None:
            try:
                texture.release()
                self.log("Native TextureView SurfaceTexture released")
            except Exception as e:
                self.log("Native TextureView SurfaceTexture release: " + str(e))
        self._diag("detach-complete", reason=reason)

    def update_dim(self, dim):
        self.dim = int(dim)
        self._schedule_redraw()

    def update_matte(self, matte):
        self.matte = int(matte)
        self._schedule_redraw()

    def _schedule_redraw(self):
        with self._lock:
            if self.closed or not self.surface_valid or not self.active:
                return
            generation = self.generation
        # Keep redraws on the same worker as attach/detach/destroy. A
        # detached render thread could otherwise call frame_end after the
        # native renderer has already been destroyed.
        self._enqueue(self._render_worker, generation)

    def pause(self):
        self._diag("pause-request")
        self.active = False
        with self._lock:
            self.surface_valid = False
            self.generation += 1
        self._diag("pause-invalidated")
        self._enqueue(self._detach_surface_worker, "pause")

    def resume(self):
        self.active = True
        self._diag("resume-request")
        try:
            if self.view is not None and bool(self.view.isAvailable()):
                surface_texture = self.view.getSurfaceTexture()
                if surface_texture is not None:
                    self._create_surface_wrapper(surface_texture, int(self.view.getWidth()),
                                                 int(self.view.getHeight()))
        except Exception as e:
            self.log("Native resume: " + str(e))

    def detach(self):
        self._diag("host-detach-request")
        with self._lock:
            if self.closed:
                return
            self.closed, self.active, self.surface_valid = True, False, False
            self.generation += 1
        try:
            if self.view is not None and self.callback is not None:
                self.view.setSurfaceTextureListener(None)
            if self.box is not None and self.layout_callback is not None:
                self.box.removeOnLayoutChangeListener(self.layout_callback)
            if self.anchor is not None and self.layout_callback is not None:
                self.anchor.removeOnLayoutChangeListener(self.layout_callback)
        except Exception:
            pass
        self._diag("host-detach-queued")
        self._ops.put((self._destroy_renderer_worker, ()))
        self._ops.put(None)

    def _destroy_renderer_worker(self):
        self._diag("renderer-destroy-begin")
        self._detach_surface_worker("renderer-destroy")
        texture, self._surface_texture_to_release = self._surface_texture_to_release, None
        if texture is None:
            texture = self.surface_texture
        self.surface_texture = None
        if texture is not None:
            try:
                texture.release()
            except Exception:
                pass
        try:
            self._invoke("destroy_renderer", jclass("java.lang.Integer")(self.renderer_id))
        except Exception as e:
            self.log("Native renderer destroy: " + str(e))
        # View hierarchy mutations must run on Android's UI thread. This
        # teardown worker owns EGL/native cleanup only; removing TextureView
        # here could race TextureView.destroyHardwareLayer during detach.
        box = self.box
        if box is not None:
            def remove_host_view():
                try:
                    parent = box.getParent()
                    if parent is not None:
                        parent.removeView(box)
                except Exception as e:
                    self.log("Native host view detach: " + str(e))
            try:
                run_on_ui_thread(remove_host_view)
            except Exception as e:
                self.log("Native host view detach scheduling: " + str(e))
        self.root = self.box = self.view = self.callback = self.layout_callback = None
