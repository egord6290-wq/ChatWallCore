#!/usr/bin/env python3
"""Static regression guards for real-driver EGL context recreation mode."""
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
    assert constants.get("_EGL_CONTEXT_RECREATE_CYCLES") == 3
    assert constants.get("_EGL_CONTEXT_RECREATE_MAX_DURATION_SECONDS") == 90
    assert constants.get("_EGL_RECOVERY_API_GUARD_ITERATIONS") == 12
    methods = {n.name: n for n in session.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for name in ("_check_egl_context_recreate", "request_egl_context_recreate", "_run_egl_context_recreate", "_run_egl_recovery_api_guard"):
        assert name in methods, "missing method: " + name
    request = ast.get_source_segment(source, methods["request_egl_context_recreate"])
    for token in ("self.ready", "self.surface_texture is None", "self.egl_context_recreate_queued",
                  "self.egl_context_recreate_active", "self.ops.put((self._run_egl_context_recreate, ()))",
                  "self.egl_context_recreate_last_finished_at", "duplicate tap debounce (3-second post-run cooldown)"):
        assert token in request, "request guard missing: " + token
    run = ast.get_source_segment(source, methods["_run_egl_context_recreate"])
    for token in ("guard_completed = self._run_egl_recovery_api_guard",
                  "self.egl_context_recreate_summaries.append({",
                  '"suite_status": suite_status', '"guard_completed": guard_completed',
                  '"cycles_completed": completed', '"elapsed_seconds": max(0.0",
                  "self.egl_context_recreate_last_finished_at = finished_at"):
        assert token in run, "summary/debounce accounting missing: " + token
    check = ast.get_source_segment(source, methods["_check_egl_context_recreate"])
    assert "_EGL_CONTEXT_RECREATE_MAX_DURATION_SECONDS" in check
    assert "self.egl_context_recreate_started_at" in check
    guard = ast.get_source_segment(source, methods["_run_egl_recovery_api_guard"])
    for token in ("range(1, iterations + 1)", '"recover_surface"', "Integer(self.renderer_id), surface",
                  "before_state != _EGL_SESSION_READY", "recovered_session > 0", "recovered_session != 0",
                  "after_state != _EGL_SESSION_READY", "final_state != _EGL_SESSION_READY",
                  "self.session_id != original_session", "self.texture_id != original_texture",
                  'self._run_frame("egl-recovery-api-guard-%d" % iteration)',
                  "self._wait_visual_verification(100 + iteration", "EGL_RECOVERY_API_GUARD completed",
                  "Positive recovery from SESSION_SURFACE_LOST/SESSION_CONTEXT_LOST remains NOT_EXERCISED"):
        assert token in guard, "recovery API guard contract missing: " + token
    assert run.index("self._run_egl_recovery_api_guard(_EGL_RECOVERY_API_GUARD_ITERATIONS)") < run.index("for cycle in range(1, _EGL_CONTEXT_RECREATE_CYCLES + 1)")
    order = ("self._detach_surface_worker()", 'self._invoke("destroy_renderer"',
             'self._invoke("create_renderer")', "self._attach_and_smoke(",
             "self._read_egl_session_state()", "CONTEXT_RECREATE completed")
    assert [run.index(x) for x in order] == sorted(run.index(x) for x in order)
    for token in ("_EGL_CONTEXT_RECREATE_CYCLES",
                  "original_surface_texture", "self.surface_detach_confirmed", "visual_cycle=40 + cycle",
                  'self.report("CANCELLED"', 'self.report("FAIL"',
                  "does NOT simulate or validate recovery from EGL_CONTEXT_LOST", "self.set_status("):
        assert token in run, "safety/progress contract missing: " + token
    assert "recover_surface" not in run
    assert "visual_retry_count=2" in run
    assert "retry_count=visual_retry_count" in source
    assert "expected_grid" in source and "observed_grid" in source
    assert "GLES20." not in source and "GLES30." not in source
    assert "libwlc_graphics.so" not in source and "ChatWallCore.dex" not in source
    assert 'EGL Context Recreate · 3 цикла' in source
    print("EGL context recreation guards PASS: bounded real-driver lifecycle, visual verification, progress, cancellation, and explicit distinction from EGL_CONTEXT_LOST.")


if __name__ == "__main__":
    main()
