import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from neel_core.docker_sandbox import DockerSandbox
from neel_core.sandbox import BubblewrapSandbox, SandboxPolicyError, SandboxResult, SandboxUnavailable
from neel_core.sandbox_test_runner import MAX_TEST_FILES, SandboxedTestRunner


class RunnerTests(unittest.TestCase):
    def make_runner(self, backend=BubblewrapSandbox):
        sandbox = object.__new__(backend)
        sandbox.policy = SimpleNamespace(allowed_executables=("/usr/bin/python3",))
        sandbox.verify_runtime = Mock(return_value=SandboxResult(0, b"", b"", False, False))
        sandbox.run_with_input_files = Mock(return_value=SandboxResult(0, b"OK", b"", False, False))
        return SandboxedTestRunner(sandbox), sandbox

    def test_runs_only_fixed_unittest_discovery_after_preflight(self):
        runner, sandbox = self.make_runner()
        report = runner.run({"test_sample.py": b"import unittest"})
        sandbox.verify_runtime.assert_called_once_with("/usr/bin/python3")
        args = sandbox.run_with_input_files.call_args.args
        self.assertEqual(args[0], "/usr/bin/python3")
        self.assertEqual(args[1], ["-B", "-m", "unittest", "discover", "-s", "/workspace", "-p", "test_*.py", "-v"])
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["sandbox_backend"], "bubblewrap")
        self.assertFalse(report["host_fallback"])
        self.assertFalse(report["network_access"])

    def test_accepts_docker_backend_and_reports_it(self):
        runner, sandbox = self.make_runner(DockerSandbox)
        report = runner.run({"test_sample.py": b"import unittest"})
        sandbox.verify_runtime.assert_called_once_with("/usr/bin/python3")
        sandbox.run_with_input_files.assert_called_once()
        self.assertEqual(report["sandbox_backend"], "docker")
        self.assertEqual(report["status"], "passed")

    def test_rejects_unknown_sandbox_implementation(self):
        fake = SimpleNamespace(policy=SimpleNamespace(allowed_executables=("/usr/bin/python3",)))
        with self.assertRaisesRegex(TypeError, "verified BubblewrapSandbox or DockerSandbox"):
            SandboxedTestRunner(fake)

    def test_preflight_exception_prevents_test_execution(self):
        runner, sandbox = self.make_runner()
        sandbox.verify_runtime.side_effect = RuntimeError("namespace denied")
        with self.assertRaisesRegex(RuntimeError, "namespace denied"):
            runner.run({"test_sample.py": b""})
        sandbox.run_with_input_files.assert_not_called()

    def test_returned_preflight_failure_prevents_test_execution(self):
        for result in (
            SandboxResult(1, b"", b"denied", False, False),
            SandboxResult(-1, b"", b"", True, False),
            SandboxResult(-1, b"", b"", False, False, True),
        ):
            with self.subTest(result=result):
                runner, sandbox = self.make_runner()
                sandbox.verify_runtime.return_value = result
                with self.assertRaises(SandboxUnavailable):
                    runner.run({"test_sample.py": b""})
                sandbox.run_with_input_files.assert_not_called()

    def test_rejects_non_test_filename_and_path_traversal(self):
        runner, sandbox = self.make_runner()
        for name in ("sample.py", "../test_bad.py", "/test_bad.py", "test-bad.py"):
            with self.subTest(name=name):
                with self.assertRaises(SandboxPolicyError):
                    runner.run({name: b""})
        sandbox.verify_runtime.assert_not_called()

    def test_rejects_non_bytes_and_oversized_bundle(self):
        runner, _ = self.make_runner()
        with self.assertRaises(SandboxPolicyError):
            runner.run({"test_sample.py": "not bytes"})
        with self.assertRaises(SandboxPolicyError):
            runner.run({"test_sample.py": b"x" * (128 * 1024 + 1)})

    def test_file_count_limit_matches_shared_sandbox_limit(self):
        self.assertEqual(MAX_TEST_FILES, 8)
        runner, sandbox = self.make_runner()
        too_many = {f"test_{index}.py": b"" for index in range(MAX_TEST_FILES + 1)}
        with self.assertRaisesRegex(SandboxPolicyError, "test_file_count_limit_exceeded"):
            runner.run(too_many)
        sandbox.verify_runtime.assert_not_called()

    def test_reports_failure_timeout_and_cancellation(self):
        for result, expected in (
            (SandboxResult(2, b"", b"failure", False, False), "failed"),
            (SandboxResult(-1, b"", b"", True, False), "timed_out"),
            (SandboxResult(-1, b"", b"", False, False, True), "cancelled"),
        ):
            with self.subTest(expected=expected):
                runner, sandbox = self.make_runner()
                sandbox.run_with_input_files.return_value = result
                self.assertEqual(runner.run({"test_sample.py": b""})["status"], expected)


if __name__ == "__main__":
    unittest.main()
