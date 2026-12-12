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
        "completed_rounds = 0", "self.lifecycle_soak_summaries.append({",
        '"rounds_completed": completed_rounds', '"surface_rebinds": completed_rebinds',
        '"renderer_recreations": completed_renderer_restarts', '"visual_checks": visual_checks',
        '"textures_created": texture_totals["created"]', '"texture_uploads": texture_totals["uploads"]',
        '"texture_draws": texture_totals["draws"]', '"textures_deleted": texture_totals["deleted"]',
        '"cleanup_errors": max(0, len(self.cleanup_errors) - cleanup_errors_at_start)',
        '"elapsed_seconds": max(0.0, time.time() - self.lifecycle_soak_started_at)',
        "_LIFECYCLE_SOAK_MAX_DURATION_SECONDS",
    ):
        assert token in runner, "combined soak contract missing: " + token
    runner_ast = methods["_run_lifecycle_soak"]
    summary_append_in_finally = any(
        isinstance(node, ast.Try) and any(
            isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
            and call.func.attr == "append"
            and isinstance(call.func.value, ast.Attribute)
            and call.func.value.attr == "lifecycle_soak_summaries"
            for statement in node.finalbody for call in ast.walk(statement)
        )
        for node in ast.walk(runner_ast)
    )
    assert summary_append_in_finally, "partial lifecycle results must be retained from finally"
    assert "session.lifecycle_soak_summaries" in source
    for token in (
        "%s run %d: %s",
        "Rounds: %d/%d | Surface rebinds: %d | Renderer recreations: %d | Visual checks: %d",
        "Textures: created=%d uploads=%d draws=%d deleted=%d | Ledger: %s",
        "Suite cleanup errors: %d | Elapsed: %.2fs",
        "Resource scope: StressTest-owned transient handles only",
        '"%s run %d: %s" % (item["suite"], index, item["suite_status"])',
        'str(item["suite"]) + " failure: " + str(item["failure_message"])',
    ):
        assert token in source, "quick summary output missing: " + token
    assert '"texture_ledger_balanced": texture_totals["created"] == texture_totals["deleted"]' in runner
    texture = ast.get_source_segment(source, methods["_run_texture_stress"])
    for token in ("nested=False", '"created": created_total', '"uploads": uploads_total',
                  '"draws": draws_total', '"deleted": deleted_total', "delete_texture"):
        assert token in texture, "texture accounting contract missing: " + token
    print("Combined Lifecycle + Texture Soak guards PASS: 12 rounds, 24 visual attach checks with up to two verified redraw retries, per-run quick summary (including partial failures), texture ledger, bounded deadline, and cleanup error detection.")


if __name__ == "__main__":
    main()
