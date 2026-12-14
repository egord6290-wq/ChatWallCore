package com.chatwallcore;

/** Dependency-free smoke tests for idempotent Consumer runtime leases. */
public final class RuntimeLeaseSmoke {
    private static void check(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }

    private static void requireMethod(String name, Class<?>... parameters) throws Exception {
        ChatWallCore.class.getDeclaredMethod(name, parameters);
    }

    private static void verifyRuntimeReflectionContract() throws Exception {
        requireMethod("acquireRuntimeLease", String.class);
        requireMethod("createNativeRendererForLease", int.class);
        requireMethod("destroyNativeRendererForLease", int.class, int.class);
        requireMethod("releaseRuntimeLease", int.class);
        requireMethod("runtimeLeaseStats");
        requireMethod("createVideoEngineForLease", int.class, int.class);
        requireMethod("nativeRenderScene", int.class, float.class, float.class, float.class,
                float.class, long[].class, float[].class, int[].class);
        requireMethod("nativeGraphicsAvailable");
        requireMethod("nativeGraphicsVersion");
        requireMethod("nativeGraphicsLastError");
        requireMethod("nativeGetSessionState", int.class);
        requireMethod("nativeGetGlesContextInfo", int.class);
        requireMethod("nativeVideoSourceStats", int.class, long.class);
        requireMethod("videoFrameListenerStats", int.class);
        VideoEngine videoEngine = new VideoEngine();
        long[] videoStats = videoEngine.getFrameListenerStats();
        check(videoStats.length == 29, "VideoEngine listener stats must append three playback fields");
        check(videoStats[26] == -1L && videoStats[27] == -1L && videoStats[28] == -1L,
                "Unprepared MediaPlayer timing fields must use the unavailable sentinel");
        requireMethod("nativeSceneLayerAdd", int.class, long.class, double.class, double.class,
                double.class, double.class, double.class, double.class, int.class);
        requireMethod("nativeSceneLayerUpdate", int.class, int.class, double.class, double.class,
                double.class, double.class, double.class, double.class, int.class);
        requireMethod("nativeSceneLayerSetOrder", int.class, int.class, int.class);
        requireMethod("nativeSceneLayerRemove", int.class, int.class);
        requireMethod("nativeSceneGroupAdd", int.class, int.class, int.class, double.class, int.class);
        requireMethod("nativeSceneGroupUpdate", int.class, int.class, int.class, double.class, int.class);
        requireMethod("nativeSceneGroupSetParent", int.class, int.class, int.class);
        requireMethod("nativeSceneLayerSetGroup", int.class, int.class, int.class);
        requireMethod("nativeSceneGroupRemove", int.class, int.class);
        requireMethod("nativeSceneGroupCount", int.class);
        requireMethod("nativeSceneLayerCount", int.class);
        requireMethod("nativeSceneClear", int.class);
        requireMethod("nativeSceneRender", int.class, double.class, double.class, double.class, double.class);
        requireMethod("nativeFutureIsDone", java.util.concurrent.Future.class);
        requireMethod("nativeFutureGet", java.util.concurrent.Future.class);
        requireMethod("nativeGraphicsActiveSessionCount");
    }

    private static void verifyAlreadyDetachedRendererIsIdempotent() throws Exception {
        java.lang.reflect.Constructor<NativeGraphics.Renderer> constructor =
                NativeGraphics.Renderer.class.getDeclaredConstructor();
        constructor.setAccessible(true);
        NativeGraphics.Renderer renderer = constructor.newInstance();
        try {
            check(renderer.detachSurface().get().booleanValue(),
                    "detaching an already-detached renderer must succeed");
            check(renderer.detachSurface().get().booleanValue(),
                    "repeated detach must remain successful");
        } finally {
            renderer.close();
        }
    }

    public static void main(String[] args) throws Exception {
        verifyRuntimeReflectionContract();
        verifyAlreadyDetachedRendererIsIdempotent();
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
        System.out.println("Runtime lease smoke passed: reflection signatures, idempotent detached-renderer cleanup, owner validation, idempotent acquire, non-reused token, release.");
    }
}
