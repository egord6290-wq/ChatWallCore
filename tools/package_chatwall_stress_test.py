#!/usr/bin/env python3
"""Validate and package the standalone ChatWallStressTest consumer."""
import argparse
import ast
from pathlib import Path


REQUIRED = (
    '__id__ = "chatwall_stress_test"',
    '__version__ = "0.5.1-surface-recreation-fix-build1"',
    '__build_marker__ = "20261211-stress-surface-recreate-fix-001"',
    'sys.modules.get("chatwall_engine")',
    'get_runtime_api',
    '"create_renderer"',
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
    'def _arm_visual_verification(self, expected_bitmap, cycle, visual_label="lifecycle"):',
    'def _wait_visual_verification(self, cycle, timeout_seconds=3.0, visual_label="lifecycle"):',
    'VISUAL PASS:',
    'VISUAL FAIL:',
    'Surface detach/reattach',
    'renderer_recreated=0',
    'def request_texture_stress(self):',
    'def _run_texture_stress(self):',
    'def finish_report(self, session):',
    'report_finalized',
    'Texture Stress',
    'def _finalize_failure(self):',
    'def _shutdown_worker(self):',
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
