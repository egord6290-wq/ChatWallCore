#!/usr/bin/env python3
"""Static regression guard for bounded ChatWallStressTest diagnostic log UI refreshes."""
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
    plugin = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    try:
                        constants[target.id] = ast.literal_eval(node.value)
                    except Exception:
                        pass
        if isinstance(node, ast.ClassDef) and node.name == "ChatWallStressTestPlugin":
            plugin = node
    assert plugin is not None, "ChatWallStressTestPlugin is missing"
    assert constants.get("_LOG_LIMIT") == 2000
    assert constants.get("_LOG_VIEW_REFRESH_INTERVAL_SECONDS") == 2.0

    methods = {
        node.name: node for node in plugin.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    for name in ("__init__", "log", "_refresh_log_view", "finish_report"):
        assert name in methods, "missing method: " + name

    init_source = ast.get_source_segment(source, methods["__init__"])
    for token in (
        "self._log_view_refresh_pending = False",
        "self._log_view_refresh_force_pending = False",
        "self._log_view_last_refresh_at = 0.0",
    ):
        assert token in init_source, "missing refresh state: " + token

    log_source = ast.get_source_segment(source, methods["log"])
    assert "self._refresh_log_view()" in log_source
    assert "run_on_ui_thread" not in log_source, (
        "log() must not enqueue a UI refresh directly for every log entry"
    )

    refresh = methods["_refresh_log_view"]
    refresh_source = ast.get_source_segment(source, refresh)
    for token in (
        "def _refresh_log_view(self, force=False)",
        "time.monotonic()",
        "self._log_view_refresh_pending",
        "if not force and now - self._log_view_last_refresh_at < _LOG_VIEW_REFRESH_INTERVAL_SECONDS:",
        'content = "\\n".join(self._log_lines)',
        "run_on_ui_thread(update)",
        "self._log_view_refresh_pending = False",
        "self._log_view_last_refresh_at = time.monotonic()",
        "self._refresh_log_view(force=True)",
    ):
        assert token in refresh_source, "bounded/coalesced UI refresh invariant missing: " + token

    finish = ast.get_source_segment(source, methods["finish_report"])
    assert "self._refresh_log_view(force=True)" in finish, (
        "final report must force the latest log view refresh"
    )
    print(
        "Log UI refresh guards PASS: bounded two-second refresh cadence, "
        "single pending UI update, force-coalesced final refresh, and no per-log UI dispatch."
    )


if __name__ == "__main__":
    main()
