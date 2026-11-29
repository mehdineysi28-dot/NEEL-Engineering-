"""Supervised Developer -> Independent Test Engineer -> Sandbox orchestration.

All capabilities are injected explicitly. The module has no shell, network, or
Git implementation of its own; test execution must pass through the existing
verified sandbox adapter and its runtime preflight.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .independent_developer import IndependentDeveloper, ModelProvider
from .independent_test_engineer import (
    IndependentTestEngineer,
    IndependentTestEngineerExecutionAdapter,
)


class SupervisedMissionError(ValueError):
    """The supervised engineering pipeline is not safely configured."""


class SupervisedMissionRunner:
    """Coordinate bounded code generation, independent tests and sandbox repair."""

    def __init__(
        self,
        developer_provider: ModelProvider,
        test_engineer_provider: ModelProvider,
        sandbox_execution_adapter,
        *,
        acceptance_criteria: tuple[str, ...],
        max_attempts: int = 3,
    ) -> None:
        if developer_provider is None or not callable(getattr(developer_provider, "complete", None)):
            raise SupervisedMissionError("developer_provider_required")
        if test_engineer_provider is None or not callable(getattr(test_engineer_provider, "complete", None)):
            raise SupervisedMissionError("independent_test_provider_required")
        if not callable(getattr(sandbox_execution_adapter, "execute", None)):
            raise SupervisedMissionError("verified_sandbox_execution_adapter_required")
        if (not isinstance(acceptance_criteria, tuple) or not acceptance_criteria
            or len(acceptance_criteria) > 20
            or any(not isinstance(item, str) or not item.strip() or len(item) > 500 for item in acceptance_criteria)):
            raise SupervisedMissionError("acceptance_criteria_invalid")
        if type(max_attempts) is not int or not 1 <= max_attempts <= 3:
            raise SupervisedMissionError("max_attempts_must_be_between_1_and_3")
        self.developer = IndependentDeveloper(developer_provider)
        self.test_engineer = IndependentTestEngineer(test_engineer_provider)
        self.sandbox = sandbox_execution_adapter
        self.acceptance_criteria = acceptance_criteria
        self.max_attempts = max_attempts

    def run(
        self,
        mission: str,
        source_repository: str | Path,
        isolated_workspace: str | Path,
    ) -> dict[str, Any]:
        if not isinstance(mission, str) or not mission.strip() or len(mission) > 4000:
            raise SupervisedMissionError("mission_must_contain_1_to_4000_characters")
        adapter = IndependentTestEngineerExecutionAdapter(
            self.test_engineer,
            self.sandbox,
            mission=mission.strip(),
            acceptance_criteria=self.acceptance_criteria,
        )
        result = self.developer.run_mission_with_repair(
            mission.strip(),
            source_repository,
            isolated_workspace,
            adapter,
            max_attempts=self.max_attempts,
        )
        test_report = adapter.last_report
        status = result.get("status", "failed")
        if status == "verified" and test_report is None:
            raise SupervisedMissionError("verified_result_missing_independent_test_evidence")
        return {
            "schema_version": 1,
            "agent": "NEEL Supervised Autonomous Engineering Pipeline",
            "status": status,
            "developer_attempt_count": result.get("attempt_count", 0),
            "developer_attempts": result.get("attempts", []),
            "independent_test_engineer": test_report,
            "sandbox_execution": "verified_adapter_invoked" if test_report else "not_verified",
            "owner_approval_required": True,
            "repository_write": False,
            "git_write": False,
            "commit": False,
            "push": False,
            "merge": False,
            "deploy": False,
            "workspace": result.get("workspace"),
        }
