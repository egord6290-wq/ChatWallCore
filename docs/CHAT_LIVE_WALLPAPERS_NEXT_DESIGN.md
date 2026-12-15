# Chat Live Wallpapers Next — Architecture Contract

Status: staged Consumer implementation; legacy plugin and Engine remain independent.
Build target: `chat_live_wallpapers_next`
Base Engine line: `engine/forced-gles2-diagnostic-v1`
Runtime dependency: ChatWallEngine Runtime API v1
Legacy plugin: `plugin/chat_live_wallpapers.py` remains untouched and operational.

## 1. Scope and compatibility

This is a new implementation, not a migration or refactor of the legacy plugin. Legacy source may be inspected to inventory externally visible capabilities and compatibility expectations, but its implementation must not be copied into this Consumer.

The new plugin must preserve the established product capabilities unless a deliberate replacement is approved:

- global wallpaper assignment and reset;
- per-chat wallpaper assignment, listing and reset;
- enable/disable control;
- video and animated image playback (GIF and WebP);
- static PNG/JPEG wallpapers;
- dim and matte controls;
- Gaussian blur controls;
- glass bubble and chat-panel appearance, presets and preview;
- logs, compact/full export, clear and Engine status.

Feature parity is a product requirement, not a reason to preserve the old internal design.

## 2. Ownership boundaries

### ChatWallEngine owns

- DEX and native graphics payloads and their loading;
- EGL/GLES, renderer/session lifecycle and GPU resources;
- texture upload, draw, effects and compositing;
- the shared CPU-side Asset Cache Manager;
- Engine Runtime API and its compatibility contract.

### Consumer owns

- Telegram/ExteraGram chat lifecycle integration and UI hooks;
- global/per-chat wallpaper assignments and user settings;
- media source identity, URI/permission handling and decoding callables;
- mapping active chats to Consumer-owned renderer/texture resources;
- playback policy and pause/resume decisions;
- settings, preview, diagnostics and user-facing logs.

The Consumer must not embed Engine DEX/native payloads, load a second Engine copy, or call EGL/GLES directly. It must not duplicate Engine-owned cache, renderer, compositor or GPU resource management.

## 3. Runtime API contract

The Consumer resolves the already-loaded `chatwall_engine` module and calls `get_runtime_api()`. It requires `api_version == 1` and validates every method it intends to use before starting a session.

Runtime API v1 exposes three relevant surfaces:

- `native_api`: renderer, Surface, texture upload/draw, frame and cleanup operations;
- `asset_api`: shared CPU Asset Cache Manager operations;
- `video_api`: deprecated MediaPlayer compatibility bridge; new playback uses the lease-scoped typed Runtime facade.

No private Engine class or implementation detail may cross the plugin boundary beyond the documented Runtime API values.

### Asset Cache Manager usage

The current Engine line exposes:

- assignment: `assign(chat_id, cache_key) -> generation`;
- removal: `remove_assignment(chat_id)`;
- active lease: `activate(chat_id, generation) -> lease_token`;
- lease release: `deactivate(chat_id, generation, lease_token)`;
- preload: `preload(chat_id, key, generation, priority, decoder_callable)`;
- prepared asset lookup: `get(key)`;
- state/failure inspection: `state(key)`, `failure(key)`;
- invalidation and statistics: `invalidate(key)`, `stats()`.

The Engine cache is CPU-side and stores decoded/prepared assets; it does not own Consumer GPU textures. The Consumer must therefore:
1. namespace chat IDs and cache keys to avoid collisions with other Engine consumers;
2. submit decoding through the Engine preload queue with an appropriate priority;
3. acquire/release active leases using the exact generation and lease token;
4. upload a prepared Bitmap into its own renderer through `native_api`;
5. release its own GPU texture handles on chat switch, Surface loss, renderer teardown and unload;
6. never recycle or mutate a Bitmap while it may still be shared by the Engine cache or another subscriber.

The Consumer must not independently change the shared Engine CPU cache budget or duplicate the cache. It uses only the documented Runtime API and never calls the optional budget/foreground/background controls.

## 4. Resource and lifecycle model

The initial production path is one active chat presentation at a time, with assignments and prepared CPU assets available for multiple chats. The design must not assume a single global wallpaper: each chat may resolve to a different source.

Required lifecycle transitions:

- plugin load: resolve and validate Engine Runtime API; do not create a renderer before a presentation host exists;
- chat becomes active: resolve assignment, acquire matching cache lease, prioritize/preload asset, then create or reuse the Consumer-owned presentation resources;
- media prepared: upload through Engine Runtime API and render through the Consumer-owned renderer;
- chat switch: stop or pause the old media session, release its active cache lease, and release or safely retain only bounded GPU resources according to the resource policy;
- Activity/Surface loss: stop presentation, detach only Consumer-owned Surface/session resources, and rebuild after a valid host returns;
- background/foreground: follow host lifecycle; do not call Engine-global lifecycle controls from the Consumer;
- plugin unload: stop callbacks/workers, release all Consumer-owned media/texture/renderer resources and exact cache leases; never destroy Engine or resources owned by another consumer.

All asynchronous work must be generation-guarded so stale callbacks cannot upload into a replacement chat or release a newer lease.

## 5. Media pipeline boundaries

- Static PNG/JPEG import uses Android SAF, then copies the selected bytes into app-private storage with an atomic temporary-file commit. The persistent source catalog stores only bounded metadata and private relative paths; no external URI permission is required after import.
- Static PNG/JPEG decode uses a Java Callable submitted to the Engine Asset Cache Manager. Import is capped at 64 MiB encoded; decode is sampled to at most 4096 px per dimension and 16 MiB ARGB_8888 allocation.
- The Engine Asset Cache stores the prepared Bitmap; the Consumer does not own or recycle it while cached. GPU upload and presentation remain a separate next stage.
- Decoded animation frames will also use the Engine Asset Cache Manager for CPU-side preparation.
- Video prefers the optional Engine-owned persistent MediaCodec loop backend when Runtime API capability video.mediacodec_loop_backend is present; it retains the MediaPlayer bridge as a compatibility fallback when the capability is absent or codec setup fails.
- GIF/WebP playback strategy is an explicit compatibility decision; it must not be implemented by creating an unbounded frame cache.
- Decoder work must stay off the UI and graphics/render thread.
- Renderer and GPU handles remain Consumer-owned and are never placed in the shared CPU cache.

The MP4 video presentation strategy is implemented as an additive Engine-owned MediaCodec backend with a MediaPlayer fallback. GIF/WebP decoder strategy remains deferred until the relevant Android/ExteraGram compatibility and bounded-frame-cache contracts are audited.

## 6. Compositing and glass UI

Wallpaper drawing, dim/matte effects, blur and future glass composition must use Engine Runtime API operations. The Consumer supplies chat integration, geometry and UI state; it must not implement a parallel graphics pipeline.

The current Runtime API surface must be audited for the exact operations needed by glass bubbles and chat panels. If a required compositor operation is absent, document the gap and propose a narrowly scoped, backward-compatible Engine API extension before implementing it. Do not claim glass panels are supported until the full path is verified.

## 7. Delivery sequence

1. Architecture contract and Runtime API compatibility audit.
2. Consumer foundation: plugin identity, Engine discovery/version validation, lifecycle-safe ownership. (implemented)
3. Chat lifecycle observers: ChatActivity createView/onResume/onPause/onFragmentDestroy, active fragment identity and generation-safe state transitions. (host-tested and validated on-device; positive and negative dialog IDs observed in logs)
4. Consumer diagnostics: bounded 500-entry log, on-device viewer, full/compact clipboard export and clear action. (implemented; host-tested)
5. Stable chat identity and assignments: use ChatActivity.getDialogId() as durable identity; versioned global/per-chat assignment store on a dedicated BasePlugin setting key; per-chat override, explicit OFF and global fallback. (host-tested; persistence device validation pending)
6. Chat integration: settings controls for global/current-chat source assignment and reset. (implemented; end-to-end rendering awaits GPU presentation)
7. Engine Asset Cache adapter: namespaced chat/asset keys, generation-safe assignment, priority-aware preload forwarding, cache state access and exact active-lease cleanup. (implemented and host-tested)
8. Static image source catalog/import: SAF selection, private atomic copy, PNG/JPEG validation, bounded Bitmap decoder and Engine cache preload. (implemented; host-tested; picker hook corrected in 0.6.1; real-device import validation pending)
9. GPU presentation: upload prepared Bitmap through Engine Runtime API and render through Consumer-owned presentation resources.
10. Animated images/video with bounded resource use.
11. Effects: dim, matte and blur through Engine.
12. Glass preview, bubbles and panels after compositor contract verification.
13. Feature parity, packaging, CI and device regression.

Each stage is a small, independently reviewable change. The legacy plugin, Engine and Shader Lab remain unchanged unless a separately reviewed dependency is required.

### Device validation already completed

On 2026-12-12 the user validated the Consumer lifecycle hooks on a real ExteraGram device. A subsequent real-device test exposed a picker registration defect: the Consumer called a nonexistent `hook_private` method. Build 0.6.1 replaces it with the supported `BasePlugin.hook_method` API, resolves the exact callback signature through the fragment superclass chain, and retains the callback object for the hook lifetime. The 0.6.1 picker and JPEG import were subsequently confirmed on a real device. Build 0.6.2 replaces keyword-only source-ID lambdas with explicit single-View `Text.on_click` callbacks, adds click/action/error logging and visible Toast feedback. Assignment-button execution and Engine cache preparation still require real-device validation. Logs confirmed create/resume/pause/destroy callbacks and stable dialog IDs, including negative Telegram dialog IDs. This validates lifecycle observation only; it does not validate media import, persistence across app restart, decoding, GPU upload or rendering.

## 8. Verification requirements

- Host tests validate API contract checks, chat lifecycle generation transitions, stale pause rejection, bounded log retention, assignment persistence, source catalog validation, private-path constraints, static MIME/size limits, bounded Bitmap sample sizing, Asset Cache namespaces, generation tokens, priority forwarding and exact lease cleanup. SAF picker, Android stream copy, BitmapFactory decode and Engine cache preparation require real-device validation.
- CI verifies that the Consumer contains no Engine payload and no direct EGL/GLES calls.
- Android tests verify actual ExteraGram hooks, media decoding, Surface lifecycle, chat switching and unload.
- Real-device GPU behavior is reported separately from CI and host tests.
- Every test artifact has an independent Consumer version and unique build marker; Engine and Native Core versions are reported separately.
- The packaged `.plugin` is inspected for metadata, required files, feature presence and SHA-256 before delivery.

## 9. Explicit non-goals

- No changes to the legacy `ChatLiveWallpapers` plugin in this workstream.
- No Engine/Native Core/Shader Lab changes bundled into Consumer commits.
- No private Engine DEX/native copy inside the Consumer.
- No merging of the Engine diagnostic modes or replacement of their existing workflows.
- No PR merge without explicit user approval.


## 10. Current Asset Cache adapter boundary

The Consumer-side `EngineAssetCacheClient` is a narrow adapter over the Runtime API map. Its cleanup path preserves lease tokens if explicit deactivation fails, then falls back to the Engine's assignment-removal operation, which also clears that Consumer's active lease. It namespaces chat IDs and asset keys, retains Engine generation tokens, forwards priority-tagged Java `Callable` decoders, tracks exact active lease tokens, exposes cache state/Bitmap/failure/statistics, and removes only its own namespaced assignments on chat destruction or plugin unload.

The adapter now forwards a bounded Java Callable decoder created from an imported app-private PNG/JPEG file. SAF source bytes are copied into an app-private catalog, validated by MIME and image bounds, and decoded off the UI/render thread. The current stage stops after the Engine cache returns a prepared Bitmap; it does not yet allocate GPU textures, upload, create a Surface, or display wallpaper. No Bitmap is recycled or mutated by the Consumer while it may remain shared in the Engine cache.


## 11. Assignment settings callback hardening

The 0.6.2 Consumer build binds each media action through a dedicated callback factory whose returned handler has the documented `Text.on_click(view)` signature. This avoids keyword-only lambda capture in Java/Python callback adaptation. Each click, successful action and exception is logged; the UI also displays success/failure Toast feedback. Host/package CI can verify callback wiring and source structure, but only a real ExteraGram device can confirm the Android settings row dispatches the click and the persisted assignment reaches Engine Asset Cache.


## 12. Consolidated media library controls

Consumer 0.6.3 replaces per-source settings rows and per-source action buttons with one persistent selected-source row. The row opens a single-choice Android dialog listing catalog entries. A single shared action set applies to the selected source: assign globally, assign to the last opened chat, or remove after reference checks. Import, cache refresh and assignment resets remain shared controls. The selected source is stored by opaque source ID, not by a catalog index, so deleting/reordering entries cannot silently change the selection.

The chat registry now retains the last successfully resumed dialog ID when its fragment pauses or is destroyed. This allows settings opened from a chat to target that last opened chat; the live active-dialog field still clears on pause and remains distinct. The retained target is session-local and resets on Consumer unload. Host tests guard both last-dialog retention and the absence of per-source UI loops. Android dialog behavior and real-device per-chat assignment still require device validation.


## 13. Native per-chat action menu

Consumer 0.6.4 registers a native ExteraGram CHAT_ACTION_MENU item labelled “Живые обои”. It resolves the stable dialog ID from the menu context, falling back to the currently visible ChatActivity or the lifecycle registry. The resulting chat-scoped dialog supports importing and immediately assigning a static PNG/JPEG to the current chat, importing a global source, selecting an existing catalog source for the current chat or globally, restoring global inheritance, and disabling wallpaper for only the current chat. The import target is carried through the SAF result and background copy/decode pipeline as a stable dialog ID; it does not depend on the chat remaining the foreground fragment while import runs.

Newly imported media is automatically persisted as the selected source. This removes the prior requirement to reopen the selector before shared settings actions can use it. The settings UI remains staged around implemented Consumer capabilities; dim/matte/blur/glass controls are not exposed as functional controls until their Engine presentation path exists.

Host/package CI now asserts the native chat menu registration, chat action menu entry points and per-chat import action. Real-device verification is still required for the ExteraGram menu item visibility, Android picker return callback, direct per-chat assignment and assignment persistence. This stage still does not display wallpaper: GPU upload and visible rendering remain outstanding.


## 14. Consumer 0.6.5 — SAF callback deduplication and settings layout

Consumer 0.6.5 deduplicates repeated Android SAF result callbacks by request code, result code and content URI inside a short monotonic-time window. The duplicate check runs under the import lock and before consuming the pending assignment target, allocating a source ID or starting a worker. The same URI remains eligible for import after the window expires. Host tests cover repeated, different, expired and non-monotonic timestamps.

The settings screen is reorganized into familiar legacy-style sections: global wallpapers, individual chat wallpapers, media library, Engine integration and diagnostics. It preserves the single selected-media selector and shared actions; it does not create per-image buttons. Per-chat assignment remains available from the chat three-dot menu. Controls for dim, matte, blur and glass are intentionally not shown as functional settings until their Engine presentation path is implemented. No legacy implementation, Engine, Native Core or Shader Lab code is changed.


## 15. Consumer 0.6.6 — direct single-slot media replacement

Consumer 0.6.6 removes the user-facing media library and source selector. Settings expose one global wallpaper picker; selecting a PNG/JPEG imports and immediately assigns it to the global slot. The native chat three-dot menu exposes one chat-scoped picker; selecting a file assigns it only to that dialog ID. No global picker is offered from an individual chat menu, and no per-chat picker is offered from global settings.

Each assignment slot contains at most one source: one global source and at most one override per chat. Different chats may retain different individual sources. A newly selected file is copied and validated before the slot changes. The previous assignment is retained if import/assignment fails. After a successful replacement, any source no longer referenced by the global slot or any chat override is removed from the catalog and private storage. Sources shared by another assignment are retained. Startup cleanup also removes legacy orphan catalog entries that are not assigned anywhere.

The existing versioned assignment store and Engine Asset Cache ownership remain unchanged. Global fallback, explicit per-chat OFF and reset-to-global inheritance remain supported. The media catalog is now an internal store for currently assigned sources, not a user-facing collection. Consumer 0.6.6 does not change Engine, Native Core, Shader Lab or the legacy plugin.


## 15. Consumer 0.6.7 — action-only settings

Consumer 0.6.7 removes passive status-only rows from the settings screen: global assignment status, per-chat assignment counters, active/last chat status and the clickable Engine status row. Settings remain focused on actual user actions: choose/reset global wallpaper and view/export/clear diagnostics. Per-chat wallpaper selection remains exclusively in the chat's native three-dot action menu. Lifecycle tracking, Engine Runtime API validation and diagnostic logging remain active internally; only their passive settings presentation was removed. Host/package CI asserts that these status-only labels do not return and that functional diagnostic actions remain present.


## 16. Consumer 0.6.8 — Engine Native Presentation adapter

Consumer 0.6.8 introduces `EngineNativeRendererClient`, a narrow adapter over the existing Runtime API v1 `native_api`. It owns only the Consumer renderer ID, texture handle and Surface attachment lifecycle; the Engine retains its renderer executor, EGL/GLES implementation, GPU objects and JNI/native ownership. The adapter performs Surface attach, Bitmap upload from the Engine Asset Cache, one COVER frame submission, texture deletion, Surface detach and renderer destruction through the already exposed Engine methods. All asynchronous Engine operations are awaited through their returned Java Futures; callers must invoke this adapter from a Consumer worker, never the Android UI thread.

This is an isolated host-tested bridge foundation only. It does not yet create or insert a chat Surface host, does not upload a prepared Bitmap on a real device, and does not provide visible wallpaper output. The next step is a separate lifecycle-safe TextureView host integration into the chat's background layer, followed by real-device verification. No Engine Runtime API/ABI changes are required by the audited v1 method set. Engine and Native Core sources remain unchanged.


## 17. Consumer 0.6.9 — content-based image validation and first GPU host

Consumer 0.6.9 no longer trusts Android ContentResolver's declared MIME as the image's identity. Provider MIME is recorded as diagnostic metadata; the copied file is validated through BitmapFactory bounds decoding, and only decoder-confirmed PNG/JPEG content is accepted. The catalog MIME and extension are selected from the detected content. Import remains temporary-file based and the assignment/catalog replacement occurs only after validation and atomic rename, preserving the previous assignment on failure.

The Consumer now creates a lifecycle-bound Android TextureView host above Telegram's BackgroundView. The host owns only Android view/Surface wrapper lifecycle and passes the Surface and Engine Asset Cache Bitmap into `EngineNativeRendererClient`. Renderer creation, EGL/GLES, texture allocation, Bitmap upload, COVER drawing and GPU resource destruction remain delegated to ChatWallEngine Runtime API v1. Surface loss invalidates the host generation; stale asynchronous attach/presentation work is discarded, and the renderer is detached/destroyed on a worker before its Surface wrapper is released. Chat pause/destroy and Consumer unload close the host.

This is the first integrated GPU presentation attempt, not yet device-verified. Host CI checks MIME normalization/validation and the Surface host lifecycle contract; it cannot prove Telegram view layering, JNI/EGL behavior, or visible output on Android. Real-device verification must confirm the image is visible behind chat content, replacement works without reopening the plugin, Surface recreation is safe, and Engine texture counts return to baseline after chat close/switch.


## 18. Consumer 0.6.16 — lease-scoped typed Runtime and atomic scene submission

Consumer 0.6.16 acquires Engine Runtime API v1 revision 2 with the stable Consumer ID `chat_live_wallpapers_next`. It validates the returned lease-scoped facade and required capabilities (`renderer.consumer_leases` and `renderer.atomic_scene`) before creating presentation resources. The Consumer no longer resolves or invokes the deprecated unscoped `native_api`, `asset_api` or private Reflection methods.

The Asset Cache adapter now forwards operations through the typed facade methods (`asset_assign`, `asset_activate`, `asset_preload`, `asset_get`, `asset_deactivate`, and related methods). The renderer adapter uses typed renderer methods and submits each prepared static-image frame with one `render_scene` call: one texture ID, one normalized COVER layer, and one present. Primitive Java arrays are constructed explicitly for the facade's `long[]`, `float[]` and `int[]` contract.

Consumer unload first closes chat Surface hosts and removes its own Asset Cache assignments, then explicitly closes its Runtime lease. Engine remains shared and is never unloaded or modified by the Consumer. Host tests cover typed method dispatch, array packet contents, atomic scene submission and upload-failure short-circuiting. Android device verification is still required for actual Java array bridging, ExteraGram Surface layering, visible output and lease/resource counters after chat close and plugin unload.
