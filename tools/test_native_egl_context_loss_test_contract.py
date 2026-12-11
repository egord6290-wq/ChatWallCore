#!/usr/bin/env python3
"""Static contract guard for the isolated Android EGL context-loss test hook."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


cmake = read("native/CMakeLists.txt")
hook = read("native/src/test/android_egl_context_loss_test_hook.cpp")
java = read("tools/native_test/EglTestFaultController.java")
template = read("tools/native_test_plugin_template.py")
test_workflow = read(".github/workflows/build-native-test-plugin.yml")
native_workflow = read(".github/workflows/build-native.yml")
engine_workflow = read(".github/workflows/build-engine-plugin.yml")

assert (
    'option(WLC_ENABLE_EGL_CONTEXT_LOSS_TEST_HOOKS '
    '"Enable one-shot EGL_CONTEXT_LOST injection in the standalone NativeTest build only" OFF)'
    in cmake
), "EGL test hooks must remain OFF by default"
assert "if(WLC_ENABLE_EGL_CONTEXT_LOSS_TEST_HOOKS)" in cmake
assert "src/test/android_egl_context_loss_test_hook.cpp" in cmake
assert '"-Wl,--wrap=eglMakeCurrent"' in cmake
assert '"-Wl,--wrap=eglGetError"' in cmake

assert "gArmNextContextLoss.compare_exchange_strong" in hook
assert "EGL_CONTEXT_LOST" in hook
assert "return __real_eglMakeCurrent(display, draw, read, context);" in hook
assert "return __real_eglGetError();" in hook
for method in (
    "nativeResetForRun",
    "nativeArmNextContextLoss",
    "nativeInjectedContextLossCount",
    "nativeIsContextLossArmed",
):
    assert "Java_com_chatwallcore_EglTestFaultController_" + method in hook
    assert " " + method + "(" in java

assert "-DWLC_ENABLE_EGL_CONTEXT_LOSS_TEST_HOOKS=ON" in test_workflow
assert "EglTestFaultController.java" in test_workflow
assert "native-test-hooks.jar" in test_workflow
assert "ChatWallNativeTest-0.34.0-egl-context-loss-test-build1-20261212-native-egl-context-loss-test-001" in test_workflow
assert "nativeResetForRun" in test_workflow
assert "isAvailable" in java
assert 'String("isAvailable")' in template

assert "Контролируемый EGL_CONTEXT_LOST recovery test" in template
assert "nativeArmNextContextLoss" in template
assert "nativeRecoverSurface" in template
assert "SESSION_CONTEXT_LOST" in template
assert "PixelCopy" in template
assert "Bitmap re-upload after recovery" in template
assert "Запустить EGL Surface test" in template, "Existing full diagnostics entry must remain"

for workflow_name, workflow in (
    ("production native", native_workflow),
    ("standalone Engine", engine_workflow),
):
    assert "Java_com_chatwallcore_EglTestFaultController_" in workflow
    assert "leaked into the" in workflow

assert "-DWLC_ENABLE_EGL_CONTEXT_LOSS_TEST_HOOKS=ON" not in native_workflow
assert "-DWLC_ENABLE_EGL_CONTEXT_LOSS_TEST_HOOKS=ON" not in engine_workflow
assert not re.search(r"\begl[A-Z]\w*\s*\(", template), "Python plugin must not call EGL directly"
assert not re.search(r"\bgl[A-Z]\w*\s*\(", template), "Python plugin must not call GLES directly"

print("Native EGL context-loss test contract: PASS")
