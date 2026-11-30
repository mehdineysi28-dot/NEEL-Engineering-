"""Fail-closed, plan-only adapter boundary for OpenHands.

This module deliberately does not instantiate the upstream SDK, call a model,
access files, execute commands, install dependencies, or make network requests.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath
from typing import Any, Mapping


class AdapterRejected(ValueError):
    """Raised when a mission violates the adapter's safety boundary."""


@dataclass(frozen=True)
class AdapterPolicy:
    allow_provider_calls: bool = False
    allow_execution: bool = False
    allow_network: bool = False
    require_owner_approval_for_writes: bool = True
    max_instruction_chars: int = 8_000


@dataclass(frozen=True)
class PreparedMission:
    mission_id: str
    workspace_relative_path: str
    instruction: str
    mode: str = "dry_run"
    provider_enabled: bool = False
    execution_enabled: bool = False
    network_enabled: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class OpenHandsMissionAdapter:
    """Translate a validated NEEL mission envelope into a plan-only proposal.

    This is an adapter contract, not a live OpenHands runtime integration.
    """

    def __init__(self, policy: AdapterPolicy | None = None) -> None:
        self.policy = policy or AdapterPolicy()

    def prepare_neel_task(
        self,
        task: Any,
        workspace_guard: Any,
        instruction: str,
        *,
        audit_log: Any | None = None,
    ) -> dict[str, Any]:
        """Prepare an existing NEEL Core Task without executing it.

        Uses NEEL's canonical risk classifier and guarded workspace resolver.
        The optional audit logger records only preparation metadata. No approval
        is inferred, no provider is called, and no files or commands are executed.
        """
        from neel_core.models import Task
        from neel_core.security import classify_risk
        from neel_core.workspace import WorkspaceGuard

        if not isinstance(task, Task):
            raise AdapterRejected("task must be an existing NEEL Core Task")
        if not isinstance(workspace_guard, WorkspaceGuard):
            raise AdapterRejected("workspace_guard must be a NEEL WorkspaceGuard")

        prepared = self.prepare({
            "mission_id": task.task_id,
            "workspace": "neel-openhands/" + task.task_id,
            "instruction": instruction,
        })
        try:
            resolved_workspace = workspace_guard.resolve(prepared.workspace_relative_path)
            relative_workspace = resolved_workspace.relative_to(workspace_guard.root).as_posix()
        except (ValueError, OSError, PermissionError) as exc:
            raise AdapterRejected("workspace is outside the configured NEEL workspace") from exc

        risk = classify_risk(task)
        result = {
            "task_id": task.task_id,
            "title": task.title,
            "operation": task.operation,
            "risk": risk.value,
            "workspace_relative_path": relative_workspace,
            "mode": "dry_run",
            "provider_enabled": False,
            "execution_enabled": False,
            "network_enabled": False,
            "approval_verified": False,
        }
        if audit_log is not None:
            record = getattr(audit_log, "record", None)
            if not callable(record):
                raise AdapterRejected("audit_log must expose record(event, **fields)")
            record(
                "openhands.mission_prepared",
                task_id=task.task_id,
                operation=task.operation,
                risk=risk.value,
                mode="dry_run",
            )
        return result

    def prepare(self, mission: Mapping[str, Any]) -> PreparedMission:
        mission_id = mission.get("mission_id")
        workspace = mission.get("workspace")
        instruction = mission.get("instruction")
        write_intent = mission.get("write_intent", False)
        owner_approved = mission.get("owner_approved", False)

        if not isinstance(mission_id, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", mission_id
        ):
            raise AdapterRejected("mission_id must be 1-128 safe identifier characters")
        if not isinstance(workspace, str) or not workspace:
            raise AdapterRejected("workspace must be a non-empty relative path")
        if not isinstance(instruction, str) or not instruction.strip():
            raise AdapterRejected("instruction must be a non-empty string")
        if len(instruction) > self.policy.max_instruction_chars:
            raise AdapterRejected("instruction exceeds configured size limit")
        if not isinstance(write_intent, bool) or not isinstance(owner_approved, bool):
            raise AdapterRejected("write_intent and owner_approved must be boolean values")
        if write_intent:
            # A caller-provided boolean is not a cryptographic NEEL ApprovalDecision.
            # This prototype cannot authorize writes; approval must be verified by
            # NEEL's ApprovalAuthority in a future, separately reviewed runtime adapter.
            raise AdapterRejected("write operations are not supported by this plan-only adapter")

        # Validate raw path segments before pathlib normalizes dot/repeated separators.
        if (
            workspace.startswith("/")
            or "\\" in workspace
            or "\x00" in workspace
            or ":" in workspace
            or any(ord(char) < 32 for char in workspace)
        ):
            raise AdapterRejected("workspace contains an absolute or unsupported path")
        segments = workspace.split("/")
        if any(segment in {"", ".", ".."} for segment in segments):
            raise AdapterRejected("workspace must not contain empty, dot, or parent segments")
        path = PurePosixPath(workspace)
        if path.is_absolute():
            raise AdapterRejected("workspace must be relative")

        # Fail closed even if a caller attempts to opt into runtime capabilities.
        if self.policy.allow_provider_calls or self.policy.allow_execution or self.policy.allow_network:
            raise AdapterRejected(
                "this adapter version is plan-only; provider, execution and network are disabled"
            )

        return PreparedMission(
            mission_id=mission_id,
            workspace_relative_path=path.as_posix(),
            instruction=instruction.strip(),
        )
