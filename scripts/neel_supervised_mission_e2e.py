"""Deterministic full-pipeline proof: developer -> independent tests -> Docker -> repair.

No model API, credentials, shell command from a model, Git write, merge or deploy.
The two provider fixtures intentionally produce a failing first implementation
and a corrected second implementation so the real bounded repair loop is tested.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from neel_core.docker_sandbox import DockerSandbox
from neel_core.independent_test_engineer import IndependentTestEngineerError
from neel_core.sandbox import SandboxPolicy
from neel_core.sandbox_test_runner import (
    SandboxedRepositoryExecutionAdapter,
    SandboxedRepositoryTestRunner,
)
from neel_core.supervised_mission import SupervisedMissionRunner


class DeterministicDeveloperProvider:
    """Offline model substitute with an intentional defect on attempt one."""

    def __init__(self) -> None:
        self.calls = 0
        self.prompts: list[str] = []

    def complete(self, *, system: str, user: str) -> str:
        request = json.loads(user)
        if "repository_files" not in request or "mission" not in request:
            raise RuntimeError("developer_provider_request_contract_invalid")
        self.calls += 1
        self.prompts.append(user)
        value = 0 if self.calls == 1 else 42
        return json.dumps({
            "summary": (
                "Intentional failing implementation for repair-loop proof."
                if self.calls == 1 else "Corrected implementation after independent test failure."
            ),
            "files": [{
                "path": "src/neel_core/sample.py",
                "content": f"def answer():\n    return {value}\n",
            }],
        })


class DeterministicIndependentTestProvider:
    """Independent fixture derives executable assertions from acceptance criteria."""

    def __init__(self) -> None:
        self.calls = 0

    def complete(self, *, system: str, user: str) -> str:
        request = json.loads(user)
        if "acceptance_criteria" not in request or "public_source_context" not in request:
            raise RuntimeError("independent_test_provider_request_contract_invalid")
        self.calls += 1
        return json.dumps({
            "summary": "Independently verify the public answer contract.",
            "tests": [{
                "path": "tests/test_neel_generated_sample_contract.py",
                "content": (
                    "import unittest\n"
                    "from neel_core.sample import answer\n"
                    "class GeneratedSampleContractTests(unittest.TestCase):\n"
                    "    def test_answer_matches_acceptance_criterion(self):\n"
                    "        self.assertEqual(answer(), 42)\n"
                ),
                "criterion_ids": ["AC-1"],
                "category": "positive",
            }],
        })


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="neel-supervised-e2e")
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if output.exists():
        print("Refusing to overwrite an existing E2E evidence directory.", file=sys.stderr)
        return 2
    output.mkdir(parents=True, exist_ok=False)

    report: dict = {
        "schema_version": 1,
        "proof": "neel_supervised_developer_test_engineer_docker_repair_e2e",
        "provider_mode": "deterministic_offline_fixtures",
        "model_api_used": False,
        "provider_credentials_used": False,
        "git_write": False,
        "commit": False,
        "push": False,
        "merge": False,
        "deploy": False,
    }
    try:
        python = shutil.which("python3")
        if not python:
            raise RuntimeError("host_python3_not_found")
        with tempfile.TemporaryDirectory(prefix="neel-supervised-e2e-") as temp:
            temp_root = Path(temp)
            source = temp_root / "source"
            package = source / "src" / "neel_core"
            package.mkdir(parents=True)
            (source / "tests").mkdir()
            (package / "__init__.py").write_text("", encoding="utf-8")
            original_source = "def answer():\n    return -1\n"
            (package / "sample.py").write_text(original_source, encoding="utf-8")
            workspace = temp_root / "isolated-workspace"
            sandbox_host = temp_root / "sandbox-host"
            sandbox_host.mkdir()

            policy = SandboxPolicy(
                allowed_executables=(os.path.realpath(python),),
                timeout_seconds=30,
                memory_limit_bytes=512 * 1024 * 1024,
                cpu_seconds=20,
                max_output_bytes=128 * 1024,
                max_processes=16,
                max_open_files=64,
            )
            docker = DockerSandbox(sandbox_host, policy)
            repository_runner = SandboxedRepositoryTestRunner(
                docker, python_executable=os.path.realpath(python)
            )
            execution_adapter = SandboxedRepositoryExecutionAdapter(repository_runner)
            developer_provider = DeterministicDeveloperProvider()
            test_provider = DeterministicIndependentTestProvider()

            runner = SupervisedMissionRunner(
                developer_provider,
                test_provider,
                execution_adapter,
                acceptance_criteria=("The public answer() function returns 42.",),
                max_attempts=3,
            )
            result = runner.run(
                "Implement neel_core.sample.answer so it returns 42.",
                source,
                workspace,
            )

            source_unchanged = (package / "sample.py").read_text(encoding="utf-8") == original_source
            sandbox_reports = execution_adapter.execution_reports
            report.update({
                "mission": result,
                "developer_provider_calls": developer_provider.calls,
                "independent_test_provider_calls": test_provider.calls,
                "sandbox_attempt_count": len(sandbox_reports),
                "sandbox_reports": [
                    {
                        "status": item["status"],
                        "backend": item["sandbox_backend"],
                        "preflight": item["preflight"],
                        "network_access": item["network_access"],
                        "host_fallback": item["host_fallback"],
                        "repository_file_count": item["repository_file_count"],
                        "archive_sha256": item["archive_sha256"],
                        "stdout_excerpt": item["stdout"][-3000:],
                        "stderr_excerpt": item["stderr"][-1500:],
                    }
                    for item in sandbox_reports
                ],
                "source_checkout_unchanged": source_unchanged,
                "generated_test_exists": (
                    workspace / "tests/test_neel_generated_sample_contract.py"
                ).is_file(),
            })

            if result["status"] != "verified":
                raise RuntimeError("supervised_mission_not_verified")
            test_evidence = result.get("independent_test_engineer") or {}
            if (test_evidence.get("status") != "generated_and_executed"
                or test_evidence.get("execution_status") != "passed"):
                raise RuntimeError("independent_test_engineer_execution_evidence_inaccurate")
            if result["developer_attempt_count"] != 2 or developer_provider.calls != 2:
                raise RuntimeError("bounded_repair_loop_did_not_use_expected_two_attempts")
            if test_provider.calls != 2 or len(sandbox_reports) != 2:
                raise RuntimeError("independent_test_engineer_or_sandbox_not_invoked_per_attempt")
            if sandbox_reports[0]["status"] != "failed" or sandbox_reports[1]["status"] != "passed":
                raise RuntimeError("expected_first_failure_then_second_pass_not_observed")
            if any(item["sandbox_backend"] != "docker" for item in sandbox_reports):
                raise RuntimeError("non_docker_sandbox_backend_observed")
            if any(item["network_access"] is not False or item["host_fallback"] is not False for item in sandbox_reports):
                raise RuntimeError("sandbox_network_or_host_fallback_attestation_failed")
            if not source_unchanged or not report["generated_test_exists"]:
                raise RuntimeError("source_checkout_mutated_or_generated_test_missing")
            if result["git_write"] or result["merge"] or result["deploy"]:
                raise RuntimeError("forbidden_repository_side_effect_reported")
            if not result["owner_approval_required"]:
                raise RuntimeError("owner_approval_gate_missing")

            report["status"] = "passed"
            report["security_checks"] = {
                "real_docker_backend": True,
                "docker_preflight_passed_each_attempt": all(x["preflight"] == "passed" for x in sandbox_reports),
                "network_disabled_each_attempt": all(x["network_access"] is False for x in sandbox_reports),
                "no_host_fallback": all(x["host_fallback"] is False for x in sandbox_reports),
                "independent_tests_generated_and_executed": True,
                "first_attempt_failed": True,
                "second_attempt_repaired_and_passed": True,
                "source_checkout_unchanged": True,
                "owner_approval_required": True,
                "no_model_api_or_credentials": True,
                "no_git_write_merge_or_deploy": True,
            }
    except Exception as exc:
        report["status"] = "failed"
        report["error_type"] = type(exc).__name__
        report["error"] = " ".join(str(exc).split())[:1200]

    serialized = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    report_path = output / "report.json"
    report_path.write_text(serialized, encoding="utf-8")
    report["report_sha256"] = hashlib.sha256(report_path.read_bytes()).hexdigest()
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
