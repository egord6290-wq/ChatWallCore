#!/usr/bin/env python3
"""Cross-layer contract guards for the EGL recovery Runtime API path.

This is a static contract test. It verifies the reflection/JNI/native wiring and
StressTest call order; it does not claim to simulate an Android GPU reset.
"""
import argparse
import ast
from pathlib import Path


def java_block(source: str, signature: str) -> str:
    start = source.find(signature)
    assert start >= 0, "missing Java/C++ signature: " + signature
    opening = source.find("{", start)
    assert opening >= 0, "missing body for: " + signature
    depth = 0
    for index in range(opening, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[start:index + 1]
    raise AssertionError("unterminated body for: " + signature)


def python_method(source: str, class_name: str, method_name: str) -> str:
    tree = ast.parse(source)
    owner = next(
        (node for node in tree.body
         if isinstance(node, ast.ClassDef) and node.name == class_name),
        None,
    )
    assert owner is not None, "missing Python class: " + class_name
    method = next(
        (node for node in owner.body
         if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
         and node.name == method_name),
        None,
    )
    assert method is not None, "missing method: " + method_name
    return ast.get_source_segment(source, method)


def require_all(source: str, fragments, label: str) -> None:
    for fragment in fragments:
        assert fragment in source, "%s missing contract: %s" % (label, fragment)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stress-source", required=True, type=Path)
    parser.add_argument("--engine-source", required=True, type=Path)
    parser.add_argument("--core-java", required=True, type=Path)
    parser.add_argument("--graphics-java", required=True, type=Path)
    parser.add_argument("--jni-source", required=True, type=Path)
    parser.add_argument("--android-source", required=True, type=Path)
    parser.add_argument("--native-source", required=True, type=Path)
    args = parser.parse_args()

    stress = args.stress_source.read_text(encoding="utf-8")
    engine = args.engine_source.read_text(encoding="utf-8")
    core = args.core_java.read_text(encoding="utf-8")
    graphics = args.graphics_java.read_text(encoding="utf-8")
    jni = args.jni_source.read_text(encoding="utf-8")
    android = args.android_source.read_text(encoding="utf-8")
    native = args.native_source.read_text(encoding="utf-8")

    # Python Engine reflection bridge and Runtime API publication.
    require_all(engine, (
        '"session_state": core.getDeclaredMethod("nativeGetSessionState", Integer.TYPE)',
        '"recover_surface": core.getDeclaredMethod("nativeRecoverSurface", Integer.TYPE, Object)',
        '"api_version": 1',
        '"native_api": self._native_api',
    ), "ChatWallEngine Runtime API")

    # DEX facade keeps Future objects inside Java and delegates to one renderer.
    state_bridge = java_block(
        core, "public static synchronized Future<Integer> nativeGetSessionState(int id)"
    )
    recover_bridge = java_block(
        core, "public static synchronized Future<Long> nativeRecoverSurface(int id, Object surface)"
    )
    require_all(state_bridge, (
        "findNativeRenderer(id)",
        "renderer.getSessionState()",
    ), "ChatWallCore session_state bridge")
    require_all(recover_bridge, (
        "findNativeRenderer(id)",
        "renderer.recoverSurface(surface)",
    ), "ChatWallCore recover_surface bridge")

    # Renderer serializes state reads, detach and replacement attach on one queue.
    for constant, value in (
        ("SESSION_READY", "0"),
        ("SESSION_SURFACE_LOST", "1"),
        ("SESSION_CONTEXT_LOST", "2"),
        ("SESSION_UNKNOWN", "3"),
    ):
        require_all(graphics, ("int %s = %s;" % (constant, value),), "NativeGraphics state constants")

    state_method = java_block(
        graphics, "public synchronized Future<Integer> getSessionState()"
    )
    require_all(state_method, (
        "executor.submit(new Callable<Integer>()",
        "NativeGraphics.nativeGetSessionState(sessionId)",
    ), "NativeGraphics getSessionState")

    recover_method = java_block(
        graphics, "public synchronized Future<Long> recoverSurface(final Object surface)"
    )
    recover_order = (
        "executor.submit(new Callable<Long>()",
        "if (closed || surface == null || sessionId == 0L)",
        "NativeGraphics.nativeGetSessionState(sessionId)",
        "state != SESSION_SURFACE_LOST && state != SESSION_CONTEXT_LOST",
        "NativeGraphics.detachSurface(sessionId)",
        "sessionId = 0L",
        "NativeGraphics.attachSurface(surface)",
    )
    positions = [recover_method.index(token) for token in recover_order]
    assert positions == sorted(positions), "Renderer recovery must be serialized and detach before reattach"

    # JNI names/signatures and Android adapter must terminate at the existing C ABI.
    require_all(jni, (
        "Java_com_chatwallcore_NativeGraphics_nativeGetSessionState(",
        "wlc_graphics_internal_session_state(",
        "Java_com_chatwallcore_NativeGraphics_nativeAttachSurface(",
        "ANativeWindow_fromSurface(env, surfaceObject)",
        "wlc_graphics_attach_window(window)",
        "ANativeWindow_release(window)",
        "Java_com_chatwallcore_NativeGraphics_nativeDetachSurface(",
        "wlc_graphics_detach_surface(",
    ), "NativeGraphics JNI")
    attach_jni = java_block(
        jni, "Java_com_chatwallcore_NativeGraphics_nativeAttachSurface("
    )
    require_all(attach_jni, (
        "ANativeWindow_fromSurface(env, surfaceObject)",
        "wlc_graphics_attach_window(window)",
        "ANativeWindow_release(window)",
    ), "NativeGraphics attach JNI")
    attach_adapter = java_block(
        android, 'extern "C" WLC_GRAPHICS_API WlcSessionId wlc_graphics_attach_window('
    )
    require_all(attach_adapter, (
        "wlc_android_egl_platform_create(",
        "wlc_graphics_internal_attach_platform(",
        "wlc_gles_renderer_create",
    ), "Android EGL attach adapter")
    detach_adapter = java_block(
        android, 'extern "C" WLC_GRAPHICS_API bool wlc_graphics_detach_surface('
    )
    require_all(detach_adapter, ("wlc_graphics_internal_detach_platform(session_id)",),
                "Android detach adapter")
    native_attach = java_block(
        native, "extern \"C\" WlcSessionId wlc_graphics_internal_attach_platform("
    )
    require_all(native_attach, (
        "platformMakeCurrent(session)",
        "session->renderer.reset(rendererFactory())",
        "session->renderer->initialize(rendererBackendContext(session))",
        "gSessions.emplace(id, session)",
        "return id",
    ), "native EGL session attach")

    # Lost sessions are destroyed without trying to make the lost context current
    # or issuing renderer/GLES resource cleanup.
    destroy = java_block(native, "void destroySession(RenderSession* session)")
    require_all(destroy, (
        "if (session->state == WLC_GRAPHICS_SESSION_READY)",
        "if (contextCurrent)",
        "session->renderer.reset()",
        "session->platform.destroy",
    ), "native lost-session teardown")
    detach = java_block(native, "extern \"C\" bool wlc_graphics_internal_detach_platform(WlcSessionId id)")
    require_all(detach, (
        "gSessions.erase(id)",
        "destroySession(session)",
        "return true",
    ), "native session detach")

    # StressTest keeps the recovery methods optional for older Engine versions.
    stress_tree = ast.parse(stress)
    required_api_node = next(
        (node.value for node in stress_tree.body
         if isinstance(node, ast.Assign)
         and any(isinstance(target, ast.Name) and target.id == "_REQUIRED_API"
                 for target in node.targets)),
        None,
    )
    assert required_api_node is not None, "StressTest _REQUIRED_API declaration missing"
    required_api = ast.literal_eval(required_api_node)
    assert "session_state" not in required_api and "recover_surface" not in required_api, (
        "EGL recovery methods must remain optional for backward compatibility"
    )

    queue_method = python_method(stress, "StressTestSession", "_queue_egl_recovery_stress")
    require_all(queue_method, (
        'self.api.get("session_state")',
        'self.api.get("recover_surface")',
    ), "StressTest optional Runtime API gate")

    future_method = python_method(stress, "StressTestSession", "_future")
    require_all(future_method, (
        "future.get(int(_FUTURE_TIMEOUT_SECONDS), TimeUnit.SECONDS)",
        "Engine Future %s exceeded %d seconds",
    ), "StressTest bounded Future wait")

    state_reader = python_method(stress, "StressTestSession", "_read_egl_session_state")
    require_all(state_reader, (
        'self._future("session_state", Integer(self.renderer_id))',
    ), "StressTest session state read")

    recovery = python_method(stress, "StressTestSession", "_recover_egl_session")
    recovery_order = (
        "previous_texture = self.texture_id",
        "self.texture_id = 0",
        '"recover_surface"',
        '"create_texture"',
        '"upload_bitmap"',
        "recovered_state = self._read_egl_session_state()",
        'self._run_frame("egl-recovery-%d" % recovery_index)',
        "self._wait_visual_verification(",
    )
    positions = [recovery.index(token) for token in recovery_order]
    assert positions == sorted(positions), (
        "StressTest must discard stale GPU handles, recover, recreate/upload from CPU Bitmap, "
        "confirm READY, then present and visually verify"
    )
    require_all(recovery, (
        "surface.isValid()",
        "self.bitmap",
        "self.session_id = recovered_session",
    ), "StressTest recovery preconditions and state update")
    assert 'self._future("delete_texture"' not in recovery, (
        "must not delete a texture handle through a lost EGL session"
    )
    assert "self._delete_texture_worker(" not in recovery, (
        "must not issue deferred texture deletion through a lost EGL session"
    )

    assert "GLES20." not in stress and "GLES30." not in stress and "EGL14." not in stress, (
        "StressTest must not call GLES/EGL directly"
    )
    print(
        "EGL Runtime API bridge PASS: reflection -> DEX Future facade -> serialized Renderer "
        "-> JNI -> native detach/recreate; StressTest bounded wait, optional API gate, "
        "CPU Bitmap rebuild and visual verification contracts are present. "
        "This is static contract coverage, not Android GPU-reset validation."
    )


if __name__ == "__main__":
    main()
