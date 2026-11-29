import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from neel_core.independent_developer import create_isolated_workspace
from neel_core.independent_test_engineer import (
    IndependentTestEngineer,
    IndependentTestEngineerError,
    IndependentTestEngineerExecutionAdapter,
)


class FakeProvider:
    def __init__(self, response):
        self.response = response
        self.calls = 0

    def complete(self, *, system, user):
        self.calls += 1
        self.user = user
        self.system = system
        return json.dumps(self.response)


def valid_response():
    return {
        "summary": "Test public contract",
        "tests": [{
            "path": "tests/test_neel_generated_contract.py",
            "content": (
                "import unittest\n"
                "from neel_core.example import public_value\n"
                "class ContractTests(unittest.TestCase):\n"
                "    def test_public_value(self):\n"
                "        self.assertEqual(public_value(), 7)\n"
            ),
            "criterion_ids": ["AC-1"],
            "category": "positive",
        }],
    }


class IndependentTestEngineerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "repo"
        (self.root / "src/neel_core").mkdir(parents=True)
        (self.root / "tests").mkdir()
        (self.root / "src/neel_core/example.py").write_text(
            "def public_value(): return 7\n", encoding="utf-8"
        )
        self.workspace = Path(self.temp.name) / "workspace"
        create_isolated_workspace(self.root, self.workspace)

    def tearDown(self):
        self.temp.cleanup()

    def test_generates_traceable_tests_in_separate_provider_context(self):
        provider = FakeProvider(valid_response())
        engineer = IndependentTestEngineer(provider)
        result = engineer.generate_and_apply(
            mission="Implement public_value",
            acceptance_criteria=("public_value returns seven",),
            workspace=self.workspace,
        )
        self.assertEqual(result["status"], "generated_not_yet_executed")
        self.assertEqual(result["traceability"][0]["criterion_ids"], ["AC-1"])
        self.assertTrue((self.workspace / "tests/test_neel_generated_contract.py").is_file())
        self.assertIn("Independent Test Engineer", provider.system or "")
        self.assertEqual(provider.calls, 1)

    def test_rejects_vacuous_assertion(self):
        response = valid_response()
        response["tests"][0]["content"] = (
            "import unittest\nclass T(unittest.TestCase):\n"
            " def test_empty(self):\n  self.assertTrue(True)\n"
        )
        with self.assertRaisesRegex(IndependentTestEngineerError, "assertion_missing"):
            IndependentTestEngineer(FakeProvider(response)).generate(
                mission="test", acceptance_criteria=("criterion",), repository_files={}
            )

    def test_rejects_private_api_and_invalid_traceability(self):
        response = valid_response()
        response["tests"][0]["content"] = (
            "import unittest\nclass T(unittest.TestCase):\n"
            " def test_private(self):\n  self.assertEqual(self._secret, 1)\n"
        )
        with self.assertRaisesRegex(IndependentTestEngineerError, "private_api"):
            IndependentTestEngineer(FakeProvider(response)).generate(
                mission="test", acceptance_criteria=("criterion",), repository_files={}
            )
        response = valid_response()
        response["tests"][0]["criterion_ids"] = ["AC-99"]
        with self.assertRaisesRegex(IndependentTestEngineerError, "traceability"):
            IndependentTestEngineer(FakeProvider(response)).generate(
                mission="test", acceptance_criteria=("criterion",), repository_files={}
            )

    def test_rejects_duplicate_paths_and_invalid_category(self):
        response = valid_response()
        response["tests"].append(dict(response["tests"][0]))
        with self.assertRaisesRegex(IndependentTestEngineerError, "duplicate_path"):
            IndependentTestEngineer(FakeProvider(response)).generate(
                mission="test", acceptance_criteria=("criterion",), repository_files={}
            )
        response = valid_response()
        response["tests"][0]["category"] = "invented"
        with self.assertRaisesRegex(IndependentTestEngineerError, "category_invalid"):
            IndependentTestEngineer(FakeProvider(response)).generate(
                mission="test", acceptance_criteria=("criterion",), repository_files={}
            )

    def test_execution_adapter_generates_tests_then_uses_only_injected_executor(self):
        provider = FakeProvider(valid_response())
        executor = Mock()
        executor.execute.return_value = {
            "returncode": 0, "stdout": "OK", "stderr": "",
            "timed_out": False, "output_truncated": False,
        }
        adapter = IndependentTestEngineerExecutionAdapter(
            IndependentTestEngineer(provider), executor,
            mission="Implement public_value",
            acceptance_criteria=("public_value returns seven",),
        )
        result = adapter.execute(self.workspace, ("src/neel_core/example.py",))
        executor.execute.assert_called_once()
        executed_files = executor.execute.call_args.args[1]
        self.assertIn("tests/test_neel_generated_contract.py", executed_files)
        self.assertEqual(adapter.last_report["status"], "generated_and_executed")
        self.assertEqual(adapter.last_report["generation_status"], "generated_not_yet_executed")
        self.assertEqual(adapter.last_report["execution_status"], "passed")
        self.assertTrue(adapter.last_report["executed_with_implementation"])
        self.assertEqual(result["returncode"], 0)
        self.assertEqual(set(result), {
            "returncode", "stdout", "stderr", "timed_out", "output_truncated"
        })

    def test_requires_provider_and_verified_executor(self):
        with self.assertRaises(IndependentTestEngineerError):
            IndependentTestEngineer(None)
        with self.assertRaises(IndependentTestEngineerError):
            IndependentTestEngineerExecutionAdapter(
                IndependentTestEngineer(FakeProvider(valid_response())), object(),
                mission="test", acceptance_criteria=("criterion",),
            )


if __name__ == "__main__":
    unittest.main()
