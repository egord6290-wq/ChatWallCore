#!/usr/bin/env python3
"""Execute the production StressTest EGL recovery method with a deterministic host API."""
import argparse
import ast
import unittest
import sys
import threading
from pathlib import Path


SESSION_READY = 0
SESSION_SURFACE_LOST = 1
SESSION_CONTEXT_LOST = 2
SESSION_UNKNOWN = 3


class FakeSurface:
    def isValid(self):
        return True


class RecoveryHarness:
    def __init__(self, recover_result=41, texture_result=73, upload_result=True,
                 states=None, visual_error=None):
        self.surface = FakeSurface()
        self.lock = threading.RLock()
        self.visual_result = {"passed": True, "matches": 16, "unique_colors": 16}
        self.renderer_id = 9
        self.session_id = 17
        self.texture_id = 23
        self.bitmap = object()
        self.ready = True
        self.surface_detach_confirmed = False
        self.recover_result = recover_result
        self.texture_result = texture_result
        self.upload_result = upload_result
        self.states = list(states or [SESSION_READY])
        self.visual_error = visual_error
        self.calls = []
        self.reports = []
        self.egl_recovery_events = []

    def _future(self, name, *args):
        self.calls.append((name, args))
        if name == "recover_surface":
            return self.recover_result
        if name == "create_texture":
            return self.texture_result
        if name == "upload_bitmap":
            return self.upload_result
        raise AssertionError("Unexpected Runtime API call: " + name)

    def _read_egl_session_state(self):
        self.calls.append(("session_state", ()))
        if not self.states:
            raise AssertionError("Unexpected extra session_state read")
        return self.states.pop(0)

    def _arm_visual_verification(self, bitmap, cycle, label):
        self.calls.append(("arm_visual", (bitmap, cycle, label)))

    def _run_frame(self, label):
        self.calls.append(("run_frame", (label,)))

    def _wait_visual_verification(self, cycle, visual_label):
        self.calls.append(("wait_visual", (cycle, visual_label)))
        if self.visual_error:
            raise self.visual_error

    def report(self, status, message):
        self.reports.append((status, message))

    def log(self, stage, message):
        self.calls.append(("log:" + stage, (message,)))

    def _native_error(self):
        return "fake native error"


def load_recovery_method(source_path):
    source = source_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(source_path))
    owner = next(
        (node for node in tree.body
         if isinstance(node, ast.ClassDef) and node.name == "StressTestSession"),
        None,
    )
    if owner is None:
        raise AssertionError("StressTestSession class is missing")
    method = next(
        (node for node in owner.body
         if isinstance(node, ast.FunctionDef)
         and node.name == "_recover_egl_session"),
        None,
    )
    if method is None:
        raise AssertionError("StressTestSession._recover_egl_session is missing")
    module = ast.Module(body=[method], type_ignores=[])
    namespace = {
        "_EGL_SESSION_READY": SESSION_READY,
        "_EGL_SESSION_SURFACE_LOST": SESSION_SURFACE_LOST,
        "_EGL_SESSION_CONTEXT_LOST": SESSION_CONTEXT_LOST,
        "_EGL_SESSION_UNKNOWN": SESSION_UNKNOWN,
        "Integer": int,
        "Long": int,
    }
    exec(compile(ast.fix_missing_locations(module), str(source_path), "exec"), namespace)
    return namespace["_recover_egl_session"]


class EglRecoveryOrchestrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        parser = argparse.ArgumentParser()
        parser.add_argument("--source", required=True, type=Path)
        args, _ = parser.parse_known_args()
        cls.recovery_method = staticmethod(load_recovery_method(args.source))
        cls.shutdown_method = staticmethod(load_shutdown_method(args.source))
        cls.plugin_unload_method = staticmethod(load_plugin_method(args.source, "on_plugin_unload"))
        cls.engine_current_method = staticmethod(load_plugin_method(args.source, "engine_is_current"))
        cls.multiconsumer_method = staticmethod(load_session_method(args.source, "_run_multiconsumer_stress"))

    def harness(self, **kwargs):
        instance = RecoveryHarness(**kwargs)
        instance.recover = lambda *args: self.recovery_method(instance, *args)
        return instance

    def test_context_loss_rebuilds_session_texture_and_frame(self):
        for terminal_state, label in (
            (SESSION_CONTEXT_LOST, "context-lost"),
            (SESSION_SURFACE_LOST, "surface-lost"),
        ):
            with self.subTest(state=terminal_state):
                session = self.harness(states=[SESSION_READY])
                result = session.recover(1, terminal_state)
                self.assertEqual(result, label)
                self.assertEqual(session.session_id, 41)
                self.assertEqual(session.texture_id, 73)
                self.assertTrue(session.ready)
                self.assertFalse(session.surface_detach_confirmed)
                names = [call[0] for call in session.calls]
                self.assertLess(names.index("recover_surface"), names.index("create_texture"))
                self.assertLess(names.index("create_texture"), names.index("upload_bitmap"))
                self.assertLess(names.index("upload_bitmap"), names.index("session_state"))
                self.assertLess(names.index("session_state"), names.index("run_frame"))
                self.assertIn("wait_visual", names)
                self.assertNotIn("delete_texture", names)
                event = session.egl_recovery_events[-1]
                self.assertEqual(event["status"], "PASS")
                self.assertEqual(event["recover_result"], 41)
                self.assertEqual(event["new_session"], 41)
                self.assertEqual(event["new_texture"], 73)
                self.assertEqual(event["upload"], "PASS")
                self.assertEqual(event["ready_state"], SESSION_READY)
                self.assertEqual(event["visual"], "PASS")
                self.assertEqual(event["stage"], "complete")

    def test_non_terminal_state_is_rejected_without_api_calls(self):
        session = self.harness()
        with self.assertRaisesRegex(RuntimeError, "non-terminal"):
            session.recover(1, SESSION_READY)
        self.assertEqual(session.calls, [])

    def test_missing_or_invalid_surface_is_rejected(self):
        session = self.harness()
        session.surface = None
        with self.assertRaisesRegex(RuntimeError, "no longer valid"):
            session.recover(1, SESSION_CONTEXT_LOST)
        self.assertEqual(session.calls, [])

    def test_zero_recovery_result_confirms_detach_only_when_state_is_unknown(self):
        confirmed = self.harness(recover_result=0, states=[SESSION_UNKNOWN])
        with self.assertRaisesRegex(RuntimeError, "returned no replacement session"):
            confirmed.recover(1, SESSION_CONTEXT_LOST)
        self.assertEqual(confirmed.session_id, 0)
        self.assertTrue(confirmed.surface_detach_confirmed)
        self.assertEqual(confirmed.texture_id, 0)
        self.assertEqual(confirmed.egl_recovery_events[-1]["recover_result"], 0)
        self.assertEqual(confirmed.egl_recovery_events[-1]["status"], "FAIL")

        ambiguous = self.harness(recover_result=0, states=[SESSION_READY])
        with self.assertRaisesRegex(RuntimeError, "returned no replacement session"):
            ambiguous.recover(1, SESSION_CONTEXT_LOST)
        self.assertEqual(ambiguous.session_id, 17)
        self.assertFalse(ambiguous.surface_detach_confirmed)
        self.assertEqual(ambiguous.texture_id, 0)

    def test_texture_creation_failure_keeps_recovered_session_owned(self):
        session = self.harness(texture_result=0)
        with self.assertRaisesRegex(RuntimeError, "texture recreation failed"):
            session.recover(1, SESSION_CONTEXT_LOST)
        self.assertEqual(session.session_id, 41)
        self.assertEqual(session.texture_id, 0)
        self.assertFalse(session.ready)
        self.assertFalse(session.surface_detach_confirmed)
        self.assertEqual(session.egl_recovery_events[-1]["stage"], "create_texture")
        self.assertEqual(session.egl_recovery_events[-1]["status"], "FAIL")

    def test_bitmap_upload_failure_does_not_render(self):
        session = self.harness(upload_result=False)
        with self.assertRaisesRegex(RuntimeError, "re-upload failed"):
            session.recover(1, SESSION_CONTEXT_LOST)
        self.assertEqual(session.session_id, 41)
        self.assertEqual(session.texture_id, 73)
        self.assertFalse(session.ready)
        self.assertNotIn("run_frame", [call[0] for call in session.calls])
        self.assertEqual(session.egl_recovery_events[-1]["upload"], "FAIL")
        self.assertEqual(session.egl_recovery_events[-1]["stage"], "upload_bitmap")

    def test_replacement_session_must_be_ready_before_render(self):
        session = self.harness(states=[SESSION_CONTEXT_LOST])
        with self.assertRaisesRegex(RuntimeError, "did not return to READY"):
            session.recover(1, SESSION_CONTEXT_LOST)
        self.assertFalse(session.ready)
        self.assertNotIn("run_frame", [call[0] for call in session.calls])
        self.assertEqual(session.egl_recovery_events[-1]["ready_state"], SESSION_CONTEXT_LOST)
        self.assertEqual(session.egl_recovery_events[-1]["stage"], "verify_ready")

    def test_visual_verification_failure_propagates(self):
        session = self.harness(visual_error=RuntimeError("visual mismatch"))
        with self.assertRaisesRegex(RuntimeError, "visual mismatch"):
            session.recover(1, SESSION_CONTEXT_LOST)
        self.assertTrue(session.ready)
        self.assertEqual(session.session_id, 41)
        self.assertEqual(session.texture_id, 73)
        self.assertEqual(session.egl_recovery_events[-1]["visual"], "NOT_STARTED")
        self.assertEqual(session.egl_recovery_events[-1]["stage"], "visual_verification")
        self.assertEqual(session.egl_recovery_events[-1]["status"], "FAIL")


    def test_shutdown_finalizes_recovery_trace_after_successful_cleanup(self):
        session = ShutdownHarness(detach_ok=True)
        bitmap = session.bitmap
        self.shutdown_method(session)
        event = session.egl_recovery_events[0]
        self.assertEqual(event["cleanup"], "PASS")
        self.assertTrue(event["surface_detach_confirmed"])
        self.assertEqual(event["cleanup_errors"], [])
        self.assertEqual(event["remaining_session"], 0)
        self.assertEqual(event["remaining_texture"], 0)
        self.assertEqual(event["remaining_renderer"], 0)
        self.assertTrue(session.shutdown_complete)
        self.assertTrue(bitmap.recycled)
        self.assertTrue(session.plugin.finished)

    def test_shutdown_records_failed_detach_and_remaining_ownership(self):
        session = ShutdownHarness(detach_ok=False)
        bitmap = session.bitmap
        self.shutdown_method(session)
        event = session.egl_recovery_events[0]
        self.assertEqual(event["cleanup"], "FAIL")
        self.assertFalse(event["surface_detach_confirmed"])
        self.assertEqual(event["cleanup_errors"], ["Surface detach failed: fake error"])
        self.assertEqual(event["remaining_session"], 17)
        self.assertEqual(event["remaining_texture"], 0)
        self.assertEqual(event["remaining_renderer"], 0)
        self.assertTrue(session.shutdown_complete)
        self.assertTrue(session.plugin.finished)


    def test_engine_identity_guard_rejects_replaced_or_unloaded_engine(self):
        class Engine:
            def get_runtime_api(self):
                return {"api_version": 1}

        class Module:
            pass

        original = Engine()
        module = Module()
        module._ACTIVE_INSTANCE = original
        previous = sys.modules.get("chatwall_engine")
        sys.modules["chatwall_engine"] = module
        try:
            self.assertTrue(self.engine_current_method(object(), {"_engine_instance": original}))
            module._ACTIVE_INSTANCE = Engine()
            self.assertFalse(self.engine_current_method(object(), {"_engine_instance": original}))
            module._ACTIVE_INSTANCE = None
            self.assertFalse(self.engine_current_method(object(), {"_engine_instance": original}))
        finally:
            if previous is None:
                sys.modules.pop("chatwall_engine", None)
            else:
                sys.modules["chatwall_engine"] = previous

    def test_plugin_unload_closes_only_its_own_active_session(self):
        calls = []

        class Dialog:
            def dismiss(self):
                calls.append("dismiss")

        class Session:
            dialog = Dialog()

            def close(self):
                calls.append("close")

        class PluginHarness:
            def __init__(self):
                self.session = Session()
                self.sibling_plugin = object()

            def log(self, message):
                calls.append(("log", message))

        plugin = PluginHarness()
        sibling = plugin.sibling_plugin
        self.plugin_unload_method(plugin)
        self.assertIsNone(plugin.session)
        self.assertIs(plugin.sibling_plugin, sibling)
        self.assertEqual(calls[0], ("log", "Plugin unload requested."))
        self.assertEqual(calls[1:], ["dismiss", "close", ("log", "ChatWallStressTest unloaded.")])

    def test_plugin_unload_without_active_session_is_safe(self):
        calls = []

        class PluginHarness:
            session = None

            def log(self, message):
                calls.append(message)

        self.plugin_unload_method(PluginHarness())
        self.assertEqual(calls, ["Plugin unload requested.", "ChatWallStressTest unloaded."])

    def test_multiconsumer_workload_keeps_engine_identity_and_reports_manual_boundary(self):
        harness = MultiConsumerHarness(identity_results=[True, True, True])
        self.multiconsumer_method(harness)
        self.assertEqual(harness.calls, ["texture", "effects"])
        self.assertEqual(harness.identity_checks, 3)
        self.assertTrue(any("External renderer handles are not exposed" in message
                            for status, message in harness.reports if status == "MANUAL"))
        self.assertTrue(any("continuity remains a manual device assertion" in message
                            for stage, message in harness.logs if stage == "STAGE"))
        self.assertFalse(harness.multiconsumer_stress_active)

    def test_multiconsumer_stops_before_effects_when_engine_changes_after_texture(self):
        harness = MultiConsumerHarness(identity_results=[True, False])
        with self.assertRaisesRegex(RuntimeError, "changed after Texture workload"):
            self.multiconsumer_method(harness)
        self.assertEqual(harness.calls, ["texture"])
        self.assertEqual(harness.identity_checks, 2)
        self.assertFalse(harness.multiconsumer_stress_active)

    def test_multiconsumer_fails_if_engine_changes_after_effects(self):
        harness = MultiConsumerHarness(identity_results=[True, True, False])
        with self.assertRaisesRegex(RuntimeError, "changed after Effects workload"):
            self.multiconsumer_method(harness)
        self.assertEqual(harness.calls, ["texture", "effects"])
        self.assertEqual(harness.identity_checks, 3)
        self.assertFalse(harness.multiconsumer_stress_active)



def load_session_method(source_path, method_name):
    source = source_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(source_path))
    owner = next(
        (node for node in tree.body
         if isinstance(node, ast.ClassDef) and node.name == "StressTestSession"),
        None,
    )
    if owner is None:
        raise AssertionError("StressTestSession class is missing")
    method = next(
        (node for node in owner.body
         if isinstance(node, ast.FunctionDef) and node.name == method_name),
        None,
    )
    if method is None:
        raise AssertionError("StressTestSession.%s is missing" % method_name)
    module = ast.Module(body=[method], type_ignores=[])
    namespace = {"threading": threading}
    exec(compile(ast.fix_missing_locations(module), str(source_path), "exec"), namespace)
    return namespace[method_name]


def load_shutdown_method(source_path):
    source = source_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(source_path))
    owner = next(
        (node for node in tree.body
         if isinstance(node, ast.ClassDef) and node.name == "StressTestSession"),
        None,
    )
    if owner is None:
        raise AssertionError("StressTestSession class is missing")
    method = next(
        (node for node in owner.body
         if isinstance(node, ast.FunctionDef)
         and node.name == "_shutdown_worker"),
        None,
    )
    if method is None:
        raise AssertionError("StressTestSession._shutdown_worker is missing")
    module = ast.Module(body=[method], type_ignores=[])
    namespace = {"Integer": int}
    exec(compile(ast.fix_missing_locations(module), str(source_path), "exec"), namespace)
    return namespace["_shutdown_worker"]



def load_plugin_method(source_path, method_name):
    source = source_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(source_path))
    owner = next(
        (node for node in tree.body
         if isinstance(node, ast.ClassDef) and node.name == "ChatWallStressTestPlugin"),
        None,
    )
    if owner is None:
        raise AssertionError("ChatWallStressTestPlugin class is missing")
    method = next(
        (node for node in owner.body
         if isinstance(node, ast.FunctionDef) and node.name == method_name),
        None,
    )
    if method is None:
        raise AssertionError("ChatWallStressTestPlugin.%s is missing" % method_name)
    module = ast.Module(body=[method], type_ignores=[])
    namespace = {"sys": sys, "run_on_ui_thread": lambda callback: callback()}
    exec(compile(ast.fix_missing_locations(module), str(source_path), "exec"), namespace)
    return namespace[method_name]


class FakeBitmap:
    def __init__(self):
        self.recycled = False

    def recycle(self):
        self.recycled = True


class FakePlugin:
    def __init__(self):
        self.finished = False

    def finish_report(self, session):
        self.finished = True


class FakeQueue:
    def __init__(self):
        self.items = []

    def put(self, item):
        self.items.append(item)


class ShutdownHarness:
    def __init__(self, detach_ok=True):
        self.detach_ok = detach_ok
        self.cleanup_errors = []
        self.surface_detach_confirmed = False
        self.pending_surface_textures = []
        self.session_id = 17
        self.texture_id = 0
        self.renderer_id = 9
        self.bitmap = FakeBitmap()
        self.shutdown_complete = False
        self.egl_recovery_events = [{"index": 1}]
        self.plugin = FakePlugin()
        self.ops = FakeQueue()
        self.calls = []
        self.reports = []

    def _detach_surface_worker(self):
        self.calls.append("detach_surface")
        if self.detach_ok:
            self.surface_detach_confirmed = True
            self.session_id = 0
            self.texture_id = 0
        else:
            self.cleanup_errors.append("Surface detach failed: fake error")

    def _invoke(self, name, *args):
        self.calls.append((name, args))

    def log(self, stage, message):
        self.calls.append(("log:" + stage, message))

    def report(self, status, message):
        self.reports.append((status, message))



class MultiConsumerHarness:
    def __init__(self, identity_results):
        self.identity_results = list(identity_results)
        self.identity_checks = 0
        self.plugin = self
        self.runtime = object()
        self.lock = threading.RLock()
        self.closed = False
        self.multiconsumer_stress_queued = False
        self.multiconsumer_stress_active = False
        self.suites_run = []
        self.calls = []
        self.reports = []
        self.logs = []
        self.status = ""

    def engine_is_current(self, runtime):
        self.identity_checks += 1
        if not self.identity_results:
            raise AssertionError("Unexpected extra Engine identity check")
        return self.identity_results.pop(0)

    def _run_texture_stress(self):
        self.calls.append("texture")

    def _run_effects_stress(self):
        self.calls.append("effects")

    def report(self, status, message):
        self.reports.append((status, message))

    def set_status(self, message):
        self.status = message

    def log(self, stage, message):
        self.logs.append((stage, message))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)
