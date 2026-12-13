package com.chatwallcore;

import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.Callable;
import java.util.concurrent.PriorityBlockingQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Bounded CPU-side prepared asset cache. Android URI resolution and decoding are
 * supplied by a host Callable and therefore stay outside the graphics/render thread.
 * GPU objects are deliberately not stored here.
 */
final class AssetCacheManager {
    static final int PRIORITY_BACKGROUND = 0;
    static final int PRIORITY_NEAR_TERM = 1;
    static final int PRIORITY_IMMEDIATE = 2;

    private static final int STATE_MISSING = 0;
    private static final int STATE_QUEUED = 1;
    private static final int STATE_DECODING = 2;
    private static final int STATE_PREPARED = 3;
    private static final int STATE_FAILED = 4;
    private static final long DEFAULT_BUDGET = 32L * 1024L * 1024L;
    private static final long MAX_BUDGET = 128L * 1024L * 1024L;
    private static final int MAX_STATE_ENTRIES = 256;

    private static final class Entry {
        final Object value;
        final long bytes;
        Entry(Object value, long bytes) { this.value = value; this.bytes = bytes; }
    }

    private static final class Assignment {
        final String key;
        final long generation;
        Assignment(String key, long generation) { this.key = key; this.generation = generation; }
    }

    private static final class ActiveLease {
        final Assignment assignment;
        final long token;
        ActiveLease(Assignment assignment, long token) { this.assignment = assignment; this.token = token; }
    }

    private final Object lock = new Object();
    private final LinkedHashMap<String, Entry> cache = new LinkedHashMap<String, Entry>(16, 0.75f, true);
    private final Map<String, Job> jobs = new HashMap<String, Job>();
    private final Map<String, Assignment> assignments = new HashMap<String, Assignment>();
    // Only actively displayed chat assets are protected from LRU eviction.
    private final Map<String, ActiveLease> activeAssignments = new HashMap<String, ActiveLease>();
    // Kept after removal so a chat can never reuse an old in-flight generation.
    private final LinkedHashMap<String, Integer> states =
            new LinkedHashMap<String, Integer>(16, 0.75f, true);
    // Failure details are diagnostic-only and bounded like transient state metadata.
    private final LinkedHashMap<String, String> failureDetails =
            new LinkedHashMap<String, String>(16, 0.75f, true);
    // One manager-wide token sequence avoids retaining one generation entry per chat forever.
    private long generationSequence;
    private long activeLeaseSequence;
    private final AtomicLong sequence = new AtomicLong();
    private final ThreadPoolExecutor workers;
    private long maxBudgetBytes = MAX_BUDGET;
    private long budgetBytes = DEFAULT_BUDGET;
    private boolean foreground;
    private boolean recoveryActive;
    private long recoveryStartedNanos;
    private long recoveryStartBudgetBytes;
    private static final long RECOVERY_DURATION_NANOS = 45L * 1000L * 1000L * 1000L;
    private long cachedBytes;
    private long hits, misses, evictions, failures;
    private long trimEvents, trimmedBytes;
    private int lastTrimLevel = -1;

    /** Keeps transient state metadata bounded while preserving active jobs. */
    private void putStateLocked(String key, int state) {
        states.put(key, Integer.valueOf(state));
        if (states.size() <= MAX_STATE_ENTRIES) return;
        Iterator<Map.Entry<String, Integer>> iterator = states.entrySet().iterator();
        while (states.size() > MAX_STATE_ENTRIES && iterator.hasNext()) {
            String candidate = iterator.next().getKey();
            if (!jobs.containsKey(candidate)) {
                iterator.remove();
                failureDetails.remove(candidate);
            }
        }
    }

    private void failLocked(String key, String reason, Object bitmap, long bytes) {
        failures++;
        putStateLocked(key, STATE_FAILED);
        String bitmapClass = bitmap == null ? "null" : bitmap.getClass().getName();
        long pinnedBytes = 0L;
        int pinnedEntries = 0;
        for (Map.Entry<String, Entry> entry : cache.entrySet()) {
            if (isActiveLocked(entry.getKey())) {
                pinnedBytes += entry.getValue().bytes;
                pinnedEntries++;
            }
        }
        String detail = "reason=" + compact(reason, 320)
                + " bitmap_class=" + compact(bitmapClass, 160)
                + " bitmap_bytes=" + bytes
                + " cached_bytes=" + cachedBytes
                + " budget_bytes=" + budgetBytes
                + " max_budget_bytes=" + maxBudgetBytes
                + " entries=" + cache.size()
                + " active_entries=" + pinnedEntries
                + " active_bytes=" + pinnedBytes
                + " queued_jobs=" + jobs.size()
                + " evictions=" + evictions;
        failureDetails.put(key, detail);
        while (failureDetails.size() > MAX_STATE_ENTRIES) {
            Iterator<Map.Entry<String, String>> iterator = failureDetails.entrySet().iterator();
            if (!iterator.hasNext()) break;
            iterator.next();
            iterator.remove();
        }
    }

    private static String compact(String value, int maxLength) {
        if (value == null) return "unknown";
        String clean = value.replace((char) 10, ' ').replace((char) 13, ' ').trim();
        if (clean.length() > maxLength) return clean.substring(0, maxLength);
        return clean;
    }

    private static String describeFailure(Throwable failure) {
        if (failure == null) return "unknown";
        Throwable root = failure;
        while (root.getCause() != null && root.getCause() != root) root = root.getCause();
        String message;
        try { message = root.getMessage(); } catch (Throwable ignored) { message = null; }
        return compact(root.getClass().getName() + (message == null ? "" : ":" + message), 320);
    }

    private final class Job implements Runnable, Comparable<Job> {
        final String key;
        final Callable<?> decoder;
        final Map<String, Long> subscribers = new HashMap<String, Long>();
        final long order = sequence.incrementAndGet();
        volatile int priority;
        volatile boolean started;
        Job(String key, int priority, Callable<?> decoder) {
            this.key = key; this.priority = priority; this.decoder = decoder;
        }
        @Override public int compareTo(Job other) {
            if (priority != other.priority) return priority > other.priority ? -1 : 1;
            return order < other.order ? -1 : (order == other.order ? 0 : 1);
        }
        @Override public void run() {
            synchronized (lock) {
                if (jobs.get(key) != this || !hasCurrentSubscriberLocked(this)) {
                    if (jobs.get(key) == this) {
                        jobs.remove(key);
                        states.remove(key);
                    }
                    return;
                }
                started = true;
                putStateLocked(key, STATE_DECODING);
            }
            Object decoded = null;
            long bytes = 0L;
            try {
                decoded = decoder.call();
            } catch (Throwable failure) {
                synchronized (lock) {
                    if (jobs.get(key) == this && hasCurrentSubscriberLocked(this)) {
                        jobs.remove(key);
                        failLocked(key, "decoder_exception=" + describeFailure(failure), null, 0L);
                    }
                }
                return;
            }
            if (decoded == null) {
                synchronized (lock) {
                    if (jobs.get(key) == this && hasCurrentSubscriberLocked(this)) {
                        jobs.remove(key);
                        failLocked(key, "decoder_returned_null", null, 0L);
                    }
                }
                return;
            }
            try {
                bytes = bitmapBytes(decoded);
            } catch (Throwable failure) {
                synchronized (lock) {
                    if (jobs.get(key) == this && hasCurrentSubscriberLocked(this)) {
                        jobs.remove(key);
                        failLocked(key, "bitmap_size_error=" + describeFailure(failure), decoded, 0L);
                    }
                }
                return;
            }
            if (bytes <= 0L) {
                synchronized (lock) {
                    if (jobs.get(key) == this && hasCurrentSubscriberLocked(this)) {
                        jobs.remove(key);
                        failLocked(key, "bitmap_invalid_size", decoded, bytes);
                    }
                }
                return;
            }
            synchronized (lock) {
                if (jobs.get(key) != this || !hasCurrentSubscriberLocked(this)) {
                    if (jobs.get(key) == this) {
                        jobs.remove(key);
                        states.remove(key);
                    }
                    return;
                }
                jobs.remove(key);
                if (bytes > budgetBytes) {
                    failLocked(key, "bitmap_exceeds_cpu_budget", decoded, bytes);
                } else if (makeRoomLocked(bytes, key)) {
                    Entry old = cache.put(key, new Entry(decoded, bytes));
                    if (old != null) cachedBytes -= old.bytes;
                    cachedBytes += bytes;
                    states.remove(key);
                    failureDetails.remove(key);
                } else {
                    failLocked(key, "cpu_budget_blocked_by_active_or_live_entries", decoded, bytes);
                }
            }
        }
    }

    AssetCacheManager() {
        workers = new ThreadPoolExecutor(2, 2, 30L, TimeUnit.SECONDS,
                new PriorityBlockingQueue<Runnable>(), new ThreadPoolExecutor.AbortPolicy());
        workers.allowCoreThreadTimeOut(false);
    }

    private static long bitmapBytes(Object bitmap) {
        if (bitmap == null) throw new IllegalStateException("bitmap_size_unavailable: decoder returned null");
        String[] methods = new String[] { "getAllocationByteCount", "getByteCount" };
        StringBuilder attempts = new StringBuilder();
        for (String name : methods) {
            try {
                Method method = bitmap.getClass().getMethod(name);
                Object result = method.invoke(bitmap);
                if (!(result instanceof Number)) {
                    if (attempts.length() > 0) attempts.append(';');
                    attempts.append(name).append("=non_numeric_result");
                    continue;
                }
                long bytes = ((Number) result).longValue();
                if (bytes <= 0L) {
                    if (attempts.length() > 0) attempts.append(';');
                    attempts.append(name).append("=invalid(").append(bytes).append(')');
                    continue;
                }
                return bytes;
            } catch (Throwable failure) {
                if (attempts.length() > 0) attempts.append(';');
                attempts.append(name).append('=').append(describeFailure(failure));
            }
        }
        throw new IllegalStateException("bitmap_size_unavailable class=" + bitmap.getClass().getName()
                + " attempts=" + compact(attempts.toString(), 480));
    }

    private boolean hasCurrentSubscriberLocked(Job job) {
        for (Map.Entry<String, Long> subscriber : job.subscribers.entrySet()) {
            Assignment assignment = assignments.get(subscriber.getKey());
            if (assignment != null && assignment.key.equals(job.key)
                    && assignment.generation == subscriber.getValue().longValue()) return true;
        }
        return false;
    }

    private void evictToTargetLocked(long targetBytes, String protectedKey) {
        Iterator<Map.Entry<String, Entry>> iterator = cache.entrySet().iterator();
        while (cachedBytes > targetBytes && iterator.hasNext()) {
            Map.Entry<String, Entry> candidate = iterator.next();
            String key = candidate.getKey();
            if ((protectedKey != null && key.equals(protectedKey)) || isActiveLocked(key)) continue;
            cachedBytes -= candidate.getValue().bytes;
            iterator.remove();
            states.remove(key);
            evictions++;
        }
    }

    private boolean makeRoomLocked(long needed, String protectedKey) {
        if (needed < 0L || needed > budgetBytes) return false;
        evictToTargetLocked(budgetBytes - needed, protectedKey);
        return cachedBytes <= budgetBytes - needed;
    }

    private boolean isActiveLocked(String key) {
        for (ActiveLease lease : activeAssignments.values()) if (lease.assignment.key.equals(key)) return true;
        return false;
    }

    /** Pins the current assignment while its chat is actively displayed. */
    long activate(String chatId, long generation) {
        if (chatId == null || chatId.length() == 0 || generation <= 0L) return 0L;
        synchronized (lock) {
            Assignment assignment = assignments.get(chatId);
            if (assignment == null || assignment.generation != generation
                    || activeLeaseSequence == Long.MAX_VALUE) return 0L;
            long token = ++activeLeaseSequence;
            activeAssignments.put(chatId, new ActiveLease(assignment, token));
            cache.get(assignment.key);
            return token;
        }
    }

    /** Releases only the exact active lease; stale fragment callbacks cannot release a replacement lease. */
    boolean deactivate(String chatId, long generation, long leaseToken) {
        if (chatId == null || generation <= 0L || leaseToken <= 0L) return false;
        synchronized (lock) {
            ActiveLease active = activeAssignments.get(chatId);
            if (active == null || active.assignment.generation != generation || active.token != leaseToken) return false;
            activeAssignments.remove(chatId);
            return true;
        }
    }

    /** Removes a subscriber from its old job and cancels queued work when nobody remains. */
    private void detachSubscriberLocked(String chatId, Assignment assignment) {
        if (assignment == null) return;
        Job job = jobs.get(assignment.key);
        if (job == null) return;
        job.subscribers.remove(chatId);
        if (!hasCurrentSubscriberLocked(job)) {
            jobs.remove(assignment.key);
            if (!job.started) workers.getQueue().remove(job);
            states.remove(assignment.key);
        }
    }

    /** Assigns a source cache key to a chat and returns a never-reused generation token. */
    long assign(String chatId, String cacheKey) {
        if (chatId == null || chatId.length() == 0 || cacheKey == null || cacheKey.length() == 0) return 0L;
        synchronized (lock) {
            Assignment previous = assignments.get(chatId);
            // Tokens are globally monotonic, so removing a chat never requires retaining
            // an unbounded per-chat generation record. Zero means token space is exhausted.
            if (generationSequence == Long.MAX_VALUE) return 0L;
            long generation = ++generationSequence;
            detachSubscriberLocked(chatId, previous);
            activeAssignments.remove(chatId);
            assignments.put(chatId, new Assignment(cacheKey, generation));
            return generation;
        }
    }

    void removeAssignment(String chatId) {
        if (chatId == null) return;
        synchronized (lock) {
            Assignment previous = assignments.remove(chatId);
            activeAssignments.remove(chatId);
            detachSubscriberLocked(chatId, previous);
        }
    }

    /** Queues one decode. Requests for the same key share the in-flight job. */
    boolean preload(final String chatId, final String key, long generation,
            int priority, Callable<?> decoder) {
        if (chatId == null || key == null || decoder == null
                || priority < PRIORITY_BACKGROUND || priority > PRIORITY_IMMEDIATE) return false;
        synchronized (lock) {
            updateRecoveryLocked(System.nanoTime());
            Assignment assignment = assignments.get(chatId);
            if (assignment == null || !assignment.key.equals(key)
                    || assignment.generation != generation) return false;
            Entry ready = cache.get(key);
            if (ready != null) { hits++; states.remove(key); failureDetails.remove(key); return true; }
            misses++;
            Job existing = jobs.get(key);
            if (existing != null) {
                existing.subscribers.put(chatId, Long.valueOf(generation));
                if (!existing.started && priority > existing.priority) {
                    // If remove() fails, a worker has already dequeued the job and
                    // will observe the promoted priority after acquiring lock.
                    boolean wasQueued = workers.getQueue().remove(existing);
                    existing.priority = priority;
                    if (wasQueued) workers.execute(existing);
                }
                return true;
            }
            if (jobs.size() >= 64) {
                failLocked(key, "queue_capacity_exceeded limit=64", null, 0L);
                return false;
            }
            failureDetails.remove(key);
            Job job = new Job(key, priority, decoder);
            job.subscribers.put(chatId, Long.valueOf(generation));
            jobs.put(key, job);
            putStateLocked(key, STATE_QUEUED);
            try { workers.execute(job); }
            catch (RuntimeException rejected) {
                jobs.remove(key);
                failLocked(key, "executor_rejected=" + describeFailure(rejected), null, 0L);
                return false;
            }
            return true;
        }
    }

    Object get(String key) {
        if (key == null) return null;
        synchronized (lock) {
            updateRecoveryLocked(System.nanoTime());
            Entry entry = cache.get(key);
            if (entry == null) return null;
            hits++;
            return entry.value;
        }
    }

    int state(String key) {
        if (key == null) return STATE_MISSING;
        synchronized (lock) {
            if (cache.containsKey(key)) return STATE_PREPARED;
            Integer state = states.get(key);
            return state == null ? STATE_MISSING : state.intValue();
        }
    }

    String failure(String key) {
        if (key == null) return null;
        synchronized (lock) {
            return failureDetails.get(key);
        }
    }

    void invalidate(String key) {
        if (key == null) return;
        synchronized (lock) {
            Entry removed = cache.remove(key);
            if (removed != null) cachedBytes -= removed.bytes;
            Job job = jobs.remove(key);
            if (job != null && !job.started) workers.getQueue().remove(job);
            states.remove(key);
            failureDetails.remove(key);
        }
    }

    void setBudget(long bytes) {
        if (bytes < 1024L * 1024L || bytes > 512L * 1024L * 1024L) return;
        synchronized (lock) {
            maxBudgetBytes = bytes;
            if (trimEvents == 0L && !recoveryActive) budgetBytes = bytes;
            else if (budgetBytes > bytes) budgetBytes = bytes;
            evictToTargetLocked(budgetBytes, null);
        }
    }

    /** Called on the transition from no resumed Activities to the first resumed Activity. */
    void onForeground() {
        onForegroundAt(System.nanoTime());
    }

    // Package-private clock-injected entry points keep the recovery ramp deterministic in smoke tests.
    void onForegroundAt(long nowNanos) {
        synchronized (lock) {
            if (foreground) return;
            foreground = true;
            if (budgetBytes >= maxBudgetBytes) {
                budgetBytes = maxBudgetBytes;
                recoveryActive = false;
                return;
            }
            // Restore a useful working floor immediately (one typical large wallpaper),
            // then ramp the remaining headroom over time instead of jumping to full capacity.
            long floor = Math.min(maxBudgetBytes / 2L, DEFAULT_BUDGET);
            budgetBytes = Math.min(maxBudgetBytes, Math.max(budgetBytes, floor));
            recoveryStartBudgetBytes = budgetBytes;
            recoveryStartedNanos = nowNanos;
            recoveryActive = budgetBytes < maxBudgetBytes;
        }
    }

    /** Stops recovery while the host application has no resumed Activity. */
    void onBackground() {
        synchronized (lock) {
            foreground = false;
            recoveryActive = false;
        }
    }

    private void updateRecoveryLocked(long nowNanos) {
        if (!foreground || !recoveryActive) return;
        long elapsed = nowNanos - recoveryStartedNanos;
        if (elapsed <= 0L) return;
        if (elapsed >= RECOVERY_DURATION_NANOS) {
            budgetBytes = maxBudgetBytes;
            recoveryActive = false;
            return;
        }
        long progressPermille = Math.min(1000L, (elapsed * 1000L) / RECOVERY_DURATION_NANOS);
        long span = maxBudgetBytes - recoveryStartBudgetBytes;
        long restored = recoveryStartBudgetBytes + (span * progressPermille) / 1000L;
        if (restored > budgetBytes) budgetBytes = Math.min(maxBudgetBytes, restored);
    }

    // Deterministic clock hook used only by the dependency-free Java smoke test.
    void updateRecoveryAt(long nowNanos) {
        synchronized (lock) {
            updateRecoveryLocked(nowNanos);
        }
    }

    long currentBudgetForTest() {
        synchronized (lock) { return budgetBytes; }
    }

    boolean recoveryActiveForTest() {
        synchronized (lock) { return recoveryActive; }
    }

    /**
     * Applies Android ComponentCallbacks2 trim levels without importing Android APIs.
     * 5=RUNNING_MODERATE (keep at most 75% max budget), 10=RUNNING_LOW (50%),
     * 15+=critical/UI-hidden/background (drop all inactive cached assets).
     * Active chat leases are never evicted by this callback.
     */
    long trimMemory(int level) {
        synchronized (lock) {
            if (level < 5) return 0L;
            long targetBytes;
            if (level >= 15) targetBytes = 0L;
            else if (level >= 10) targetBytes = maxBudgetBytes / 2L;
            else targetBytes = (maxBudgetBytes * 3L) / 4L;
            // Weaker later callbacks must not undo an earlier, stronger trim.
            budgetBytes = Math.min(budgetBytes, targetBytes);
            recoveryActive = false;
            long before = cachedBytes;
            evictToTargetLocked(budgetBytes, null);
            long freed = before - cachedBytes;
            trimEvents++;
            trimmedBytes += freed;
            lastTrimLevel = level;
            return freed;
        }
    }

    private long activeBytesLocked() {
        long bytes = 0L;
        for (Map.Entry<String, Entry> entry : cache.entrySet()) {
            if (isActiveLocked(entry.getKey())) bytes += entry.getValue().bytes;
        }
        return bytes;
    }

    String stats() {
        synchronized (lock) {
            updateRecoveryLocked(System.nanoTime());
            long recoveryProgressPermille = 0L;
            if (recoveryActive && maxBudgetBytes > recoveryStartBudgetBytes) {
                long elapsed = System.nanoTime() - recoveryStartedNanos;
                if (elapsed > 0L) recoveryProgressPermille = Math.min(1000L,
                        (elapsed * 1000L) / RECOVERY_DURATION_NANOS);
            }
            return "entries=" + cache.size() + " cpu_bytes=" + cachedBytes
                    + " budget_bytes=" + budgetBytes + " max_budget_bytes=" + maxBudgetBytes
                    + " foreground=" + foreground + " recovery_active=" + recoveryActive
                    + " recovery_progress_permille=" + recoveryProgressPermille
                    + " queued=" + jobs.size()
                    + " hits=" + hits + " misses=" + misses + " evictions=" + evictions
                    + " active_chats=" + activeAssignments.size()
                    + " active_bytes=" + activeBytesLocked()
                    + " trim_events=" + trimEvents + " trimmed_bytes=" + trimmedBytes
                    + " last_trim_level=" + lastTrimLevel
                    + " decode_failures=" + failures + " failure_entries=" + failureDetails.size()
                    + " state_entries=" + states.size();
        }
    }

    boolean isShutdown() { return workers.isShutdown(); }

    void shutdown() {
        synchronized (lock) {
            workers.shutdownNow();
            jobs.clear();
            assignments.clear();
            activeAssignments.clear();
            cache.clear();
            states.clear();
            failureDetails.clear();
            cachedBytes = 0L;
            foreground = false;
            recoveryActive = false;
        }
    }
}
