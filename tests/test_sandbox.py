import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from neel_core.sandbox import (
    BubblewrapSandbox,
    SandboxPolicy,
    SandboxPolicyError,
    SandboxResult,
    SandboxUnavailable,
)


class SandboxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "workspace"
        self.root.mkdir()
        self.executable = Path("/usr/bin/true")
        self.policy = SandboxPolicy(
            allowed_executables=(str(self.executable),),
            timeout_seconds=3,
            max_output_bytes=1024,
        )

    def tearDown(self):
        self.temp.cleanup()

    def make_sandbox(self, environment=None):
        with patch("neel_core.sandbox.shutil.which", side_effect=lambda name: f"/usr/bin/{name}"):
            return BubblewrapSandbox(self.root, self.policy, environment=environment)

    def test_missing_bubblewrap_fails_closed(self):
        with patch("neel_core.sandbox.shutil.which", side_effect=lambda name: None if name == "bwrap" else "/usr/bin/prlimit"):
            with self.assertRaises(SandboxUnavailable):
                BubblewrapSandbox(self.root, self.policy)

    def test_verify_runtime_requires_a_successful_isolated_process(self):
        sandbox = self.make_sandbox()
        success = SandboxResult(0, b"", b"", False, False)
        with patch.object(sandbox, "run", return_value=success) as run:
            self.assertIs(sandbox.verify_runtime(), success)
            run.assert_called_once_with(self.policy.allowed_executables[0], ())

    def test_verify_runtime_fails_closed_on_nonzero_or_timeout(self):
        sandbox = self.make_sandbox()
        for result in (
            SandboxResult(1, b"", b"namespace denied", False, False),
            SandboxResult(-1, b"", b"", True, False),
            SandboxResult(-1, b"", b"", False, False, True),
        ):
            with self.subTest(result=result):
                with patch.object(sandbox, "run", return_value=result):
                    with self.assertRaises(SandboxUnavailable):
                        sandbox.verify_runtime()

    def test_verify_runtime_rejects_non_allowlisted_probe(self):
        sandbox = self.make_sandbox()
        with self.assertRaises(SandboxPolicyError):
            sandbox.verify_runtime("/usr/bin/false")

    def test_non_allowlisted_executable_is_rejected(self):
        sandbox = self.make_sandbox()
        with self.assertRaises(SandboxPolicyError):
            sandbox._build_command("/bin/echo", ["hello"])

    def test_command_uses_minimal_tmpfs_root_and_ephemeral_workspace_bind(self):
        sandbox = self.make_sandbox({"NEEL_MODE": "test"})
        command = sandbox._build_command(str(self.executable), ["arg with spaces"])
        self.assertIn("--unshare-all", command)
        self.assertIn("--ro-bind", command)
        self.assertIn("--bind", command)
        self.assertIn(str(sandbox.workspace), command)
        self.assertIn("--tmpfs", command)
        self.assertIn("/", command)
        self.assertNotIn(str(self.root / "private.db"), command)
        self.assertIn("--clearenv", command)
        self.assertIn("--setenv", command)
        self.assertIn("NEEL_MODE", command)
        self.assertIn("arg with spaces", command)
        self.assertTrue(command[0].endswith("prlimit"))
        self.assertEqual(command[1], "--as=536870912")

    def test_arguments_and_environment_are_validated(self):
        sandbox = self.make_sandbox()
        with self.assertRaises(SandboxPolicyError):
            sandbox._build_command(str(self.executable), ["bad\x00arg"])
        with self.assertRaises(SandboxPolicyError):
            self.make_sandbox({"": "invalid"})
        with self.assertRaises(SandboxPolicyError):
            self.make_sandbox({"BAD": "x\x00y"})

    def test_policy_rejects_invalid_resource_limits(self):
        with self.assertRaises(SandboxPolicyError):
            SandboxPolicy((str(self.executable),), memory_limit_bytes=1)
        with self.assertRaises(SandboxPolicyError):
            SandboxPolicy(("/bin/echo",), timeout_seconds=True)

    def test_run_bounds_output_and_reports_truncation(self):
        sandbox = self.make_sandbox()
        result = sandbox._run_command(["/usr/bin/printf", "x" * 1200])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(result.stdout), 1024)
        self.assertTrue(result.output_truncated)
        self.assertFalse(result.timed_out)

    @unittest.skipUnless(os.environ.get("NEEL_RUN_SANDBOX_INTEGRATION") == "1", "requires bubblewrap integration environment")
    def test_real_bubblewrap_executes_allowlisted_binary(self):
        policy = SandboxPolicy(
            allowed_executables=("/usr/bin/printf", "/usr/bin/test"),
            timeout_seconds=5,
            max_output_bytes=1024,
        )
        sandbox = BubblewrapSandbox(self.root, policy)
        result = sandbox.run("/usr/bin/printf", ["neel-sandbox-ok"])
        if result.returncode != 0 and b"Creating new namespace failed" in result.stderr:
            self.skipTest("host kernel/runner blocks unprivileged user namespaces; real bubblewrap execution requires a compatible deployment host")
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertEqual(result.stdout, b"neel-sandbox-ok")
        # The original workspace root is not mounted in the sandbox namespace.
        host_secret = self.root / "host-secret.txt"
        host_secret.write_text("must-not-be-visible", encoding="utf-8")
        hidden = sandbox.run("/usr/bin/test", ["-e", str(host_secret)])
        self.assertEqual(hidden.returncode, 1, hidden.stderr.decode("utf-8", "replace"))

    def test_sandbox_rejects_symlink_work_directory(self):
        from neel_core.workspace import WorkspaceViolation
        outside = Path(self.temp.name) / "outside-work"
        outside.mkdir()
        (self.root / ".sandbox-work").symlink_to(outside, target_is_directory=True)
        before = outside.stat().st_mode & 0o777
        with self.assertRaises(WorkspaceViolation):
            self.make_sandbox()
        self.assertEqual(outside.stat().st_mode & 0o777, before)

    def test_input_file_total_size_is_bounded(self):
        sandbox = self.make_sandbox()
        payload = b"x" * (20 * 1024 * 1024)
        with self.assertRaises(SandboxPolicyError):
            sandbox.run_with_input_files(
                str(self.executable), [],
                {"one.bin": payload, "two.bin": payload, "three.bin": payload},
            )

    def test_run_reports_timeout(self):
        sandbox = self.make_sandbox()
        result = sandbox._run_command([sys.executable, "-c", "import time; time.sleep(5)"])
        self.assertTrue(result.timed_out)
        self.assertEqual(result.returncode, -1)

    def test_run_cancellation_terminates_process_group(self):
        sandbox = self.make_sandbox()
        cancel_event = threading.Event()
        trigger = threading.Thread(target=lambda: (time.sleep(0.2), cancel_event.set()))
        trigger.start()
        started = time.monotonic()
        result = sandbox._run_command(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            cancel_event=cancel_event,
        )
        trigger.join(timeout=2)
        self.assertTrue(result.cancelled)
        self.assertFalse(result.timed_out)
        self.assertLess(time.monotonic() - started, 2)


if __name__ == "__main__":
    unittest.main()
