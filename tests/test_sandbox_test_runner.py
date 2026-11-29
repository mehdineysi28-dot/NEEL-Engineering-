import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from neel_core.docker_sandbox import DockerSandbox
from neel_core.sandbox import BubblewrapSandbox, SandboxPolicyError, SandboxResult, SandboxUnavailable
from neel_core.sandbox_test_runner import MAX_TEST_FILES, SandboxedTestRunner, SandboxedRepositoryExecutionAdapter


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


class RepositoryRunnerTests(RunnerTests):
    def make_repository_runner(self, backend=BubblewrapSandbox):
        from neel_core.sandbox_test_runner import SandboxedRepositoryTestRunner
        sandbox = object.__new__(backend)
        sandbox.policy = SimpleNamespace(allowed_executables=("/usr/bin/python3",))
        sandbox.verify_runtime = Mock(return_value=SandboxResult(0, b"", b"", False, False))
        sandbox.run_with_input_files = Mock(return_value=SandboxResult(0, b"Ran 1 test", b"", False, False))
        return SandboxedRepositoryTestRunner(sandbox), sandbox

    def test_repository_discovery_does_not_require_tests_package(self):
        from neel_core.sandbox_test_runner import _REPOSITORY_TEST_SCRIPT
        self.assertIn(
            'loader.discover(os.path.join(root, "tests"), pattern="test_*.py")',
            _REPOSITORY_TEST_SCRIPT,
        )
        self.assertNotIn("top_level_dir=root", _REPOSITORY_TEST_SCRIPT)

    def test_repository_snapshot_is_archived_and_run_after_preflight(self):
        import io, zipfile
        runner, sandbox = self.make_repository_runner()
        report = runner.run({
            "src/neel_core/example.py": b"VALUE = 42\\n",
            "tests/test_example.py": b"def test_value(): assert True\\n",
        })
        sandbox.verify_runtime.assert_called_once_with("/usr/bin/python3")
        args = sandbox.run_with_input_files.call_args.args
        self.assertEqual(args[0], "/usr/bin/python3")
        self.assertEqual(args[1][0:3], ["-B", "-c", args[1][2]])
        self.assertIn("ZipFile", args[1][2])
        archive = zipfile.ZipFile(io.BytesIO(args[2]["neel-source.zip"]))
        self.assertEqual(set(archive.namelist()), {"src/neel_core/example.py", "tests/test_example.py"})
        self.assertEqual(report["status"], "passed")
        self.assertFalse(report["network_access"])
        self.assertFalse(report["host_fallback"])

    def test_repository_snapshot_accepts_only_allowlisted_script_dependencies(self):
        runner, sandbox = self.make_repository_runner()
        report = runner.run({
            "scripts/neel_cli.py": b"VALUE = 42\\n",
            "tests/test_cli.py": b"def test_value(): assert True\\n",
        })
        payload = sandbox.run_with_input_files.call_args.args[2]["neel-source.zip"]
        import io, zipfile
        archive = zipfile.ZipFile(io.BytesIO(payload))
        self.assertEqual(set(archive.namelist()), {"scripts/neel_cli.py", "tests/test_cli.py"})
        self.assertEqual(report["status"], "passed")

    def test_repository_runner_rejects_traversal_and_untrusted_roots(self):
        runner, sandbox = self.make_repository_runner()
        for path in ("../escape.py", "src/../../escape.py", ".github/workflows/evil.py", "src\\\\evil.py"):
            with self.subTest(path=path), self.assertRaises(SandboxPolicyError):
                runner.run({path: b"x"})
        sandbox.verify_runtime.assert_not_called()

    def test_repository_runner_enforces_file_and_total_limits(self):
        runner, sandbox = self.make_repository_runner()
        with self.assertRaises(SandboxPolicyError):
            runner.run({"src/" + "a" * 250 + ".py": b"x"})
        with self.assertRaises(SandboxPolicyError):
            runner.run({"src/large.py": b"x" * (256 * 1024 + 1)})
        sandbox.verify_runtime.assert_not_called()

    def test_repository_preflight_failure_blocks_execution(self):
        runner, sandbox = self.make_repository_runner()
        sandbox.verify_runtime.return_value = SandboxResult(1, b"", b"denied", False, False)
        with self.assertRaises(SandboxUnavailable):
            runner.run({"tests/test_x.py": b"def test_x(): pass"})
        sandbox.run_with_input_files.assert_not_called()

    def test_repository_runner_propagates_timeout_and_truncation(self):
        runner, sandbox = self.make_repository_runner()
        sandbox.run_with_input_files.return_value = SandboxResult(-1, b"", b"", True, True)
        report = runner.run({"tests/test_x.py": b"def test_x(): pass"})
        self.assertEqual(report["status"], "timed_out")
        self.assertTrue(report["output_truncated"])
        self.assertTrue(report["timed_out"])


class RepositoryExecutionAdapterTests(unittest.TestCase):
    def test_adapter_uses_bounded_repository_scan_and_maps_result(self):
        import tempfile
        from pathlib import Path
        runner = Mock()
        runner.run.return_value = {
            "returncode": 1, "stdout": "partial", "stderr": "failure",
            "timed_out": False, "cancelled": True, "output_truncated": True,
        }
        adapter = SandboxedRepositoryExecutionAdapter(runner)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src/neel_core").mkdir(parents=True)
            (root / "tests").mkdir()
            (root / "src/neel_core/mod.py").write_text("VALUE = 1\\n")
            (root / "tests/test_mod.py").write_text("def test_value(): assert True\\n")
            (root / ".env").write_text("SECRET=never")
            result = adapter.execute(root, ["src/neel_core/mod.py"])
        files = runner.run.call_args.args[0]
        self.assertEqual(set(files), {"src/neel_core/mod.py", "tests/test_mod.py"})
        self.assertEqual(files["src/neel_core/mod.py"], b"VALUE = 1\\n")
        self.assertTrue(result["timed_out"])
        self.assertTrue(result["output_truncated"])
        self.assertEqual(set(result), {"returncode", "stdout", "stderr", "timed_out", "output_truncated"})

    def test_adapter_rejects_untrusted_changed_files_shape(self):
        adapter = SandboxedRepositoryExecutionAdapter(Mock())
        with self.assertRaises(SandboxPolicyError):
            adapter.execute(".", "../not-a-list")
