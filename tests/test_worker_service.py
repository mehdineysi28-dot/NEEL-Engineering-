import os
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from neel_core.sandbox import SandboxResult, SandboxUnavailable

from neel_core.worker_runtime import WorkerContext
from neel_core.worker_service import analyze_text, calculate, concrete_volume, main, sandbox_python
from neel_core.development_agent import PersistedDevelopmentPlanHandler


class WorkerServiceHandlerTests(unittest.TestCase):
    def setUp(self):
        self.context = WorkerContext(
            task_id="worker-test-001", worker_id="worker-test-01",
            fencing_token=1, attempt=1, lease_until=200,
        )

    def test_sandbox_python_uses_bubblewrap_with_bounded_policy(self):
        code = "print(6 * 7)"
        captured = {}
        class FakeSandbox:
            def __init__(self, workspace, policy):
                captured["workspace"] = workspace
                captured["policy"] = policy
            def run_with_input_files(self, executable, args, input_files, *, cancel_event=None):
                captured["executable"] = executable
                captured["args"] = args
                captured["input_files"] = input_files
                return SandboxResult(0, b"42\\n", b"", False, False)
        def fake_factory(workspace, policy, *, backend):
            captured["backend"] = backend
            return FakeSandbox(workspace, policy)
        with patch("neel_core.worker_service.create_sandbox", side_effect=fake_factory):
            result = sandbox_python({"code": code}, self.context)
        self.assertEqual(result["execution"], "bubblewrap")
        self.assertEqual(result["stdout"], "42\\n")
        self.assertTrue(result["engineering_review_required"])
        self.assertEqual(captured["input_files"], {"main.py": code.encode("utf-8")})
        self.assertEqual(captured["args"], ["-I", "-S", "-B", "/workspace/main.py"])
        self.assertEqual(captured["policy"].timeout_seconds, 15)
        self.assertEqual(captured["policy"].memory_limit_bytes, 256 * 1024 * 1024)
        self.assertEqual(captured["policy"].max_processes, 8)

    def test_sandbox_python_rejects_invalid_code(self):
        for payload in ({"code": ""}, {"code": "x" * 32769}, {"code": "bad\x00code"}, {"code": "x", "extra": True}):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    sandbox_python(payload, self.context)

    def test_sandbox_python_classifies_namespace_denial_as_unavailable(self):
        denied = SandboxResult(
            1, b"",
            b"bwrap: No permissions to create a new namespace, likely because the kernel does not allow non-privileged user namespaces.",
            False, False,
        )
        class FakeSandbox:
            def __init__(self, workspace, policy):
                pass
            def run_with_input_files(self, executable, args, input_files, *, cancel_event=None):
                return denied
        with patch("neel_core.worker_service.create_sandbox", return_value=FakeSandbox(None, None)):
            with self.assertRaises(SandboxUnavailable):
                sandbox_python({"code": "print(1)"}, self.context)

    def test_sandbox_python_never_falls_back_when_bubblewrap_is_unavailable(self):
        with patch("neel_core.worker_service.create_sandbox", side_effect=SandboxUnavailable("unavailable")):
            with self.assertRaises(SandboxUnavailable):
                sandbox_python({"code": "print('hello')"}, self.context)

    def test_worker_startup_preflights_bubblewrap_before_enabling_handler(self):
        with tempfile.TemporaryDirectory() as state_dir:
            environment = {
                "NEEL_STATE_DIR": state_dir,
                "NEEL_QUEUE_DB": "worker.sqlite3",
                "NEEL_ENABLE_SANDBOX_PYTHON": "1",
                "NEEL_REQUIRE_BUBBLEWRAP": "0",
            }
            with patch.dict(os.environ, environment, clear=True), \
                 patch("neel_core.worker_service.signal.signal"), \
                 patch("neel_core.worker_service.create_sandbox") as sandbox, \
                 patch("neel_core.worker_service.ProcessSupervisor") as supervisor:
                main()
            sandbox.assert_called_once()
            sandbox.return_value.verify_runtime.assert_called_once_with(sys.executable)
            handlers = supervisor.call_args.kwargs["handlers"]
            self.assertIn("sandbox_python", handlers)
            self.assertIsInstance(handlers["development_plan"], PersistedDevelopmentPlanHandler)
            self.assertEqual(
                handlers["development_plan"].database_path,
                str((Path(state_dir) / "development.sqlite3").resolve()),
            )
            self.assertEqual(
                handlers["development_plan"].artifacts_root,
                str((Path(state_dir) / "development-artifacts").resolve()),
            )

    def test_worker_startup_fails_closed_if_bubblewrap_preflight_fails(self):
        with tempfile.TemporaryDirectory() as state_dir:
            environment = {
                "NEEL_STATE_DIR": state_dir,
                "NEEL_QUEUE_DB": "worker.sqlite3",
                "NEEL_ENABLE_SANDBOX_PYTHON": "1",
                "NEEL_REQUIRE_BUBBLEWRAP": "0",
            }
            with patch.dict(os.environ, environment, clear=True), \
                 patch("neel_core.worker_service.signal.signal"), \
                 patch("neel_core.worker_service.create_sandbox") as sandbox, \
                 patch("neel_core.worker_service.ProcessSupervisor") as supervisor:
                sandbox.return_value.verify_runtime.side_effect = SandboxUnavailable("host namespace denied")
                with self.assertRaises(SandboxUnavailable):
                    main()
            supervisor.assert_not_called()

    def test_worker_startup_does_not_preflight_or_register_sandbox_by_default(self):
        with tempfile.TemporaryDirectory() as state_dir:
            environment = {
                "NEEL_STATE_DIR": state_dir,
                "NEEL_QUEUE_DB": "worker.sqlite3",
                "NEEL_ENABLE_SANDBOX_PYTHON": "0",
                "NEEL_REQUIRE_BUBBLEWRAP": "0",
            }
            with patch.dict(os.environ, environment, clear=True), \
                 patch("neel_core.worker_service.signal.signal"), \
                 patch("neel_core.worker_service.create_sandbox") as sandbox, \
                 patch("neel_core.worker_service.ProcessSupervisor") as supervisor:
                main()
            sandbox.assert_not_called()
            handlers = supervisor.call_args.kwargs["handlers"]
            self.assertNotIn("sandbox_python", handlers)

    def test_calculate_add(self):
        self.assertEqual(
            calculate({"action": "add", "a": 2, "b": 3}, self.context)["result"],
            5,
        )

    def test_calculate_rejects_bool_and_nonfinite_values(self):
        for payload in (
            {"action": "add", "a": True, "b": 3},
            {"action": "add", "a": float("inf"), "b": 3},
            {"action": "divide", "a": 3, "b": 0},
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    calculate(payload, self.context)

    def test_analyze_text(self):
        self.assertEqual(
            analyze_text({"text": "one two"}, self.context),
            {"characters": 7, "words": 2},
        )

    def test_concrete_volume_rectangular_prism(self):
        result = concrete_volume(
            {"length_m": 5, "width_m": 4, "thickness_m": 0.2},
            self.context,
        )
        self.assertEqual(result["volume_m3"], 4.0)
        self.assertEqual(result["volume_liters"], 4000.0)
        self.assertTrue(result["engineering_review_required"])
        self.assertEqual(result["validation"], "geometric_quantity_only")


if __name__ == "__main__":
    unittest.main()
