package com.chatwallcore;

/** Dependency-free smoke tests for idempotent Consumer runtime leases. */
public final class RuntimeLeaseSmoke {
    private static void check(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }

    public static void main(String[] args) {
        check(ChatWallCore.acquireRuntimeLease(null) == 0, "null owner was accepted");
        check(ChatWallCore.acquireRuntimeLease("   ") == 0, "blank owner was accepted");
        StringBuilder oversized = new StringBuilder();
        for (int i = 0; i < 129; i++) oversized.append("x");
        check(ChatWallCore.acquireRuntimeLease(oversized.toString()) == 0, "oversized owner was accepted");

        int first = ChatWallCore.acquireRuntimeLease("chat_live_wallpapers_next");
        check(first > 0, "valid Consumer lease was not created");
        int repeated = ChatWallCore.acquireRuntimeLease("chat_live_wallpapers_next");
        check(first == repeated, "same Consumer ID did not receive its existing lease");
        check(ChatWallCore.runtimeLeaseRendererCount(first) == 0,
                "new lease unexpectedly owns renderers");
        check(ChatWallCore.releaseRuntimeLease(first), "lease release failed");
        check(!ChatWallCore.releaseRuntimeLease(first), "duplicate lease release was accepted");

        int replacement = ChatWallCore.acquireRuntimeLease("chat_live_wallpapers_next");
        check(replacement > 0 && replacement != first,
                "released lease token was reused");
        check(ChatWallCore.runtimeLeaseRendererCount(first) == 0,
                "released lease still exposes owned renderers");
        check(ChatWallCore.releaseRuntimeLease(replacement), "replacement lease release failed");
        System.out.println("Runtime lease smoke passed: owner validation, idempotent acquire, non-reused token, release.");
    }
}
