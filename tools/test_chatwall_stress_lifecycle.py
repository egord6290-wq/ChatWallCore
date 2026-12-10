#!/usr/bin/env python3
"""Static regression guards for bounded ChatWallStressTest renderer lifecycle."""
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
    assert constants.get("_LIFECYCLE_STRESS_CYCLES") == 3
    assert constants.get("_LIFECYCLE_RENDERER_CYCLES") == 3

    methods = {
        node.name: node for node in session.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assert "request_lifecycle_stress" in methods
    assert "_run_lifecycle_stress" in methods
    run = methods["_run_lifecycle_stress"]
    body = ast.get_source_segment(source, run)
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
        assert token in body, "Lifecycle invariant missing: " + token
    assert body.index("self._detach_surface_worker()") < body.index('self._invoke("destroy_renderer"')
    assert body.index('self._invoke("destroy_renderer"') < body.index('self._invoke("create_renderer")')
    assert body.index('self._invoke("create_renderer")') < body.index('"lifecycle-renderer-recreate-%d" % cycle')
    assert not any(isinstance(node, ast.While) for node in ast.walk(run)), (
        "Lifecycle stress must remain bounded; no unbounded while loop"
    )
    assert "GLES20." not in source and "GLES30." not in source, (
        "StressTest must use only the public Engine Runtime API"
    )
    print("Lifecycle guards PASS: bounded Surface rebind and renderer destroy/recreate phases, ordered cleanup, fresh attach, and no direct GLES.")


if __name__ == "__main__":
    main()
