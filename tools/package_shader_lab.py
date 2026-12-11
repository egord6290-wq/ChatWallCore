#!/usr/bin/env python3
"""Package the standalone Shader Lab consumer without Engine payloads."""
import argparse
import ast
from pathlib import Path


REQUIRED = (
    '__id__ = "chatwall_shader_lab"',
    '__version__ = "0.3.0-custom-shader-build17"',
    '__build_marker__ = "20261212-shader-lab-window-stability-002"',
    'get_runtime_api',
    '"draw_channels"',
    '"draw_texture_tint"',
    '"blur_texture"',
    '"execute_effects"',
    '"create_render_target"',
    '"Normal → Tint → Blur"',
    '"color_adjust"',
    'Color Adjust · ручная настройка',
    "def _prepare_blur_effect(self):",
    "self.blur_radius = 8",
    "self.texture_size = 256",
    "self.texture_benchmark_running = False",
    "def benchmark_texture_size(self, size):",
    "def benchmark_upload_lifecycle(self, size):",
    "def benchmark_gpu_resource_reuse(self):",
    "def run_custom_shader_failure_recovery_test(self):",
    "def run_custom_shader_lifecycle_stability_test(self):",
    "def run_custom_shader_pipeline_validation(self):",
    "def _run_custom_shader_pipeline_validation(self, inject_failure=False, release_busy=True):",
    "def run_custom_shader_pipeline_failure_recovery(self):",
    "def _run_custom_shader_pipeline_failure_recovery_worker(self):",
    "EXPECTED PIPELINE FAILURE observed at pass 2:",
    "if (inject_failure and index == 1 and",
    "self.plugin.log_exception(\"Shader Pipeline Validation failed\", error)",
    "self.plugin.log_exception(\"Shader Pipeline Failure & Recovery FAILED\", error)",
    "PIPELINE FAILURE RECOVERY CHECK PASS:",
    "SHADER PIPELINE FAILURE & RECOVERY PASS:",
    "def run_custom_shader_pipeline_resize_soak(self):",
    "def _run_custom_shader_pipeline_resize_soak_worker(self):",
    "def _resize_texture_view_width_worker(self, fraction):",
    "self.dialog_window_width = 0",
    "Dialog width locked for Surface resize tests:",
    '_Runnable = _J("java.lang.Runnable")',
    "class _PostRunnable(dynamic_proxy(_Runnable)):",
    "decor.post(_PostRunnable(lock_dialog_width))",
    "pipeline_resize_soak_active",
    "surface_resize_event",
    "surface_size_revision",
    "PIPELINE SURFACE RESIZE",
    "PIPELINE SOAK CYCLE",
    "SHADER PIPELINE RESIZE & SOAK PASS:",
    "Pipeline Resize & Soak · 12 cycles",
    "Pipeline previous preview cleanup:",
    "execution_descriptor_id = 0 if inject_failure and index == 1 else descriptor_id",
    "custom.shader_lab.pipeline.invert",
    "custom.shader_lab.pipeline.sepia",
    "custom.shader_lab.pipeline.grayscale",
    "PIPELINE PASS %d/3 PASS:",
    "SHADER PIPELINE VALIDATION PASS:",
    "source_immutable=true",
    "format=RGBA8",
    "self.pipeline_output_target_id = 0",
    "pipeline_preview",
    "Shader Pipeline Validation · 3 passes",
    "def _run_custom_shader_lifecycle_stability_test(self):",
    "SHADER LIFECYCLE & STABILITY PASS:",
    "Lifecycle shader cycle",
    "Lifecycle Surface cycle",
    "session_recreations = 3",
    "parameter_updates_per_registration",
    "Shader Lifecycle & Stability",
    "self.surface_texture = surface_texture",
    "self.surface_texture = None",
    "def run_shader_session_stress_test(self):",
    "def _run_shader_session_stress_worker(self):",
    "surface_ready = threading.Event()",
    "shutdown_complete = threading.Event()",
    "worker_stopped = threading.Event()",
    "self.renderer_destroyed = True",
    "self.surface_detached = True",
    "SHADER SESSION STRESS PASS:",
    "Shader Session Stress · 5 полных циклов открытия/закрытия окна",
    "def _run_custom_shader_failure_recovery_worker(self):",
    "EXPECTED shader compile failure observed:",
    "EXPECTED descriptor rejection observed:",
    "RECOVERY PASS: valid shader rendered after compile/interface failures",
    "Queued custom render safely cancelled before unregister",
    "FAILURE & RECOVERY PASS:",
    "Проверка ошибок GLSL и восстановления",
    "Engine-owned vertex shader remains unchanged",
    "def _run_gpu_resource_reuse_benchmark(self):",
    "target_reallocations=0",
    "bitmap_uploads=0",
    "GPU resource reuse summary:",
    "effects_target_id=",
    "color_target_id=",
    "Проверить повторное использование GPU-ресурсов",
    "def _run_upload_lifecycle_benchmark(self, size):",
    "first_upload_ms=",
    "repeated_upload_avg_ms=",
    "render_target_create_avg_ms=",
    "render_target_delete_avg_ms=",
    "same_texture_id=",
    "for lifecycle_size in (256, 512, 1024, 2048):",
    "def _run_texture_size_benchmark(self, size):",
    "samples=3",
    "time.perf_counter()",
    "upload_avg_ms=",
    "blur_avg_ms=",
    "for benchmark_size in (256, 512, 1024, 2048):",
    "calibration-8x8-v3",
    "def _schedule_blur_render_locked(self):",
    "def _render_blur_latest(self):",
    "def set_gaussian_blur_radius(self, radius):",
    "radius = max(1, min(24, int(radius)))",
    "Integer(radius)",
    "passes=separable-engine",
    'blur_seekbar.setMax(23)',
    'blur_seekbar.setProgress(7)',
    'Gaussian Blur · радиус размытия',
    "def _prepare_color_adjust(self):",
    "Array.setInt(pass_types, 0, 3)",
    '_SeekBarListener = _J("android.widget.SeekBar$OnSeekBarChangeListener")',
    'seek_bar.setMax(200)',
    'add_color_adjust_slider("brightness", "Яркость", 100)',
    'add_color_adjust_slider("contrast", "Контраст", 100)',
    'add_color_adjust_slider("saturation", "Насыщенность", 100)',
    "def set_color_adjust_parameter(self, name, value):",
    "def _render_color_adjust_latest(self):",
    '"brightness"',
    '"contrast"',
    '"saturation"',
    '"Gaussian Blur"',
    '"gaussian_blur"',
    "pattern=calibration-8x8-v3",
    '"Alpha Preview"',
    "Integer(4)",
    'onSurfaceTextureDestroyed',
    'native_api',
    "draw_error = self._read_last_error()",
    "def _read_last_error(self):",
    '"register_custom_shader"',
    '"has_custom_shader"',
    '"unregister_custom_shader"',
    '"execute_custom_shader"',
    '_CUSTOM_SHADER_ID = "custom.shader_lab.user"',
    "def _custom_shader_metadata_arrays(self):",
    "def _prepare_custom_shader(self):",
    "def set_custom_shader_amount(self, amount):",
    "_CUSTOM_SEPIA_GLES2_SOURCE",
    "_CUSTOM_SEPIA_GLES3_SOURCE",
    "def load_sepia_vignette_preset(self):",
    "1.0 - smoothstep(0.20, 0.72, distanceFromCenter)",
    "Сепия + виньетка",
    "Custom GLSL · пользовательский фрагментный шейдер",
    "GLSL ES 1.00 · GLES 2.0",
    "GLSL ES 3.00 · GLES 3.0",
    'add_custom_button(custom_shader_actions_primary, "Запустить"',
    'add_custom_button(custom_shader_actions_secondary, "Снять регистрацию"',
)
FORBIDDEN = (
    "CHATWALL DEX BEGIN",
    "CHATWALL NATIVE BEGIN",
    "base64.b64decode",
    "lzma.decompress",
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
        raise SystemExit("Shader Lab source is missing required API/lifecycle markers: " + repr(missing))
    if forbidden:
        raise SystemExit("Shader Lab must not embed Engine payloads: " + repr(forbidden))
    snapshot = source.find("draw_error = self._read_last_error()")
    frame_end = source.find('presented = bool(self._future("frame_end", renderer))')
    if snapshot < 0 or frame_end < 0 or snapshot > frame_end:
        raise SystemExit("Shader Lab must snapshot native draw errors before frame_end clears them")
    ast.parse(source, filename=str(args.source))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(source, encoding="utf-8", newline="\n")
    compile(source, str(args.output), "exec")
    print(f"Created {args.output} ({args.output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
