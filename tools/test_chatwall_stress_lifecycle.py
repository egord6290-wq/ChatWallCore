#!/usr/bin/env python3
"""Static regression guards for bounded ChatWallStressTest lifecycle suites."""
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
        "_LIFECYCLE_STRESS_CYCLES": 3,
        "_LIFECYCLE_RENDERER_CYCLES": 3,
        "_LIFECYCLE_SOAK_ROUNDS": 12,
        "_LIFECYCLE_SOAK_INTERVAL_SECONDS": 1.0,
        "_LIFECYCLE_SOAK_MAX_DURATION_SECONDS": 180,
        "_LIFECYCLE_SOAK_MAX_LATENCY_SAMPLES": 512,
    }
    for name, value in expected.items():
        assert constants.get(name) == value, "%s must remain %r" % (name, value)

    methods = {
        node.name: node for node in session.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    for name in (
        "request_lifecycle_stress",
        "_run_lifecycle_stress",
        "request_lifecycle_soak",
        "_check_lifecycle_soak_deadline",
        "_run_lifecycle_soak",
    ):
        assert name in methods, "missing lifecycle method: " + name

    short_run = ast.get_source_segment(source, methods["_run_lifecycle_stress"])
    for token in (
        "range(1, _LIFECYCLE_STRESS_CYCLES + 1)",
        "range(1, _LIFECYCLE_RENDERER_CYCLES + 1)",
        "self._detach_surface_worker()",
        'self._invoke("destroy_renderer", Integer(previous_renderer))',
        'self._invoke("create_renderer")',
        "self.plugin.engine_is_current(self.runtime)",
        '"lifecycle-renderer-recreate-%d" % cycle',
        "completed_rebinds",
        "completed_renderer_restarts",
        "self._attach_and_smoke(",
    ):
        assert token in short_run, "short Lifecycle Stress invariant missing: " + token
    assert short_run.index("self._detach_surface_worker()") < short_run.index('self._invoke("destroy_renderer"')
    assert short_run.index('self._invoke("destroy_renderer"') < short_run.index('self._invoke("create_renderer")')
    assert not any(isinstance(node, ast.While) for node in ast.walk(methods["_run_lifecycle_stress"])), (
        "short Lifecycle Stress must remain bounded"
    )

    soak_run = methods["_run_lifecycle_soak"]
    soak_source = ast.get_source_segment(source, soak_run)
    deadline_source = ast.get_source_segment(source, methods["_check_lifecycle_soak_deadline"])
    assert "self.plugin.engine_is_current(self.runtime)" in deadline_source
    for token in (
        "range(1, _LIFECYCLE_SOAK_ROUNDS + 1)",
        "self._check_lifecycle_soak_deadline",
        "time.sleep(_LIFECYCLE_SOAK_INTERVAL_SECONDS)",
        "self._detach_surface_worker()",
        'self._invoke("destroy_renderer", Integer(previous_renderer))',
        'self._invoke("create_renderer")',
        '"lifecycle-soak-rebind-%d" % round_index',
        '"lifecycle-soak-renderer-%d" % round_index',
        "completed_rebinds",
        "completed_renderer_restarts",
        "visual_checks",
        "self.lifecycle_soak_active = False",
        "EGL context-loss recovery is not exercised",
    ):
        assert token in soak_source, "Lifecycle Soak invariant missing: " + token
    assert soak_source.index("self._detach_surface_worker()") < soak_source.index('self._invoke("destroy_renderer"')
    assert soak_source.index('self._invoke("destroy_renderer"') < soak_source.index('self._invoke("create_renderer")')
    assert not any(isinstance(node, ast.While) for node in ast.walk(soak_run)), (
        "Lifecycle Soak must remain bounded; no unbounded while loop"
    )

    for name in (
        "request_texture_stress",
        "request_effects_stress",
        "request_multiconsumer_stress",
        "request_soak_stress",
        "request_lifecycle_stress",
        "request_surface_texture_recreation_stress",
    ):
        method_source = ast.get_source_segment(source, methods[name])
        assert "self.lifecycle_soak_queued or self.lifecycle_soak_active" in method_source, (
            "%s must reject concurrent requests during Lifecycle Soak" % name
        )

    future_source = ast.get_source_segment(source, methods["_future"])
    assert "lifecycle_soak_started_at" in future_source
    assert "_LIFECYCLE_SOAK_MAX_DURATION_SECONDS" in future_source
    assert "cleanup_methods" in future_source and "name not in cleanup_methods" in future_source, (
        "Lifecycle Soak deadline must never block cleanup operations"
    )
    assert 'Lifecycle Soak · 12 раундов / 180с лимит' in source
    assert "GLES20." not in source and "GLES30." not in source, (
        "StressTest must use only the public Engine Runtime API"
    )
    print("Lifecycle guards PASS: existing short suite retained; 12-round bounded Surface/Renderer soak, visual checks, deadline, serialization, cleanup ordering, and public API boundary.")


if __name__ == "__main__":
    main()
