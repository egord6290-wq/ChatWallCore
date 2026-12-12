#!/usr/bin/env python3
"""Static regression guards for ChatWallStressTest EGL loss recovery probe."""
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
    assert session is not None, "StressTestSession is missing"

    expected = {
        "_EGL_RECOVERY_PROBES": 120,
        "_EGL_RECOVERY_INTERVAL_SECONDS": 1.0,
        "_EGL_RECOVERY_MAX_DURATION_SECONDS": 180,
        "_EGL_RECOVERY_MAX_RECOVERIES": 4,
        "_EGL_RECOVERY_EXTENDED_PROBES": 600,
        "_EGL_RECOVERY_EXTENDED_MAX_DURATION_SECONDS": 660,
        "_EGL_SESSION_READY": 0,
        "_EGL_SESSION_SURFACE_LOST": 1,
        "_EGL_SESSION_CONTEXT_LOST": 2,
        "_EGL_SESSION_UNKNOWN": 3,
    }
    for name, value in expected.items():
        assert constants.get(name) == value, "%s must remain %r" % (name, value)

    methods = {
        node.name: node for node in session.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    for name in (
        "_read_egl_session_state",
        "_recover_egl_session",
        "request_egl_recovery_stress",
        "request_egl_recovery_extended_stress",
        "_queue_egl_recovery_stress",
        "_run_egl_recovery_stress",
    ):
        assert name in methods, "missing EGL recovery method: " + name

    required_api = next(
        node.value for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "_REQUIRED_API"
                for target in node.targets)
    )
    required_api_values = ast.literal_eval(required_api)
    assert "session_state" not in required_api_values
    assert "recover_surface" not in required_api_values

    request = ast.get_source_segment(source, methods["request_egl_recovery_stress"])
    assert "_EGL_RECOVERY_PROBES" in request and '"standard"' in request
    extended_request = ast.get_source_segment(source, methods["request_egl_recovery_extended_stress"])
    assert "_EGL_RECOVERY_EXTENDED_PROBES" in extended_request and '"extended"' in extended_request
    queue = ast.get_source_segment(source, methods["_queue_egl_recovery_stress"])
    for token in (
        'self.api.get("session_state")',
        'self.api.get("recover_surface")',
        "self.egl_recovery_queued",
        "self.egl_recovery_active",
        "int(probes), int(max_duration), str(profile)",
    ):
        assert token in queue, "EGL recovery request guard missing: " + token

    recover = ast.get_source_segment(source, methods["_recover_egl_session"])
    order = (
        "previous_texture = self.texture_id",
        "self.texture_id = 0",
        '"recover_surface"',
        '"create_texture"',
        '"upload_bitmap"',
        "recovered_state = self._read_egl_session_state()",
        'self._run_frame("egl-recovery-%d" % recovery_index)',
        'self._wait_visual_verification(',
    )
    positions = [recover.index(token) for token in order]
    assert positions == sorted(positions), "recovery must discard stale handles, reattach, re-upload CPU Bitmap, then present"
    assert 'self._future("delete_texture"' not in recover
    assert "self._delete_texture_worker(" not in recover, (
        "lost-context texture handles must never be deleted through the lost session"
    )
    assert "surface.isValid()" in recover
    failure_branch = recover[recover.index("if recovered_session <= 0:"):recover.index("self.session_id = recovered_session")]
    assert "post_failure_state = self._read_egl_session_state()" in failure_branch
    assert "if post_failure_state == _EGL_SESSION_UNKNOWN:" in failure_branch
    assert "recover_surface failed without confirmed detach" in failure_branch
    assert "self.bitmap" in recover

    run = methods["_run_egl_recovery_stress"]
    run_source = ast.get_source_segment(source, run)
    for token in (
        "recovery_attempts = 0",
        "recovery_successes = 0",
        "recovery_failures = 0",
        "probe_frames_presented = 0",
        "recovery_attempts += 1",
        "recovery_successes += 1",
        "recovery_failures += 1",
        "self.egl_recovery_summaries.append(summary)",
        '"EGL_RECOVERY_SUMMARY profile=%s suite=%s checks=%d/%d',
        '"failures": 1 if suite_status == "FAIL" else 0',
        "context_loss_validation",
        "range(1, probe_limit + 1)",
        "duration_limit",
        "_EGL_SESSION_SURFACE_LOST",
        "_EGL_SESSION_CONTEXT_LOST",
        "recover_if_lost",
        "No EGL_CONTEXT_LOST event was observed",
        "time.sleep(_EGL_RECOVERY_INTERVAL_SECONDS)",
        "self.egl_recovery_active = False",
    ):
        assert token in run_source, "bounded recovery probe invariant missing: " + token
    assert not any(isinstance(node, ast.While) for node in ast.walk(run)), (
        "EGL recovery probe must use a bounded loop"
    )
    assert "synthetic EGL/GL context loss is injected" in run_source
    progress = ast.get_source_segment(source, methods["set_egl_progress"])
    for token in ("completed, total", "Кадры:", "context_losses", "surface_losses", "recoveries", "self.set_status(value)"):
        assert token in progress, "live EGL progress indicator missing: " + token
    for token in ("self.set_egl_progress(0,", "self.set_egl_progress(probes_completed,", "COMPLETED · NOT EXERCISED", "Window closed by user", "self.report(\"CANCELLED\""):
        assert token in run_source, "EGL progress/cancellation behavior missing: " + token
    assert 'self.report("FAIL", profile_label + " failed: " + str(error))' in run_source

    for name in (
        "request_texture_stress",
        "request_effects_stress",
        "request_multiconsumer_stress",
        "request_soak_stress",
        "request_lifecycle_stress",
        "request_lifecycle_soak",
        "request_surface_texture_recreation_stress",
    ):
        method_source = ast.get_source_segment(source, methods[name])
        if name == "request_lifecycle_soak":
            method_source = ast.get_source_segment(source, methods["_queue_lifecycle_soak"])
        assert "self.egl_recovery_queued or self.egl_recovery_active" in method_source, (
            "%s must reject concurrent requests during EGL Recovery Stress" % name
        )

    for token in ("QUICK SUMMARY", "def _copy_summary(self, context):", "Краткая сводка", "_last_summary", '"Failures: %d" % item["failures"]'):
        assert token in source, "compact summary/copy action missing: " + token
    assert 'EGL Recovery · 120 проверок / 180с' in source
    assert 'EGL Recovery Extended · 10 мин' in source
    assert 'EGL Loss Recovery Extended' in source
    assert 'EGL LOSS RECOVERY' in source
    assert "GLES20." not in source and "GLES30." not in source
    assert "libwlc_graphics.so" not in source and "ChatWallCore.dex" not in source
    print("EGL recovery guards PASS: optional Runtime API handshake, real loss classification, stale-handle discard, CPU Bitmap rebuild, visual presentation, bounded probes, and mutual exclusion.")


if __name__ == "__main__":
    main()
