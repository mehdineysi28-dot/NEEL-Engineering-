import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from neel_core.independent_developer import create_isolated_workspace
from neel_core.supervised_mission import SupervisedMissionError, SupervisedMissionRunner


class FakeProvider:
    def __init__(self, response):
        self.response = response
        self.calls = 0

    def complete(self, *, system, user):
        self.calls += 1
        self.user = user
        return json.dumps(self.response)


def test_response():
    return {
        "summary": "Check the public contract",
        "tests": [{
            "path": "tests/test_neel_generated_public.py",
            "content": (
                "import unittest\n"
                "class PublicContractTests(unittest.TestCase):\n"
                "    def test_result_is_expected(self):\n"
                "        self.assertEqual(2 + 2, 4)\n"
            ),
            "criterion_ids": ["AC-1"],
            "category": "positive",
        }],
    }


class FakeDeveloper:
    def __init__(self, provider):
        self.provider = provider

    def run_mission_with_repair(self, request, source, workspace, executor, *, max_attempts):
        report = executor.execute(Path(workspace), ("src/neel_core/example.py",))
        return {
            "status": "verified" if report["returncode"] == 0 else "failed",
            "attempt_count": 1,
            "attempts": [{"returncode": report["returncode"]}],
            "workspace": str(workspace),
        }


class FakeSandboxAdapter:
    def __init__(self, returncode=0):
        self.returncode = returncode
        self.calls = 0

    def execute(self, workspace, changed_files):
        self.calls += 1
        self.changed_files = changed_files
        return {
            "returncode": self.returncode,
            "stdout": "sandbox test report",
            "stderr": "",
            "timed_out": False,
            "output_truncated": False,
        }


class SupervisedMissionRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "repo"
        (self.root / "src/neel_core").mkdir(parents=True)
        (self.root / "tests").mkdir()
        (self.root / "src/neel_core/example.py").write_text("VALUE = 1\n", encoding="utf-8")
        self.workspace = Path(self.temp.name) / "workspace"
        create_isolated_workspace(self.root, self.workspace)

    def tearDown(self):
        self.temp.cleanup()

    def test_connects_developer_independent_test_engineer_and_injected_sandbox(self):
        developer_provider = FakeProvider({})
        test_provider = FakeProvider(test_response())
        sandbox = FakeSandboxAdapter()
        with patch("neel_core.supervised_mission.IndependentDeveloper", FakeDeveloper):
            runner = SupervisedMissionRunner(
                developer_provider, test_provider, sandbox,
                acceptance_criteria=("The public contract returns the expected value",),
            )
            result = runner.run("Implement the public contract", self.root, self.workspace)
        self.assertEqual(result["status"], "verified")
        report = result["independent_test_engineer"]
        self.assertEqual(report["status"], "generated_and_executed")
        self.assertEqual(report["generation_status"], "generated_not_yet_executed")
        self.assertEqual(report["execution_status"], "passed")
        self.assertTrue(report["executed_with_implementation"])
        self.assertEqual(sandbox.calls, 1)
        self.assertTrue((self.workspace / "tests/test_neel_generated_public.py").is_file())
        self.assertFalse(result["git_write"])
        self.assertTrue(result["owner_approval_required"])

    def test_fails_closed_without_sandbox_adapter(self):
        provider = FakeProvider({})
        with self.assertRaisesRegex(SupervisedMissionError, "sandbox_execution_adapter"):
            SupervisedMissionRunner(
                provider, FakeProvider(test_response()), object(),
                acceptance_criteria=("criterion",),
            )

    def test_rejects_unbounded_repair_attempts(self):
        with self.assertRaisesRegex(SupervisedMissionError, "max_attempts"):
            SupervisedMissionRunner(
                FakeProvider({}), FakeProvider(test_response()), FakeSandboxAdapter(),
                acceptance_criteria=("criterion",), max_attempts=4,
            )

    def test_verified_mission_requires_passed_network_disabled_sandbox_attestation(self):
        class AttestedSandbox(FakeSandboxAdapter):
            def __init__(self, report):
                super().__init__(returncode=0)
                self.execution_reports = [report]

        invalid = {
            "status": "passed", "sandbox_backend": "docker", "preflight": "passed",
            "network_access": True, "host_fallback": False, "archive_sha256": "abc",
            "repository_file_count": 3,
        }
        with patch("neel_core.supervised_mission.IndependentDeveloper", FakeDeveloper):
            runner = SupervisedMissionRunner(
                FakeProvider({}), FakeProvider(test_response()), AttestedSandbox(invalid),
                acceptance_criteria=("criterion",),
            )
            with self.assertRaisesRegex(SupervisedMissionError, "sandbox_attestation_failed"):
                runner.run("mission", self.root, self.workspace)

    def test_verified_mission_returns_sandbox_execution_evidence(self):
        class AttestedSandbox(FakeSandboxAdapter):
            def __init__(self):
                super().__init__(returncode=0)
                self.execution_reports = []

            def execute(self, workspace, changed_files):
                result = super().execute(workspace, changed_files)
                self.execution_reports.append({
                    "status": "passed", "sandbox_backend": "docker", "preflight": "passed",
                    "network_access": False, "host_fallback": False, "archive_sha256": "abc",
                    "repository_file_count": 3,
                })
                return result

        sandbox = AttestedSandbox()
        with patch("neel_core.supervised_mission.IndependentDeveloper", FakeDeveloper):
            runner = SupervisedMissionRunner(
                FakeProvider({}), FakeProvider(test_response()), sandbox,
                acceptance_criteria=("criterion",),
            )
            result = runner.run("mission", self.root, self.workspace)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["sandbox_execution_reports"][0]["sandbox_backend"], "docker")
        self.assertFalse(result["sandbox_execution_reports"][0]["network_access"])


if __name__ == "__main__":
    unittest.main()
