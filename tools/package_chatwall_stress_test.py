#!/usr/bin/env python3
"""Validate and package the standalone ChatWallStressTest consumer."""
import argparse
import ast
from pathlib import Path


REQUIRED = (
    '__id__ = "chatwall_stress_test"',
    '__version__ = "0.7.1-egl-context-recreate-build1"',
    '__build_marker__ = "20261211-stress-egl-context-recreate-001"',
    'sys.modules.get("chatwall_engine")',
    'get_runtime_api',
    '"create_renderer"',
    '"session_state"',
    '"recover_surface"',
    '_EGL_RECOVERY_PROBES = 120',
    '_EGL_RECOVERY_MAX_DURATION_SECONDS = 180',
    'def request_egl_recovery_stress(self):',
    'def _read_egl_session_state(self):',
    'def _recover_egl_session(self, recovery_index, state):',
    'def _run_egl_recovery_stress(self):',
    '_EGL_CONTEXT_RECREATE_CYCLES = 3',
    '_EGL_CONTEXT_RECREATE_MAX_DURATION_SECONDS = 90',
    'def request_egl_context_recreate(self):',
    'def _run_egl_context_recreate(self):',
    'EGL Context Recreate · 3 цикла',
    'CONTEXT_RECREATE completed',
    'EGL Loss Recovery Stress',
    'No EGL_CONTEXT_LOST event was observed',
    '"attach_surface"',
    '"upload_bitmap"',
    '"draw_texture_tint"',
    '"frame_end"',
    'def _worker_loop(self):',
    'def engine_is_current(self, runtime):',
    'ENGINE_GONE',
    'Reuse renderer after Surface recreation',
    '_TEXTURE_STRESS_CYCLES = 3',
    '_LIFECYCLE_STRESS_CYCLES = 3',
    '_LIFECYCLE_RENDERER_CYCLES = 3',
    '_LIFECYCLE_SOAK_ROUNDS = 12',
    '_LIFECYCLE_SOAK_INTERVAL_SECONDS = 1.0',
    '_LIFECYCLE_SOAK_MAX_DURATION_SECONDS = 180',
    'def request_lifecycle_soak(self):',
    'def _check_lifecycle_soak_deadline(self, stage):',
    'def _run_lifecycle_soak(self):',
    'Lifecycle Soak · 12 раундов / 180с лимит',
    '_EFFECTS_STRESS_CYCLES = 2',
    '"create_render_target"',
    '"execute_effects"',
    'def request_effects_stress(self):',
    'def request_multiconsumer_stress(self):',
    'def request_soak_stress(self):',
    'def _run_soak_stress(self):',
    '_SOAK_ROUNDS = 4',
    '_SOAK_INTERVAL_SECONDS = 2.0',
    '_SOAK_MAX_DURATION_SECONDS = 180',
    '_SOAK_MAX_LATENCY_SAMPLES = 2048',
    'def _soak_heap_sample(self):',
    'def _soak_latency_summary(self):',
    'Soak transient-resource baseline PASS',
    'Engine API/Future wall-time ms (not pure GPU time)',
    'Java heap observations MiB',
    'Engine-global/native/GPU resource baseline is unavailable',
    'def _run_multiconsumer_stress(self):',
    'Multi-consumer Integration Stress',
    'self._run_texture_stress()',
    'self._run_effects_stress()',
    'External renderer handles are not exposed by the public API',
    'def _effect_java_arrays(self, pass_types, parameters):',
    'def _present_effect_target(self, target_id, cycle, profile_name, expected_grid):',
    'def _effects_reference_grid(self, pass_types, parameters):',
    'def _reference_blur(self, source, radius):',
    'def _reference_sample_linear(image, x, y):',
    'Precompute the exact bilinear coordinate pairs',
    'x_samples = []',
    'y_samples = []',
    'for x0, x1, fraction, weight in x_samples[x]:',
    'for y0, y1, fraction, weight in y_samples[y]:',
    'def _reference_bitmap_pixels(self, bitmap):',
    'def _arm_visual_reference_verification(self, expected_grid, cycle, visual_label):',
    'visual_mode == "reference"',
    'reference_matches=%d/16',
    'expected_grids.get(profile_name)',
    'if expected_grid is None:',
    'lazy preparation',
    'def _run_effects_stress(self):',
    'mixed-chain-8',
    'max_passes=8',
    'def request_lifecycle_stress(self):',
    'def _run_lifecycle_stress(self):',
    'def request_surface_texture_recreation_stress(self):',
    'def _replace_texture_view_worker(self, previous_surface_texture, cycle):',
    'new_view.setSurfaceTextureListener(callbacks)',
    'def _run_surface_texture_recreation_stress(self):',
    'SurfaceTexture Recreation Stress',
    'surface_recreation_destroyed_event',
    'Old TextureView SurfaceTexture destruction confirmed',
    'def on_surface_updated(self, generation):',
    'def _arm_visual_verification(self, expected_bitmap, cycle, visual_label="lifecycle", visual_mode="match"):',
    'def _wait_visual_verification(self, cycle, timeout_seconds=3.0, visual_label="lifecycle"):',
    'VISUAL PASS:',
    'VISUAL FAIL:',
    'Surface rebind cycle',
    'renderer recreation cycle',
    'completed_renderer_restarts',
    'self._invoke("destroy_renderer", Integer(previous_renderer))',
    'self._invoke("create_renderer")',
    'def request_texture_stress(self):',
    'def _run_texture_stress(self):',
    'def finish_report(self, session):',
    'report_finalized',
    'Texture Stress',
    'Effects Stress',
    'visual_mode == "different"',
    'def _finalize_failure(self):',
    'def _shutdown_worker(self):',
    'def on_surface_destroyed(self, surface_texture, generation):',
    'return False',
    'pending_surface_textures',
    'Surface cleanup queued asynchronously',
    'surface_detach_confirmed',
    'SurfaceTexture retained because Engine detach was not confirmed.',
    'def _release_surface_texture(self, surface_texture):',
    '_FUTURE_TIMEOUT_SECONDS = 15',
    'future.get(int(_FUTURE_TIMEOUT_SECONDS), TimeUnit.SECONDS)',
    'time.sleep(0)',
    'return False',
    'pending_surface_textures',
    'future.get(int(_FUTURE_TIMEOUT_SECONDS), TimeUnit.SECONDS)',
    'def log_event(self, run_id, stage, message):',
    'def log_exception(self, message, error, run_id=None):',
    'def _show_logs_dialog(self, context):',
    'def _copy_logs(self, context):',
    'def _copy_report(self, context):',
    'def _save_logs(self):',
    '_LOG_LIMIT = 2000',
    'ChatWallStressTest report',
    'Run report finalized.',
    'CLEANUP_ERROR',
    'TRACE:',
    'run_id',
)
FORBIDDEN = (
    'CHATWALL DEX BEGIN',
    'CHATWALL NATIVE BEGIN',
    'base64.b64decode',
    'lzma.decompress',
    'libwlc_graphics.so',
    'ChatWallCore.dex',
    'native_api["',
    'GLES20.',
    'GLES30.',
    'completed.wait(5.0)',
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    source = args.source.read_text(encoding="utf-8")
    missing = [token for token in REQUIRED if token not in source]
    forbidden = [token for token in FORBIDDEN if token in source]
    if missing:
        raise SystemExit("StressTest source missing required runtime/logging markers: " + repr(missing))
    if forbidden:
        raise SystemExit("StressTest must not embed Engine payloads or call GLES directly: " + repr(forbidden))

    ast.parse(source, filename=str(args.source))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(source, encoding="utf-8", newline="\n")
    compile(source, str(args.output), "exec")
    print("Created %s (%d bytes)" % (args.output, args.output.stat().st_size))


if __name__ == "__main__":
    main()
