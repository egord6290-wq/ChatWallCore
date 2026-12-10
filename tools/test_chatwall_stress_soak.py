#!/usr/bin/env python3
"""Static regression guards for the bounded ChatWallStressTest combined soak."""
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
        "_SOAK_ROUNDS": 4,
        "_SOAK_INTERVAL_SECONDS": 2.0,
        "_SOAK_MAX_DURATION_SECONDS": 180,
        "_SOAK_MAX_LATENCY_SAMPLES": 2048,
    }
    for name, value in expected.items():
        assert constants.get(name) == value, "%s must remain %r" % (name, value)

    methods = {
        node.name: node for node in session.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    required = (
        "request_soak_stress",
        "_run_soak_stress",
        "_soak_heap_sample",
        "_soak_latency_summary",
        "_run_texture_stress",
        "_run_effects_stress",
        "_run_frame",
        "_future",
    )
    for name in required:
        assert name in methods, "missing method: " + name

    soak = methods["_run_soak_stress"]
    soak_source = ast.get_source_segment(source, soak)
    for token in (
        "range(1, _SOAK_ROUNDS + 1)",
        "time.sleep(_SOAK_INTERVAL_SECONDS)",
        "_SOAK_MAX_DURATION_SECONDS",
        "self.closed",
        "self._run_texture_stress()",
        "self._run_effects_stress()",
        'self._run_frame("soak-checkpoint-%d" % round_index)',
        "self.plugin.engine_is_current(self.runtime)",
        "self.soak_texture_created != self.soak_texture_deleted",
        "self.soak_render_targets_created != self.soak_render_targets_deleted",
        "persistent renderer/session/texture identity",
    ):
        assert token in soak_source, "soak guard missing: " + token

    assert not any(isinstance(node, ast.While) for node in ast.walk(soak)), (
        "Soak must not contain an unbounded while loop"
    )
    assert "gc.collect" not in source, "Soak must not force garbage collection"
    assert "GLES20." not in source and "GLES30." not in source, (
        "StressTest must use only the public Engine Runtime API"
    )

    future_source = ast.get_source_segment(source, methods["_future"])
    assert "_SOAK_MAX_LATENCY_SAMPLES" in future_source
    assert "cleanup_methods" in future_source and "name not in cleanup_methods" in future_source, (
        "The soak deadline must never block resource cleanup"
    )
    assert "self.soak_stress_active" in future_source
    assert "Future wall time" in future_source

    for name in (
        "request_texture_stress",
        "request_effects_stress",
        "request_lifecycle_stress",
        "request_surface_texture_recreation_stress",
        "request_multiconsumer_stress",
    ):
        method_source = ast.get_source_segment(source, methods[name])
        assert "self.soak_stress_queued or self.soak_stress_active" in method_source, (
            "%s must reject concurrent suite requests during Soak" % name
        )

    assert 'Soak · 4 раунда / 180с лимит' in source, "Soak UI control must show the default and maximum duration"
    assert "Engine-global/native/GPU resource baseline is unavailable" in source
    assert "Java heap observations MiB" in source
    print("Combined Soak guards PASS: bounded rounds/time, cancellation, serialized workloads, local resource ledger, latency cap, and honest unavailable metrics.")


if __name__ == "__main__":
    main()
