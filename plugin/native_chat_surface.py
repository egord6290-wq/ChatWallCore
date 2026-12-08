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


_NativeSurfaceIface = jclass("android.view.SurfaceHolder$Callback")


class _NativeSurfaceCb(dynamic_proxy(_NativeSurfaceIface)):
    def __init__(self, wall):
        super().__init__()
        self.wall = wall

    def surfaceCreated(self, holder):
        try:
            self.wall.on_surface_created(holder.getSurface())
        except Exception as e:
            self.wall.log("native surfaceCreated: " + str(e))

    def surfaceChanged(self, holder, fmt, width, height):
        try:
            self.wall.on_surface_changed(int(width), int(height))
        except Exception as e:
            self.wall.log("native surfaceChanged: " + str(e))

    def surfaceDestroyed(self, holder):
        try:
            self.wall.on_surface_destroyed()
        except Exception as e:
            self.wall.log("native surfaceDestroyed: " + str(e))


class _NativeStillWall:
    """Static PNG/JPEG wallpaper rendered by ChatWallCore GLES into ChatActivity."""
    # build8: instrument post-layout bounds correction; preserve full viewport dimensions.
    def __init__(self, sig, path, dim, logger, plugin, matte=0):
        self.sig, self.path = sig, path
        self.dim, self.matte = int(dim), int(matte)
        self.log, self.plugin = logger, plugin
        self.root = self.box = self.view = self.holder = self.callback = None
        self.surface = None
        self.surface_valid = False
        self._attached = False
        self.active = True
        self.closed = False
        self.generation = 0
        self.renderer_id = int(plugin._native_call("create_renderer"))
        if self.renderer_id <= 0:
            raise RuntimeError("ChatWallCore createNativeRenderer returned 0")
        self.wallpaper_texture = self.white_texture = self.black_texture = 0
        self._lock = threading.RLock()
        self._render_lock = threading.Lock()
        self._layout_cb = None
        self._run_cb = None
        self.fit_tries = 0
        self._ops = queue.Queue()
        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()

    def _enqueue(self, fn, *args):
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

    def attach(self, root, index):
        ctx = root.getContext()
        FrameLayout = jclass("android.widget.FrameLayout")
        LP = jclass("android.widget.FrameLayout$LayoutParams")
        SurfaceView = jclass("android.view.SurfaceView")
        PixelFormat = jclass("android.graphics.PixelFormat")
        box = FrameLayout(ctx)
        box.setBackgroundColor(jclass("android.graphics.Color").BLACK)
        view = SurfaceView(ctx)
        view.setFocusable(False)
        view.setFocusableInTouchMode(False)
        view.setClickable(False)
        try:
            view.setZOrderOnTop(False)
            view.setZOrderMediaOverlay(False)
        except Exception:
            pass
        holder = view.getHolder()
        holder.setFormat(PixelFormat.OPAQUE)
        callback = _NativeSurfaceCb(self)
        holder.addCallback(callback)
        box.addView(view, LP(-1, -1))
        count = int(root.getChildCount())
        if index < 0 or index > count:
            index = 0
        root.addView(box, index, LP(-1, -1))
        self.root, self.box, self.view = root, box, view
        # Match the legacy ImageView host: Telegram's background container can
        # place a MATCH_PARENT sibling below the action bar instead of at (0,0).
        self._layout_cb = _LayoutCb(self)
        self._run_cb = _Run(self.fit)
        box.addOnLayoutChangeListener(self._layout_cb)
        self.holder, self.callback = holder, callback
        self._last_geometry = None
        self.log("Native chat host: SurfaceView inserted into ChatActivity background container")
        self._log_geometry("insert")

    def schedule_fit(self):
        if self.box is not None and self._run_cb is not None:
            self.box.post(self._run_cb)

    def fit(self):
        """Align the native host to the full ChatActivity background container."""
        box, root = self.box, self.root
        if box is None or root is None:
            return
        try:
            if not (int(box.getWidth()) and int(box.getHeight())):
                return
            loc = jarray(jint)(2)
            box.getLocationInWindow(loc)
            dx, dy = int(loc[0]), int(loc[1])
            if max(abs(dx), abs(dy)) < 2:
                self.fit_tries = 0
                return
            if self.fit_tries >= 20:
                return
            self.fit_tries += 1
            lp = box.getLayoutParams()
            before = (int(lp.leftMargin), int(lp.topMargin),
                      int(lp.rightMargin), int(lp.bottomMargin))
            parent = box.getParent()
            parent_loc = jarray(jint)(2)
            if parent is not None:
                parent.getLocationInWindow(parent_loc)
            # Compensate the complete window-space offset. Opposing margins
            # preserve the measured viewport size while moving its origin.
            lp.leftMargin = before[0] - dx
            lp.rightMargin = before[2] + dx
            lp.topMargin = before[1] - dy
            lp.bottomMargin = before[3] + dy
            after = (int(lp.leftMargin), int(lp.topMargin),
                     int(lp.rightMargin), int(lp.bottomMargin))
            self.log("native fit: attempt=%d offset=%d,%d parent=%s parentWindow=%d,%d "
                     "margins=%s->%s size=%dx%d" % (
                         self.fit_tries, dx, dy,
                         str(parent.getClass().getSimpleName()) if parent is not None else "None",
                         int(parent_loc[0]), int(parent_loc[1]), str(before), str(after),
                         int(box.getWidth()), int(box.getHeight())))
            box.setLayoutParams(lp)
        except Exception as e:
            self.log("native fit: " + str(e))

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
                "host=%s box=%s surface=%s decor=%s insets={%s} chain=[%s]"
                % (describe(self.root), describe(self.box), describe(self.view),
                   describe(decor), insets, " || ".join(chain))
            )
            if state != self._last_geometry:
                self._last_geometry = state
                self.log("Native geometry (%s): %s" % (reason, state))
        except Exception as e:
            self.log("Native geometry diagnostic failed: " + str(e))

    def _decode_bitmap(self):
        BitmapFactory = jclass("android.graphics.BitmapFactory")
        Options = jclass("android.graphics.BitmapFactory$Options")
        bounds = Options()
        bounds.inJustDecodeBounds = True
        BitmapFactory.decodeFile(self.path, bounds)
        sw, sh = int(bounds.outWidth), int(bounds.outHeight)
        if sw <= 0 or sh <= 0:
            raise RuntimeError("BitmapFactory could not read image bounds")
        sample = 1
        while max(sw // sample, sh // sample) > 4096 or (sw // sample) * (sh // sample) > 4 * 1024 * 1024:
            sample *= 2
        opts = Options()
        opts.inSampleSize = sample
        opts.inPreferredConfig = jclass("android.graphics.Bitmap$Config").ARGB_8888
        bitmap = BitmapFactory.decodeFile(self.path, opts)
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

    def _create_texture(self):
        Integer = jclass("java.lang.Integer")
        handle = int(self._future("create_texture", Integer(self.renderer_id)))
        if handle <= 0:
            raise RuntimeError("Native texture allocation returned 0")
        return handle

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
        bitmap = self._decode_bitmap()
        try:
            if generation != self.generation or self.closed:
                return False
            Integer = jclass("java.lang.Integer")
            Long = jclass("java.lang.Long")
            self.wallpaper_texture = self._create_texture()
            ok = bool(self._future("upload_bitmap", Integer(self.renderer_id),
                                   Long(self.wallpaper_texture), bitmap))
            if not ok:
                raise RuntimeError("Native Bitmap upload failed: " + str(self._invoke("last_error")))
            self.white_texture = self._create_texture()
            self.black_texture = self._create_texture()
            self._upload_solid(self.white_texture, (255, 255, 255, 0))
            self._upload_solid(self.black_texture, (0, 0, 0, 0))
            self.log("Native image uploaded: %dx%d ARGB_8888 -> RGBA8 GPU texture" %
                     (int(bitmap.getWidth()), int(bitmap.getHeight())))
            return True
        finally:
            try:
                bitmap.recycle()
            except Exception:
                pass

    def _render(self, generation):
        self._render_lock.acquire()
        try:
            if generation != self.generation or self.closed or not self.active or not self.surface_valid:
                return
            if self.wallpaper_texture <= 0 and not self._ensure_textures(generation):
                return
            matte = int(max(0, min(255, round(self.matte * 0.25 * 255.0 / 100.0))))
            dim = int(max(0, min(255, round(self.dim * 255.0 / 100.0))))
            self._upload_solid(self.white_texture, (255, 255, 255, matte))
            self._upload_solid(self.black_texture, (0, 0, 0, dim))
            Integer = jclass("java.lang.Integer")
            Float = jclass("java.lang.Float")
            Long = jclass("java.lang.Long")
            if not bool(self._future("frame_begin", Integer(self.renderer_id),
                                     Float(0), Float(0), Float(0), Float(1))):
                raise RuntimeError("Native frame begin failed: " + str(self._invoke("last_error")))
            try:
                if not bool(self._future("draw_fit", Integer(self.renderer_id), Long(self.wallpaper_texture),
                                         Float(0), Float(0), Float(1), Float(1), Float(0), Float(1), Integer(2))):
                    raise RuntimeError("Native COVER draw failed: " + str(self._invoke("last_error")))
                if matte:
                    self._future("draw_fit", Integer(self.renderer_id), Long(self.white_texture),
                                 Float(0), Float(0), Float(1), Float(1), Float(0), Float(1), Integer(0))
                if dim:
                    self._future("draw_fit", Integer(self.renderer_id), Long(self.black_texture),
                                 Float(0), Float(0), Float(1), Float(1), Float(0), Float(1), Integer(0))
            finally:
                presented = bool(self._future("frame_end", Integer(self.renderer_id)))
            if not presented:
                raise RuntimeError("Native frame present failed: " + str(self._invoke("last_error")))
            self.log("Native chat wallpaper frame presented: COVER + GPU dim/matte overlays")
        finally:
            self._render_lock.release()

    def _attach_worker(self, surface, generation):
        try:
            result = self._future("attach_surface", jclass("java.lang.Integer")(self.renderer_id), surface)
            if int(result or 0) <= 0:
                raise RuntimeError("nativeAttachSurface returned session 0")
            self._attached = True
            if generation != self.generation or self.closed or not self.active:
                self._detach_surface_worker()
                return
            self._render(generation)
        except Exception as e:
            self.log("Native chat renderer error: " + str(e))

    def on_surface_created(self, surface):
        with self._lock:
            if self.closed:
                return
            self.surface, self.surface_valid = surface, True
            self.generation += 1
            generation = self.generation
        self._enqueue(self._attach_worker, surface, generation)

    def on_surface_changed(self, width, height):
        self._log_geometry("surfaceChanged %dx%d" % (width, height))
        with self._lock:
            if self.closed or not self.surface_valid or not self.active:
                return
            generation = self.generation
        self._enqueue(self._render_worker, generation)

    def _render_worker(self, generation):
        try:
            self._render(generation)
        except Exception as e:
            self.log("Native redraw error: " + str(e))

    def on_surface_destroyed(self):
        with self._lock:
            if self.closed:
                return
            self.surface_valid, self.surface = False, None
            self.generation += 1
        self._enqueue(self._detach_surface_worker)

    def _detach_surface_worker(self):
        if not self._attached:
            return
        try:
            self._future("detach_surface", jclass("java.lang.Integer")(self.renderer_id))
        except Exception as e:
            self.log("Native surface detach: " + str(e))
        self._attached = False
        self.wallpaper_texture = self.white_texture = self.black_texture = 0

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
        threading.Thread(target=self._render_worker, args=(generation,), daemon=True).start()

    def pause(self):
        self.active = False
        with self._lock:
            self.surface_valid, self.surface = False, None
            self.generation += 1
        # The single host worker serializes detach before a later resume/reattach.
        self._enqueue(self._detach_surface_worker)

    def resume(self):
        self.active = True
        try:
            if self.holder is not None and bool(self.holder.getSurface().isValid()):
                self.on_surface_created(self.holder.getSurface())
        except Exception as e:
            self.log("Native resume: " + str(e))

    def detach(self):
        with self._lock:
            if self.closed:
                return
            self.closed, self.active, self.surface_valid = True, False, False
            self.generation += 1
        try:
            if self.holder is not None and self.callback is not None:
                self.holder.removeCallback(self.callback)
        except Exception:
            pass
        self._ops.put((self._destroy_renderer_worker, ()))
        self._ops.put(None)

    def _destroy_renderer_worker(self):
        try:
            self._invoke("destroy_renderer", jclass("java.lang.Integer")(self.renderer_id))
        except Exception as e:
            self.log("Native renderer destroy: " + str(e))
        try:
            if self.box is not None:
                parent = self.box.getParent()
                if parent is not None:
                    parent.removeView(self.box)
        except Exception as e:
            self.log("Native host view detach: " + str(e))
        self.root = self.box = self.view = self.holder = self.callback = None
