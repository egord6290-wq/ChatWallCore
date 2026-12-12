#!/usr/bin/env python3
"""Static regression guards for repeated healthy-session EGL recovery API checks."""
import argparse
import ast
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    source = args.source.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(args.source))
    constants = {}
    session = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    try:
                        constants[target.id] = ast.literal_eval(node.value)
                    except Exception:
                        pass
        if isinstance(node, ast.ClassDef) and node.name == "StressTestSession":
            session = node
    assert session is not None
    assert constants.get("_EGL_RECOVERY_API_GUARD_ITERATIONS") == 12
    methods = {n.name: n for n in session.body if isinstance(n, ast.FunctionDef)}
    assert "_run_egl_recovery_api_guard" in methods
    assert "_run_egl_context_recreate" in methods
    guard = ast.get_source_segment(source, methods["_run_egl_recovery_api_guard"])
    for token in (
        "range(1, iterations + 1)",
        'self._future("recover_surface", Integer(self.renderer_id), surface)',
        "before_state != _EGL_SESSION_READY",
        "recovered_session != 0",
        "after_state != _EGL_SESSION_READY",
        "final_state != _EGL_SESSION_READY",
        "self.renderer_id != original_renderer",
        "self.session_id != original_session",
        "self.texture_id != original_texture",
        "self.surface is not surface",
        "self._run_frame(",
        "self._wait_visual_verification(",
        "EGL_RECOVERY_API_GUARD completed",
        "Positive recovery from SESSION_SURFACE_LOST/SESSION_CONTEXT_LOST remains NOT_EXERCISED",
    ):
        assert token in guard, "repeated guard contract missing: " + token
    run = ast.get_source_segment(source, methods["_run_egl_context_recreate"])
    assert "self._run_egl_recovery_api_guard(_EGL_RECOVERY_API_GUARD_ITERATIONS)" in run
    assert run.index("_run_egl_recovery_api_guard") < run.index("for cycle in range(1, _EGL_CONTEXT_RECREATE_CYCLES + 1)")
    assert "GLES20." not in source and "GLES30." not in source and "EGL14." not in source
    assert "libwlc_graphics.so" not in source and "ChatWallCore.dex" not in source
    print("EGL recovery guard soak PASS: 12 bounded READY-state calls, ownership/state invariants, frame readback, and explicit NOT_EXERCISED classification.")
    

if __name__ == "__main__":
    main()
