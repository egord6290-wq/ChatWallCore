#!/usr/bin/env python3
import re
"""Static regression guards for the dedicated Engine Render Target Pool soak mode."""
import argparse
import ast
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    source = args.source.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(args.source))

    diagnostics = None
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "ChatWallEngineDiagnostics":
            diagnostics = node
            break
    assert diagnostics is not None, "ChatWallEngineDiagnostics class missing"

    methods = {
        node.name: node
        for node in diagnostics.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    required_methods = (
        "create_settings",
        "_update_diagnostic_overlay",
        "_open_diagnostic_status_ui_test",
        "_open_surface_test",
        "_surface_created",
        "_run_render_target_pool_test",
        "_run_render_target_pool_soak_test",
    )
    for name in required_methods:
        assert name in methods, "required method missing: " + name

    soak = ast.get_source_segment(source, methods["_run_render_target_pool_soak_test"])
    assert "cycles = 120" in soak
    assert "expected_reuses = cycle * 4" in soak
    assert 'final_values["rt_reuses"] != (cycles - 1) * 4' in soak
    assert "pressure_cycles = cycles // 10" in soak
    assert "stable_sizes" in soak and "pressure_sizes" in soak
    assert "rt_allocations" in soak and "rt_reuses" in soak
    assert "rt_pool_misses" in soak and "rt_pool_rejections" in soak
    assert "rt_pool_count" in soak and "rt_pool_bytes" in soak
    assert "rt_active_count" in soak and "gpu_committed_bytes" in soak
    assert "RENDER_TARGET_POOL_SOAK PASS:" in soak
    assert "finally:" in soak and "nativeDeleteTexture" in soak

    overlay = ast.get_source_segment(source, methods["_update_diagnostic_overlay"])
    assert "run_on_ui_thread" in overlay
    assert "setText" in overlay and "setBackgroundColor" in overlay
    assert '"success"' in overlay and '"error"' in overlay
    assert "-652531917" in overlay and "-534746565" in overlay
    assert "-526045902" in overlay and "-646290392" in overlay
    assert "0xD91B2733" not in overlay and "| 0" not in overlay

    status_test = ast.get_source_segment(source, methods["_open_diagnostic_status_ui_test"])
    assert '"Показать PASS"' in status_test
    assert '"Показать FAIL"' in status_test
    assert '"Показать ОТМЕНА"' in status_test
    assert '"success"' in status_test and '"error"' in status_test and '"cancelled"' in status_test
    assert "_update_diagnostic_overlay" in status_test
    assert "native" not in status_test.lower() and "_surface_future" not in status_test
    assert "EGL и Resource Target Pool не запускаются" in status_test

    opener = ast.get_source_segment(source, methods["_open_surface_test"])
    assert "if self._pool_soak_diagnostics:" in opener
    assert "root.addView(status_view, status_params)" in opener
    assert "FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM)" in opener
    assert "SurfaceView без UI-оверлеев" in opener
    assert "setBackgroundColor(-652531917)" in opener

    soak = ast.get_source_segment(source, methods["_run_render_target_pool_soak_test"])
    assert "_update_diagnostic_overlay" in soak
    assert '"█" * filled' in soak and '"░" * (20 - filled)' in soak
    assert '"success")' in soak

    settings = ast.get_source_segment(source, methods["create_settings"])
    assert "Быстрая проверка EGL (автозакрытие)" in settings
    assert "Расширенная GPU-регрессия (долгая)" in settings
    assert "Render Target Pool Soak · 120 циклов" in settings
    assert "Проверка панели статусов (PASS/FAIL/Отмена)" in settings
    assert "_open_diagnostic_status_ui_test" in settings

    opener = ast.get_source_segment(source, methods["_open_surface_test"])
    assert "pool_soak=False" in opener
    assert "self._pool_soak_diagnostics = bool(pool_soak)" in opener

    worker = ast.get_source_segment(source, methods["_surface_created"])
    assert "if self._pool_soak_diagnostics:" in worker
    assert "self._run_render_target_pool_soak_test(renderer_id, generation)" in worker
    assert "elif self._extended_diagnostics:" in worker
    assert "self._run_render_target_pool_test(renderer_id, generation)" in worker

    worker = ast.get_source_segment(source, methods["_surface_created"])
    assert 'self._update_diagnostic_overlay("RENDER TARGET POOL SOAK\\nОТМЕНЕНО' in worker
    assert 'self._update_diagnostic_overlay("RENDER TARGET POOL SOAK\\nFAIL' in worker

    version_match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', source, re.MULTILINE)
    marker_match = re.search(r'^__build_marker__\s*=\s*["\']([^"\']+)["\']', source, re.MULTILINE)
    assert version_match and version_match.group(1)
    assert marker_match and marker_match.group(1)
    print("Engine Render Target Pool Soak static guards: PASS")


if __name__ == "__main__":
    main()
