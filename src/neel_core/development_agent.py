"""Persistent, owner-scoped intake and read-only planning for NEEL development missions.

This first runtime slice reuses PersistentTaskQueue. It does not call an LLM,
inspect a remote repository, apply patches, execute commands, commit, push,
merge, or deploy. Its plan explicitly marks capabilities that are not enabled.
"""
from __future__ import annotations

import re
import time
from typing import Any, Callable

from .worker_queue import PersistentTaskQueue


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}$")
_SAFE_SCOPE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$")
_MAX_REQUEST_CHARS = 4000


class DevelopmentMissionError(ValueError):
    """A development mission request is invalid or outside its owner scope."""


def build_read_only_development_plan(
    payload: dict[str, Any],
    context: Any | None = None,
) -> dict[str, Any]:
    """Build a bounded, deterministic plan without accessing source files or tools."""
    if not isinstance(payload, dict) or set(payload) != {"request"}:
        raise DevelopmentMissionError("invalid_development_mission_payload")
    request = payload["request"]
    if not isinstance(request, str) or not request.strip() or len(request) > _MAX_REQUEST_CHARS:
        raise DevelopmentMissionError("request_must_contain_1_to_4000_characters")

    return {
        "schema_version": 1,
        "mode": "read_only_planning",
        "request": request.strip(),
        "steps": [
            {"id": "inspect_scope", "status": "planned", "capability": "read_only"},
            {"id": "identify_reusable_components", "status": "planned", "capability": "read_only"},
            {"id": "prepare_isolated_patch", "status": "blocked", "reason": "patch_workspace_not_enabled"},
            {"id": "run_allowlisted_tests", "status": "blocked", "reason": "sandbox_host_not_verified"},
            {"id": "produce_diff_and_report", "status": "blocked", "reason": "patch_execution_not_enabled"},
            {"id": "await_owner_review", "status": "required", "reason": "owner_approval_gate"},
        ],
        "safety": {
            "repository_write": False,
            "shell_execution": False,
            "network_access": False,
            "secret_access": False,
            "automatic_commit_or_push": False,
            "merge_or_deploy": False,
            "owner_approval_required_for_changes": True,
        },
        "limitations": [
            "This version creates a plan only; it does not inspect repository contents.",
            "Model/provider integration is not enabled.",
            "Patch generation and sandboxed test execution are not enabled.",
        ],
    }


class DevelopmentMissionManager:
    """Owner/project-scoped mission API backed by NEEL's existing durable queue."""

    def __init__(
        self,
        queue: PersistentTaskQueue,
        *,
        clock: Callable[[], float] = time.time,
        max_attempts: int = 1,
        admission_window_seconds: int = 3600,
        max_missions_per_window: int = 20,
        max_active_missions: int = 5,
    ) -> None:
        if not isinstance(queue, PersistentTaskQueue):
            raise TypeError("DevelopmentMissionManager requires PersistentTaskQueue")
        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 3:
            raise ValueError("max_attempts must be between 1 and 3")
        for value, field in (
            (admission_window_seconds, "admission_window_seconds"),
            (max_missions_per_window, "max_missions_per_window"),
            (max_active_missions, "max_active_missions"),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{field} must be a positive integer")
        self.queue = queue
        self.clock = clock
        self.max_attempts = max_attempts
        self.admission_window_seconds = admission_window_seconds
        self.max_missions_per_window = max_missions_per_window
        self.max_active_missions = max_active_missions

    @staticmethod
    def _validate_scope(value: str, field: str) -> None:
        if not isinstance(value, str) or not _SAFE_SCOPE.fullmatch(value):
            raise DevelopmentMissionError(f"{field} has an invalid format")

    def submit(
        self,
        mission_id: str,
        *,
        owner_id: str,
        project_id: str,
        request: str,
    ) -> dict[str, Any]:
        if not isinstance(mission_id, str) or not _SAFE_ID.fullmatch(mission_id):
            raise DevelopmentMissionError("mission_id must be 8-128 safe characters")
        self._validate_scope(owner_id, "owner_id")
        self._validate_scope(project_id, "project_id")
        if not isinstance(request, str) or not request.strip() or len(request) > _MAX_REQUEST_CHARS:
            raise DevelopmentMissionError("request must contain 1-4000 characters")

        result = self.queue.enqueue_with_owner_limits(
            mission_id,
            {
                "operation": "development_plan",
                "payload": {"request": request.strip()},
            },
            now=int(self.clock()),
            max_attempts=self.max_attempts,
            owner_id=owner_id,
            project_id=project_id,
            window_seconds=self.admission_window_seconds,
            max_recent=self.max_missions_per_window,
            max_active=self.max_active_missions,
        )
        return {"mission_id": mission_id, **result}

    def get(self, mission_id: str, *, owner_id: str) -> dict[str, Any] | None:
        if not isinstance(owner_id, str) or not owner_id:
            raise DevelopmentMissionError("owner_id is required")
        task = self.queue.get_for_owner(mission_id, owner_id)
        if task is None or task.get("payload", {}).get("operation") != "development_plan":
            return None
        if task.get("error_code") == "cancelled":
            task["state"] = "cancelled"
        return task

    def list(self, *, owner_id: str, limit: int = 50) -> list[dict[str, Any]]:
        tasks = self.queue.list_for_owner(owner_id, limit=limit)
        missions = []
        for task in tasks:
            if task.get("payload", {}).get("operation") == "development_plan":
                if task.get("error_code") == "cancelled":
                    task["state"] = "cancelled"
                missions.append(task)
        return missions

    def cancel(self, mission_id: str, *, owner_id: str) -> bool:
        task = self.get(mission_id, owner_id=owner_id)
        if task is None or task["state"] not in {"queued", "running"}:
            return False
        return self.queue.cancel_for_owner(
            mission_id,
            owner_id,
            now=int(self.clock()),
        )
