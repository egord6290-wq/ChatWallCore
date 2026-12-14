#!/usr/bin/env python3
"""Contract and behavior tests for compact Engine diagnostic log export."""
import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    source = (ROOT / "plugin/chatwall_engine.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    helper = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_build_compact_diagnostic_log"
    )
    namespace = {}
    module = ast.Module(body=[helper], type_ignores=[])
    exec(compile(module, "plugin/chatwall_engine.py", "exec"), namespace)
    build = namespace["_build_compact_diagnostic_log"]

    sample = [
        "Diagnostics engine plugin version: ChatWallEngine 0.47.1",
        "Diagnostics native runtime version: ChatWallCore GLES 0.37.0",
        "Video bridge resume sample: elapsed=1s; metrics=PersistableBundle[huge]",
        "Video bridge SurfaceTexture passive sample: sample=1; decoder_metrics=PersistableBundle[huge]",
        "Video bridge SurfaceTexture single-poll trigger: manual_update_ok=True; callbacks=265",
        "Video bridge SurfaceTexture single-poll result: result=callback_and_presentation_recovered_after_single_poll; passive_listener_callbacks_delta=121; passive_presented_delta=119; samples=[very long data]; decoder_metrics=PersistableBundle[huge]",
        "VIDEO_TEXTURE_BRIDGE FAIL: cycle=2; notifications_delta=0; updates_delta=0; listener_snapshot=[huge]; resume_decoder_metrics_samples=[huge]",
        "Renderer cleanup: EGL detach completed; active EGL sessions=0",
    ]
    compact = build(sample, "0.47.1-test", "test-marker", max_chars=2400)
    assert len(compact) <= 2400
    assert "ChatWallEngine — краткая диагностика" in compact
    assert "callback_and_presentation_recovered_after_single_poll" in compact
    assert "passive_presented_delta=119" in compact
    assert "VIDEO_TEXTURE_BRIDGE FAIL" in compact
    assert "Renderer cleanup" in compact
    assert "resume sample:" not in compact
    assert "passive sample:" not in compact
    assert "PersistableBundle" not in compact
    assert "listener_snapshot" not in compact
    assert "resume_decoder_metrics_samples" not in compact

    assert 'text="Скопировать краткие диагностические логи"' in source
    assert "self._copy_compact_logs(ApplicationLoader.applicationContext)" in source
    assert "max_chars=9000" in source
    print("Engine compact diagnostic logs: PASS")


if __name__ == "__main__":
    main()
