# Asset Cache Manager v1 — design and ownership contract

## Status

Implementation baseline for Asset Cache Manager v1. The initial CPU cache and prioritized preload queue now live in the Engine DEX. Android URI resolution and Bitmap decoding remain host-supplied Callable work; this manager never calls Android APIs or GLES directly. GPU upload integration remains a later stage.

## Goal

Prepare wallpapers before a chat needs to display them, while supporting many chat-specific assignments. Avoid decoding the same source repeatedly, avoid blocking the render thread, and avoid treating context-bound GPU objects as globally reusable assets.

## Ownership boundaries

### Engine DEX / Android asset layer

The Android-facing layer owns source assets because it is the only layer that can safely resolve Android content URIs and decode Android Bitmap objects.

It is responsible for:

- resolving persisted URI permissions and source metadata;
- decoding and preparing source bitmaps on worker threads, never on the render thread;
- maintaining the cross-chat CPU-side prepared-asset cache;
- tracking which asset is assigned to each chat;
- scheduling and cancelling preload work;
- delivering a prepared bitmap to the owning render executor for upload.

The cache key must identify the source and the preparation result, not the chat. The initial key contract is canonical source URI + source revision/signature + target decode dimensions + preparation options/version. Two chats using the same prepared source may share one CPU cache entry while retaining independent assignments.

### Native graphics core / ResourceManager

The native core continues to own GPU objects and their accounting.

- GPU texture handles remain scoped to an EGL graphics session.
- A GLuint or WlcTextureId must never be treated as a durable cross-session asset identifier.
- Upload, texture creation, update, and deletion remain on the session's owning render thread with its context current.
- ResourceManager remains the admission/accounting authority for session GPU memory.
- Asset Cache Manager must request texture creation/upload through the existing graphics API; it must not bypass ResourceManager or issue GLES calls itself.

On session detach, session-owned GPU handles are released as today. The CPU-side prepared asset may remain cached and be uploaded into a later session when needed.

## Logical model

- **Chat assignment:** chat identifier -> source asset descriptor and display/preparation options.
- **Asset entry:** stable cache key, source descriptor, prepared bitmap, byte cost, state, last-use sequence, pin/reference count, and generation.
- **Preload job:** cache key, priority, generation, cancellation state, and completion result.
- **Session upload:** cache key -> session-local GPU texture handle. This mapping is disposable and cleared on session detach.

An asset entry is shared by key; assignments are not. Changing one chat's wallpaper must not mutate another chat's assignment.

## Queue and priority policy

The queue is bounded and deduplicates jobs by cache key.

Initial priority classes:

1. **Immediate:** asset required by the currently visible chat.
2. **Near-term:** assets for chats explicitly opened or selected next by the host.
3. **Background:** remaining assigned assets eligible for opportunistic preload.

Priority affects queue order only; it must not bypass memory admission. A higher-priority request for an already queued key promotes the existing job rather than enqueueing a duplicate.

Work is decoded on a bounded worker executor. The render thread must never wait synchronously for URI resolution or bitmap decoding. Completion is posted back to the host/render orchestration layer; GPU upload is scheduled only when the target session is valid and its render executor can run.

## Memory and eviction

- CPU bitmap memory and GPU texture memory are separate budgets and separate ledgers.
- CPU cost is measured from the prepared bitmap's actual allocation size (for Android Bitmap, use allocationByteCount where available), not width × height alone.
- Admission must use overflow-safe arithmetic and reject or defer an entry that cannot fit.
- Entries protected by an active display lease are not eviction candidates. A configured assignment by itself does not pin the CPU bitmap.
- Evict inactive least-recently-used entries first. Eviction drops only the CPU prepared asset; it does not delete GPU handles belonging to a live session.
- GPU allocations continue to be admitted and accounted for exclusively by ResourceManager.
- Initial CPU budget policy should be configurable and derived from Android memory class with a conservative cap; avoid a fixed device-independent assumption until device measurements are available.

## Lifecycle and race protection

Every assignment/preload request carries a monotonically increasing generation.

- Assignment generations remain monotonic across removal and reassignment; a token is never reused, including when the same chat receives the same cache key again.
- Replacing or removing a chat assignment detaches that subscriber from the old job. Queued work is removed when no current subscribers remain; an already-running decode may finish but cannot publish.
- Priority promotion requeues a job only when it was successfully removed from the priority queue. If a worker already dequeued it, the updated priority is observed before the job starts; duplicate execution is avoided.
- Closing or switching away from a chat releases its active display lease; assignment metadata may remain without pinning the bitmap.
- Cancelling a job prevents its result from being published, even if an underlying decode cannot be interrupted immediately.
- A decode completion is accepted only if its generation and cache key are still current.
- Session detach invalidates pending uploads for that session and clears session-local GPU mappings.
- Plugin/engine shutdown stops queue admission, cancels pending work, joins owned workers, releases active display leases, and clears cache entries safely.

## Initial API shape (internal contract; names are provisional)

The first implementation should expose operations equivalent to:

- assign/update/remove a wallpaper for a chat;
- request preload for a chat with a priority class;
- query asset state (missing, queued, decoding, prepared, upload-pending, ready, failed);
- acquire/release a prepared asset lease;
- invalidate a source/cache key;
- attach/detach session-local upload mappings;
- read cache statistics (entries, CPU bytes, queued jobs, hits, misses, evictions, decode failures, upload count).

Do not expose Android Bitmap, URI, Java objects, EGL handles, or GLuint values through the public platform-independent C API. The initial API belongs to the Engine DEX layer. A future native cache API is justified only if measured behavior requires native ownership of a specific resource class.

## Implementation sequence

1. **Contract and tests:** define cache key, entry states, assignment/reference semantics, priority ordering, generation invalidation (including remove/reassign with the same cache key), and LRU admission with host-side unit tests. No rendering-path changes.
2. **CPU cache and queue:** implement bounded decode workers, deduplication, priority promotion, pinning, and statistics in Engine DEX.
3. **Session upload bridge:** upload prepared bitmaps through the existing JNI/native texture API on the render executor; keep per-session mappings separate from CPU cache entries.
4. **Host integration:** preload assigned wallpapers at safe lifecycle points and request immediate priority on chat activation. Preserve the existing synchronous/legacy path as fallback until parity is proven.
5. **Device validation:** test multiple chats with shared and distinct sources, assignment replacement during decode, close/reopen, session recreation, memory pressure/eviction, and no render-thread decode stalls.

## Non-goals for v1

- No persistent GPU texture sharing across EGL sessions.
- No Vulkan or renderer abstraction work.
- No changes to legacy video/GIF/WebP playback.
- No changes to ChatWallNativeTest.
- No public C ABI changes.
- No speculative preloading of unassigned media.
- No modification to the existing rendering/compositor behavior.

## Acceptance criteria

- The same prepared source requested by multiple chats produces one CPU cache entry and deduplicated decode work.
- Chat assignments remain independent even when their asset entry is shared.
- Replacing/removing an assignment cannot publish stale decode results.
- Queue priority promotion does not create duplicate jobs.
- CPU cache stays within its configured budget and evicts only eligible inactive LRU entries.
- All URI resolution and bitmap decoding occur off the render thread.
- GPU uploads occur only through the existing session API on its owning render executor.
- EGL detach clears session-local GPU mappings without unnecessarily discarding reusable CPU assets.
- Existing wallpaper rendering and legacy media paths remain unchanged when preload is disabled or unavailable.


## CPU cache and preload queue implementation (v1 initial slice)

Implemented in `src/main/java/com/chatwallcore/AssetCacheManager.java` and exposed through static `ChatWallCore.asset*` bridge methods.

- Two bounded worker threads execute host-provided `Callable` decoders; the priority queue admits at most 64 distinct pending/in-flight keys.
- Cache keys deduplicate decode jobs across independent chat assignments. A later higher-priority request promotes an unstarted shared job.
- Assignment generations reject stale results after an assignment is replaced or removed.
- Prepared object cost is measured through `getAllocationByteCount()`, falling back to `getByteCount()`.
- CPU cache uses access-order LRU and a configurable 1–512 MiB budget (default 32 MiB). Only entries with an active display lease are pinned against eviction; configured but inactive assignments remain LRU candidates.
- Cache stores prepared CPU objects only. It has no EGL/GLuint ownership and does not upload to GPU.
- Engine shutdown cancels workers and clears CPU state; a subsequent initialize creates a fresh manager.

The host must provide a decoder Callable that performs URI permission checks and Bitmap decoding off the render thread. The API does not itself resolve URIs or create Android Bitmap instances.

### Metadata bounds hardening

- Assignment generations use one manager-wide monotonic sequence instead of retaining a generation-map entry for every chat ever seen.
- Transient queue/decode/failure states are held in an access-ordered map capped at 256 entries; active jobs are retained while old terminal states are pruned.
- Prepared entries are represented by the cache itself and are not duplicated in the state map. Missing, evicted and invalidated keys do not leave permanent state records.
- `assetCacheSmoke` exercises hundreds of successful and failed unique keys and asserts transient state metadata remains within its fixed bound.

### Consumer preload integration — first slice

ChatLiveWallpapers now connects the Engine asset API and uses it for static PNG/JPEG/BMP assignments:

- Configured per-chat still-image assignments are queued at background priority on plugin startup.
- When a chat becomes active, its assignment is promoted to immediate priority before the native Surface host begins rendering.
- Reassigning a chat advances its Engine generation; clearing/changing to a non-still wallpaper removes the prior assignment.
- Global wallpaper changes refresh already-known chat assignments; chat-specific overrides remain associated with their own source.
- The native still-image host first waits briefly for the Engine-prepared Bitmap, then falls back to the existing process-local Bitmap cache and decoder if preload is unavailable or late.
- Video, GIF and WebP continue through their existing playback path. GPU textures remain renderer/session-owned and are not stored in the CPU Asset Cache.

This is CPU preload integration only. It does not introduce GPU texture reuse across EGL sessions or change the native upload/render contract. Device validation must cover opening a chat before preload finishes, multiple chats sharing one source, assignment replacement during decode, cache eviction under pressure, and plugin unload/reload.

### Failure diagnostics hardening

The Engine now retains bounded per-key details for the latest failed preload. The diagnostic record includes:

- Failure category and root exception type/message when the host decoder throws.
- Null decoder result, Bitmap size-reflection failure, and the attempted `getAllocationByteCount()` / `getByteCount()` methods.
- Measured Bitmap allocation bytes when available.
- Current CPU cache bytes and budget, entry count, active entry count/bytes, queued jobs, and eviction count.
- Explicit reasons for queue-capacity rejection, executor rejection, Bitmap larger than the CPU budget, or inability to make room because active entries are pinned/live.

Failure detail metadata is access-ordered and capped at the same 256-entry bound as transient state metadata. A new retry clears the previous failure record; successful admission and explicit invalidation also clear it. Stale completions do not publish failure details over a newer assignment.

The Engine DEX exposes `assetFailure(cacheKey)`. The production consumer includes the detail and cache-wide stats in its log when a lookup reaches `failed`, and also when preload admission is rejected. Cache policy, fallback decoding, queue limits, and memory budget are unchanged.

### Current smoke coverage

`AssetCacheManagerSmoke` is a dependency-free runtime Java smoke test invoked by the Gradle `assetCacheSmoke` task. It exercises shared-key decode deduplication, non-reused assignment generations, rejection of stale same-key completions after remove/reassign, cache retrieval, and LRU eviction. Priority promotion is implemented; the smoke test does not claim to verify its scheduling order. It does not replace Android device validation or test host URI decoding / GPU upload.


### Active pin semantics — follow-up hardening

Chat assignment and active display lifetime are separate:

- An assignment records which prepared source belongs to a chat; it does not pin the CPU bitmap.
- assetActivate(chatId, generation) acquires the active display lease for the exact current assignment generation and returns a unique lease token.
- assetDeactivate(chatId, generation, leaseToken) releases only that exact lease. Re-activating the same chat/assignment creates a new token, so delayed pause/destroy callbacks from an older fragment cannot release the replacement lease.
- Multiple active chats sharing one cache key keep that shared entry pinned until every matching active lease is released.
- LRU eviction skips active keys only. Assigned-but-inactive entries remain eligible and can be preloaded again when their chat becomes active.
- Replacing/removing an assignment automatically clears that chat active lease.

The production consumer acquires a lease when a still-image chat becomes active, releases the previous chat lease when switching, and releases the matching fragment lease on pause/destroy, assignment removal and plugin unload. Each fragment keeps its own lease token so a delayed callback from an older fragment cannot release the current fragment's lease. This bounds pinning to the active chat tracked by the consumer; device validation is still required for host lifecycle transitions.

The runtime smoke test covers assigned-but-inactive eviction, active-key protection, shared-key active reference semantics, stale and duplicate deactivation, assignment replacement, and eviction after the final active lease is released.
