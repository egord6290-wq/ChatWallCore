#!/usr/bin/env python3
"""Static regression guards for combined lifecycle and texture soak mode."""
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
    assert constants.get("_LIFECYCLE_SOAK_ROUNDS") == 12
    assert constants.get("_LIFECYCLE_SOAK_MAX_DURATION_SECONDS") == 180
    methods = {n.name: n for n in session.body if isinstance(n, ast.FunctionDef)}
    for name in ("request_lifecycle_soak", "request_lifecycle_texture_soak",
                 "_queue_lifecycle_soak", "_run_lifecycle_soak", "_run_texture_stress",
                 "_check_lifecycle_soak_deadline"):
        assert name in methods, "missing method: " + name
    request = ast.get_source_segment(source, methods["request_lifecycle_texture_soak"])
    assert "_queue_lifecycle_soak(True)" in request
    runner = ast.get_source_segment(source, methods["_run_lifecycle_soak"])
    for token in (
        "with_texture_stress=False", "Lifecycle + Texture Soak",
        "self._attach_and_smoke(", "visual_cycle=round_index * 2 - 1",
        "visual_cycle=round_index * 2",
        'visual_label="lifecycle soak rebind",\n                    visual_retry_count=2,',
        'visual_label="lifecycle soak renderer recreation",\n                    visual_retry_count=2,',
        "self._run_texture_stress(nested=True)",
        "texture_totals[key] += stats[key]", "cleanup_errors_at_start",
        'texture_totals["created"] != texture_totals["deleted"]',
        "Lifecycle + Texture Soak texture ledger:",
        "_LIFECYCLE_SOAK_MAX_DURATION_SECONDS",
    ):
        assert token in runner, "combined soak contract missing: " + token
    texture = ast.get_source_segment(source, methods["_run_texture_stress"])
    for token in ("nested=False", '"created": created_total', '"uploads": uploads_total',
                  '"draws": draws_total', '"deleted": deleted_total', "delete_texture"):
        assert token in texture, "texture accounting contract missing: " + token
    print("Combined Lifecycle + Texture Soak guards PASS: 12 rounds, 24 visual attach checks with up to two verified redraw retries, texture upload/draw/delete accounting, bounded deadline, and cleanup error detection.")


if __name__ == "__main__":
    main()
