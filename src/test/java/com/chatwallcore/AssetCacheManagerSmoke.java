package com.chatwallcore;

import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

/** Dependency-free runtime smoke test for CPU cache, deduplication, generations and LRU. */
public final class AssetCacheManagerSmoke {
    public static final class FakeBitmap {
        private final int bytes;
        FakeBitmap(int bytes) { this.bytes = bytes; }
        public int getAllocationByteCount() { return bytes; }
    }

    private static void check(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }

    private static void awaitState(AssetCacheManager manager, String key, int expected)
            throws Exception {
        long deadline = System.currentTimeMillis() + 5000L;
        while (System.currentTimeMillis() < deadline) {
            if (manager.state(key) == expected) return;
            Thread.sleep(10L);
        }
        throw new AssertionError("Timed out waiting for state " + expected + " of " + key
                + "; stats=" + manager.stats());
    }

    public static void main(String[] args) throws Exception {
        AssetCacheManager adaptiveManager = new AssetCacheManager();
        try {
            long mib = 1024L * 1024L;
            check(adaptiveManager.currentBudgetForTest() == 32L * mib,
                    "default CPU cache budget must start at 32 MiB");
            check(adaptiveManager.stats().contains("max_budget_bytes=" + (128L * mib)),
                    "default CPU cache maximum must be 128 MiB: " + adaptiveManager.stats());
            long adaptiveStart = 5_000_000_000L;
            adaptiveManager.onForegroundAt(adaptiveStart);
            check(adaptiveManager.currentBudgetForTest() == 32L * mib,
                    "foreground recovery must retain the 32 MiB initial working budget");
            adaptiveManager.updateRecoveryAt(adaptiveStart + 22_500_000_000L);
            check(adaptiveManager.currentBudgetForTest() == 80L * mib,
                    "adaptive budget must reach 80 MiB halfway through recovery");
            adaptiveManager.updateRecoveryAt(adaptiveStart + 45_000_000_000L);
            check(adaptiveManager.currentBudgetForTest() == 128L * mib
                    && !adaptiveManager.recoveryActiveForTest(),
                    "adaptive budget must reach 128 MiB after recovery");
        } finally {
            adaptiveManager.shutdown();
        }

        AssetCacheManager manager = new AssetCacheManager();
        try {
            final AtomicInteger decodes = new AtomicInteger();
            final CountDownLatch entered = new CountDownLatch(1);
            final CountDownLatch release = new CountDownLatch(1);
            long a = manager.assign("chat-A", "shared");
            long b = manager.assign("chat-B", "shared");
            Callable<Object> sharedDecoder = new Callable<Object>() {
                @Override public Object call() throws Exception {
                    decodes.incrementAndGet();
                    entered.countDown();
                    if (!release.await(3, TimeUnit.SECONDS)) throw new IllegalStateException("release timeout");
                    return new FakeBitmap(256 * 1024);
                }
            };
            check(manager.preload("chat-A", "shared", a, AssetCacheManager.PRIORITY_BACKGROUND,
                    sharedDecoder), "first shared preload rejected");
            check(entered.await(2, TimeUnit.SECONDS), "decoder did not start");
            check(manager.preload("chat-B", "shared", b, AssetCacheManager.PRIORITY_IMMEDIATE,
                    sharedDecoder), "deduplicated preload rejected");
            release.countDown();
            awaitState(manager, "shared", 3);
            check(decodes.get() == 1, "same cache key decoded more than once");
            check(manager.get("shared") instanceof FakeBitmap, "prepared asset missing");

            manager.removeAssignment("chat-A");
            manager.removeAssignment("chat-B");
            manager.setBudget(1024L * 1024L);
            // Android RUNNING_MODERATE keeps a 75% budget target; RUNNING_LOW halves it.
            long trimProbeGeneration = manager.assign("trim-probe", "trim-probe");
            check(manager.preload("trim-probe", "trim-probe", trimProbeGeneration,
                    AssetCacheManager.PRIORITY_BACKGROUND, new Callable<Object>() {
                        @Override public Object call() { return new FakeBitmap(700 * 1024); }
                    }), "trim probe preload rejected");
            awaitState(manager, "trim-probe", 3);
            long moderateFreed = manager.trimMemory(5);
            String moderateStats = manager.stats();
            long moderateBytes = Long.parseLong(moderateStats.substring(
                    moderateStats.indexOf("cpu_bytes=") + 10,
                    moderateStats.indexOf(" budget_bytes=")));
            check(moderateFreed >= 0L && manager.state("trim-probe") == 3
                    && moderateBytes <= 768L * 1024L,
                    "RUNNING_MODERATE did not retain cache within its 75% target: " + moderateStats);
            long lowFreed = manager.trimMemory(10);
            check(lowFreed == 700L * 1024L && manager.state("trim-probe") == 0,
                    "RUNNING_LOW did not evict inactive entries to the 50% target");
            manager.removeAssignment("trim-probe");

            // Foreground recovery starts at a useful floor, then restores the full budget over 45s.
            manager.onBackground();
            long recoveryStart = 1_000_000_000L;
            manager.onForegroundAt(recoveryStart);
            check(manager.currentBudgetForTest() == 512L * 1024L,
                    "foreground recovery did not start at the 50% working floor");
            check(manager.recoveryActiveForTest(), "foreground recovery did not become active");
            manager.updateRecoveryAt(recoveryStart + 22_500_000_000L);
            check(manager.currentBudgetForTest() == 768L * 1024L,
                    "foreground recovery did not advance linearly to 75% at 22.5s");
            manager.onBackground();
            manager.updateRecoveryAt(recoveryStart + 45_000_000_000L);
            check(manager.currentBudgetForTest() == 768L * 1024L
                    && !manager.recoveryActiveForTest(),
                    "background transition did not pause recovery");
            manager.onForegroundAt(recoveryStart + 60_000_000_000L);
            manager.updateRecoveryAt(recoveryStart + 105_000_000_000L);
            check(manager.currentBudgetForTest() == 1024L * 1024L
                    && !manager.recoveryActiveForTest(),
                    "foreground recovery did not restore the configured maximum");
            manager.onBackground();

            // Assignments are metadata, not pins: inactive prepared assets are LRU candidates.
            long inactiveGeneration = manager.assign("chat-inactive", "inactive");
            check(manager.preload("chat-inactive", "inactive", inactiveGeneration, AssetCacheManager.PRIORITY_BACKGROUND,
                    new Callable<Object>() { @Override public Object call() { return new FakeBitmap(700 * 1024); } }), "inactive preload rejected");
            awaitState(manager, "inactive", 3);
            long inactivePressureGeneration = manager.assign("chat-inactive-pressure", "inactive-pressure");
            check(manager.preload("chat-inactive-pressure", "inactive-pressure", inactivePressureGeneration,
                    AssetCacheManager.PRIORITY_BACKGROUND, new Callable<Object>() {
                        @Override public Object call() { return new FakeBitmap(700 * 1024); }
                    }), "inactive pressure preload rejected");
            awaitState(manager, "inactive-pressure", 3);
            check(manager.state("inactive") == 0, "assigned but inactive entry was incorrectly pinned against LRU");

            // Two active chats sharing one key keep the shared entry pinned until both release.
            long activeA = manager.assign("active-A", "active-shared");
            long activeB = manager.assign("active-B", "active-shared");
            check(manager.preload("active-A", "active-shared", activeA, AssetCacheManager.PRIORITY_BACKGROUND,
                    new Callable<Object>() { @Override public Object call() { return new FakeBitmap(700 * 1024); } }), "active preload rejected");
            awaitState(manager, "active-shared", 3);
            long activeLeaseA = manager.activate("active-A", activeA);
            long activeLeaseB = manager.activate("active-B", activeB);
            check(activeLeaseA > 0L, "first active lease rejected");
            check(activeLeaseB > 0L, "second shared active lease rejected");
            long inactiveTrimGeneration = manager.assign("trim-inactive", "trim-inactive");
            check(manager.preload("trim-inactive", "trim-inactive", inactiveTrimGeneration,
                    AssetCacheManager.PRIORITY_BACKGROUND, new Callable<Object>() {
                        @Override public Object call() { return new FakeBitmap(128 * 1024); }
                    }), "inactive trim fixture rejected");
            awaitState(manager, "trim-inactive", 3);
            long severeFreed = manager.trimMemory(80);
            check(severeFreed >= 128L * 1024L,
                    "TRIM_MEMORY_COMPLETE did not free inactive assets");
            check(manager.state("trim-inactive") == 0,
                    "severe trim retained an inactive entry");
            check(manager.state("active-shared") == 3,
                    "severe trim evicted an actively leased shared asset");
            check(manager.stats().contains("active_bytes=716800"),
                    "active byte accounting missing after trim: " + manager.stats());
            // A severe trim is followed by a foreground recovery before normal cache admission resumes.
            manager.onBackground();
            long severeRecoveryStart = 200_000_000_000L;
            manager.onForegroundAt(severeRecoveryStart);
            check(manager.currentBudgetForTest() == 512L * 1024L,
                    "severe-trim recovery did not restore the working floor");
            manager.updateRecoveryAt(severeRecoveryStart + 45_000_000_000L);
            check(manager.currentBudgetForTest() == 1024L * 1024L,
                    "severe-trim recovery did not restore the full budget");
            manager.onBackground();
            manager.removeAssignment("trim-inactive");
            check(!manager.deactivate("active-A", activeA, activeLeaseA - 1), "stale deactivate released active lease");
            long blockedGeneration = manager.assign("active-pressure", "active-pressure");
            check(manager.preload("active-pressure", "active-pressure", blockedGeneration, AssetCacheManager.PRIORITY_BACKGROUND,
                    new Callable<Object>() { @Override public Object call() { return new FakeBitmap(700 * 1024); } }), "active pressure submission rejected");
            awaitState(manager, "active-pressure", 4);
            String activePressure = manager.failure("active-pressure");
            check(activePressure != null && activePressure.contains("active_entries=1") && activePressure.contains("active_bytes=716800"),
                    "active pin diagnostics incorrect: " + activePressure);
            check(manager.deactivate("active-A", activeA, activeLeaseA), "first active lease release failed");
            check(manager.state("active-shared") == 3, "shared asset evicted while second chat remained active");
            check(manager.deactivate("active-B", activeB, activeLeaseB), "second active lease release failed");
            check(!manager.deactivate("active-B", activeB, activeLeaseB), "duplicate deactivate was not idempotent");
            check(manager.preload("active-pressure", "active-pressure", blockedGeneration, AssetCacheManager.PRIORITY_BACKGROUND,
                    new Callable<Object>() { @Override public Object call() { return new FakeBitmap(700 * 1024); } }), "pressure retry rejected");
            awaitState(manager, "active-pressure", 3);
            check(manager.state("active-shared") == 0, "released active asset was not eligible for LRU eviction");

            // Reassignment clears the old active lease; stale callbacks cannot release the new generation.
            long replaceOld = manager.assign("replace-chat", "replace-old");
            long replaceOldLease = manager.activate("replace-chat", replaceOld);
            check(replaceOldLease > 0L, "old assignment activation failed");
            long replaceNew = manager.assign("replace-chat", "replace-new");
            check(replaceNew != replaceOld, "replacement generation was reused");
            check(!manager.deactivate("replace-chat", replaceOld, replaceOldLease), "stale callback released replacement lease");
            check(manager.activate("replace-chat", replaceOld) == 0L, "stale generation acquired an active lease");
            long replaceNewLease = manager.activate("replace-chat", replaceNew);
            check(replaceNewLease > 0L, "replacement activation failed");
            check(manager.deactivate("replace-chat", replaceNew, replaceNewLease), "replacement deactivation failed");

            // Re-activation of the same chat/assignment issues a fresh lease token.
            long sameChatGeneration = manager.assign("same-chat", "same-chat-key");
            long oldFragmentLease = manager.activate("same-chat", sameChatGeneration);
            long newFragmentLease = manager.activate("same-chat", sameChatGeneration);
            check(oldFragmentLease > 0L && newFragmentLease > oldFragmentLease,
                    "same-chat reactivation did not issue a fresh lease token");
            check(!manager.deactivate("same-chat", sameChatGeneration, oldFragmentLease),
                    "stale fragment callback released the replacement lease");
            check(manager.deactivate("same-chat", sameChatGeneration, newFragmentLease),
                    "current fragment lease could not be released");

            long removeGeneration = manager.assign("remove-active-chat", "remove-active-key");
            long removeLease = manager.activate("remove-active-chat", removeGeneration);
            check(removeLease > 0L, "removal fixture activation failed");
            manager.removeAssignment("remove-active-chat");
            check(!manager.deactivate("remove-active-chat", removeGeneration, removeLease),
                    "assignment removal did not clear its active lease");

            long oldGeneration = manager.assign("chat-stale", "stale");
            final CountDownLatch staleEntered = new CountDownLatch(1);
            final CountDownLatch staleRelease = new CountDownLatch(1);
            final CountDownLatch staleFinished = new CountDownLatch(1);
            check(manager.preload("chat-stale", "stale", oldGeneration,
                    AssetCacheManager.PRIORITY_NEAR_TERM, new Callable<Object>() {
                        @Override public Object call() throws Exception {
                            staleEntered.countDown();
                            try {
                                staleRelease.await(3, TimeUnit.SECONDS);
                                return new FakeBitmap(128 * 1024);
                            } finally { staleFinished.countDown(); }
                        }
                    }), "stale preload rejected");
            check(staleEntered.await(2, TimeUnit.SECONDS), "stale decoder did not start");
            manager.removeAssignment("chat-stale");
            long replacementGeneration = manager.assign("chat-stale", "stale");
            check(replacementGeneration != oldGeneration,
                    "assignment generation was reused after removal");
            final CountDownLatch replacementEntered = new CountDownLatch(1);
            final CountDownLatch replacementRelease = new CountDownLatch(1);
            check(manager.preload("chat-stale", "stale", replacementGeneration,
                    AssetCacheManager.PRIORITY_IMMEDIATE, new Callable<Object>() {
                        @Override public Object call() throws Exception {
                            replacementEntered.countDown();
                            if (!replacementRelease.await(3, TimeUnit.SECONDS))
                                throw new IllegalStateException("replacement release timeout");
                            return new FakeBitmap(256 * 1024);
                        }
                    }), "replacement preload rejected");
            check(replacementEntered.await(2, TimeUnit.SECONDS),
                    "replacement decoder did not start");
            staleRelease.countDown();
            check(staleFinished.await(2, TimeUnit.SECONDS), "stale decoder did not finish");
            check(manager.get("stale") == null,
                    "stale completion was published over a newer same-key assignment");
            replacementRelease.countDown();
            awaitState(manager, "stale", 3);
            FakeBitmap replacementBitmap = (FakeBitmap) manager.get("stale");
            check(replacementBitmap.getAllocationByteCount() == 256 * 1024,
                    "new generation did not publish its own prepared asset");

            long first = manager.assign("chat-lru-1", "lru-1");
            check(manager.preload("chat-lru-1", "lru-1", first,
                    AssetCacheManager.PRIORITY_BACKGROUND, new Callable<Object>() {
                        @Override public Object call() { return new FakeBitmap(700 * 1024); }
                    }), "first LRU preload rejected");
            awaitState(manager, "lru-1", 3);
            manager.removeAssignment("chat-lru-1");
            long second = manager.assign("chat-lru-2", "lru-2");
            check(manager.preload("chat-lru-2", "lru-2", second,
                    AssetCacheManager.PRIORITY_BACKGROUND, new Callable<Object>() {
                        @Override public Object call() { return new FakeBitmap(700 * 1024); }
                    }), "second LRU preload rejected");
            awaitState(manager, "lru-2", 3);
            check(manager.state("lru-1") == 0, "unpinned LRU entry was not evicted");
            check(!manager.stats().contains("evictions=0"), "LRU eviction counter not updated");
            // Failure diagnostics preserve the actual decoder exception and memory context.
            long decodeFailureGeneration = manager.assign("chat-decode-failure", "decode-failure");
            check(manager.preload("chat-decode-failure", "decode-failure", decodeFailureGeneration,
                    AssetCacheManager.PRIORITY_BACKGROUND, new Callable<Object>() {
                        @Override public Object call() { throw new IllegalArgumentException("bad-source"); }
                    }), "decoder-failure preload rejected");
            awaitState(manager, "decode-failure", 4);
            String decodeFailure = manager.failure("decode-failure");
            check(decodeFailure != null && decodeFailure.contains(
                    "reason=decoder_exception=java.lang.IllegalArgumentException:bad-source"),
                    "decoder exception details missing: " + decodeFailure);
            check(decodeFailure.contains("bitmap_bytes=0")
                    && decodeFailure.contains("cached_bytes=")
                    && decodeFailure.contains("budget_bytes="),
                    "decoder failure memory context missing: " + decodeFailure);

            long sizeFailureGeneration = manager.assign("chat-size-failure", "size-failure");
            check(manager.preload("chat-size-failure", "size-failure", sizeFailureGeneration,
                    AssetCacheManager.PRIORITY_BACKGROUND, new Callable<Object>() {
                        @Override public Object call() { return new Object(); }
                    }), "bitmap-size-failure preload rejected");
            awaitState(manager, "size-failure", 4);
            String sizeFailure = manager.failure("size-failure");
            check(sizeFailure != null && sizeFailure.contains("bitmap_size_unavailable")
                    && sizeFailure.contains("class=java.lang.Object"),
                    "bitmap size reflection failure missing: " + sizeFailure);

            long oversizeGeneration = manager.assign("chat-oversize", "oversize");
            check(manager.preload("chat-oversize", "oversize", oversizeGeneration,
                    AssetCacheManager.PRIORITY_BACKGROUND, new Callable<Object>() {
                        @Override public Object call() { return new FakeBitmap(2 * 1024 * 1024); }
                    }), "oversize preload rejected");
            awaitState(manager, "oversize", 4);
            String oversizeFailure = manager.failure("oversize");
            check(oversizeFailure != null && oversizeFailure.contains("bitmap_exceeds_cpu_budget")
                    && oversizeFailure.contains("bitmap_bytes=2097152")
                    && oversizeFailure.contains("budget_bytes=1048576"),
                    "oversize budget diagnostics missing: " + oversizeFailure);

            long pinnedGeneration = manager.assign("chat-pinned-pressure", "pinned-pressure");
            check(manager.preload("chat-pinned-pressure", "pinned-pressure", pinnedGeneration,
                    AssetCacheManager.PRIORITY_BACKGROUND, new Callable<Object>() {
                        @Override public Object call() { return new FakeBitmap(700 * 1024); }
                    }), "active-pressure fixture preload rejected");
            awaitState(manager, "pinned-pressure", 3);
            long pinnedLease = manager.activate("chat-pinned-pressure", pinnedGeneration);
            check(pinnedLease > 0L, "active-pressure fixture activation failed");
            long pinnedPressureGeneration = manager.assign("chat-pinned-pressure-2", "pinned-pressure-2");
            check(manager.preload("chat-pinned-pressure-2", "pinned-pressure-2", pinnedPressureGeneration,
                    AssetCacheManager.PRIORITY_BACKGROUND, new Callable<Object>() {
                        @Override public Object call() { return new FakeBitmap(700 * 1024); }
                    }), "pinned-pressure preload submission rejected");
            awaitState(manager, "pinned-pressure-2", 4);
            String pressureFailure = manager.failure("pinned-pressure-2");
            check(pressureFailure != null && pressureFailure.contains(
                    "cpu_budget_blocked_by_active_or_live_entries")
                    && pressureFailure.contains("active_entries=")
                    && pressureFailure.contains("active_bytes="),
                    "active CPU budget diagnostics missing: " + pressureFailure);
            check(manager.deactivate("chat-pinned-pressure", pinnedGeneration, pinnedLease),
                    "active-pressure fixture deactivation failed");

            check(manager.preload("chat-decode-failure", "decode-failure", decodeFailureGeneration,
                    AssetCacheManager.PRIORITY_BACKGROUND, new Callable<Object>() {
                        @Override public Object call() { return new FakeBitmap(64 * 1024); }
                    }), "retry after decode failure rejected");
            awaitState(manager, "decode-failure", 3);
            check(manager.failure("decode-failure") == null,
                    "successful retry did not clear previous failure details");

            // Repeated short-lived chat IDs and unique source keys must not grow state metadata forever.
            for (int i = 0; i < 400; i++) {
                final String chat = "metadata-chat-" + i;
                final String key = "metadata-key-" + i;
                long token = manager.assign(chat, key);
                check(token > 0L, "metadata assignment failed at " + i);
                check(manager.preload(chat, key, token, AssetCacheManager.PRIORITY_BACKGROUND,
                        new Callable<Object>() {
                            @Override public Object call() { return new FakeBitmap(4096); }
                        }), "metadata preload rejected at " + i);
                awaitState(manager, key, 3);
                manager.removeAssignment(chat);
            }
            // Failed keys are the only terminal states retained outside the live cache; bound those too.
            for (int i = 0; i < 400; i++) {
                final String chat = "failed-metadata-chat-" + i;
                final String key = "failed-metadata-key-" + i;
                long token = manager.assign(chat, key);
                check(manager.preload(chat, key, token, AssetCacheManager.PRIORITY_BACKGROUND,
                        new Callable<Object>() {
                            @Override public Object call() { throw new IllegalStateException("expected smoke failure"); }
                        }), "failed metadata preload rejected at " + i);
                awaitState(manager, key, 4);
                manager.removeAssignment(chat);
            }
            String stats = manager.stats();
            check(stats.contains("trim_events=") && stats.contains("trimmed_bytes=")
                    && stats.contains("last_trim_level="), "memory trim diagnostics missing");
            check(stats.contains("max_budget_bytes=") && stats.contains("recovery_active=")
                    && stats.contains("recovery_progress_permille="),
                    "adaptive recovery diagnostics missing");
            check(stats.contains("active_bytes="), "active byte diagnostics missing");
            check(stats.contains("state_entries="), "state metadata count missing from stats");
            String stateCount = stats.substring(stats.indexOf("state_entries=") + 14).trim();
            check(Integer.parseInt(stateCount) <= 256, "state metadata exceeded bound: " + stats);
            check(stats.contains("failure_entries="), "failure detail count missing from stats");
            String failureCount = stats.substring(stats.indexOf("failure_entries=") + 16,
                    stats.indexOf(" state_entries=")).trim();
            check(Integer.parseInt(failureCount) <= 256, "failure details exceeded bound: " + stats);
            System.out.println("AssetCacheManager smoke passed: dedupe, non-reused generations, stale-result rejection, LRU, bounded failure diagnostics, adaptive foreground recovery; "
                    + stats);
        } finally {
            manager.shutdown();
        }
    }
}
