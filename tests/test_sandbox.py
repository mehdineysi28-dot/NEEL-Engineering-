import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from neel_core.sandbox import (
    BubblewrapSandbox,
    SandboxPolicy,
    SandboxPolicyError,
    SandboxUnavailable,
)


class SandboxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "workspace"
        self.root.mkdir()
        self.executable = Path(self.temp.name) / "safe-tool"
        self.executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        self.executable.chmod(0o700)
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

        def fake_run(command, **kwargs):
            kwargs["stdout"].write(b"x" * 1200)
            kwargs["stderr"].write(b"warning")
            return SimpleNamespace(returncode=0)

        with patch("neel_core.sandbox.subprocess.run", side_effect=fake_run):
            result = sandbox.run(str(self.executable), [])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(result.stdout), 1024)
        self.assertTrue(result.output_truncated)
        self.assertFalse(result.timed_out)

    def test_run_reports_timeout(self):
        sandbox = self.make_sandbox()

        def fake_run(command, **kwargs):
            kwargs["stderr"].write(b"partial")
            raise subprocess.TimeoutExpired(command, 3)

        with patch("neel_core.sandbox.subprocess.run", side_effect=fake_run):
            result = sandbox.run(str(self.executable))
        self.assertTrue(result.timed_out)
        self.assertEqual(result.returncode, -1)
        self.assertEqual(result.stderr, b"partial")


if __name__ == "__main__":
    unittest.main()
