"""Fail-closed, plan-only adapter boundary for OpenHands.

The first iteration maps NEEL mission data into a serializable proposal.
It deliberately does not instantiate OpenHands, call a model, access files,
execute commands, install dependencies, or make network requests.
"""
from __future__ import annotations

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
    """Translate a NEEL mission mapping into a safe, plan-only proposal."""

    def __init__(self, policy: AdapterPolicy | None = None) -> None:
        self.policy = policy or AdapterPolicy()

    def prepare(self, mission: Mapping[str, Any]) -> PreparedMission:
        mission_id = mission.get("mission_id")
        workspace = mission.get("workspace")
        instruction = mission.get("instruction")

        if not isinstance(mission_id, str) or not mission_id.strip():
            raise AdapterRejected("mission_id must be a non-empty string")
        if not isinstance(workspace, str) or not workspace.strip():
            raise AdapterRejected("workspace must be a non-empty relative path")
        if not isinstance(instruction, str) or not instruction.strip():
            raise AdapterRejected("instruction must be a non-empty string")
        if len(instruction) > self.policy.max_instruction_chars:
            raise AdapterRejected("instruction exceeds configured size limit")

        path = PurePosixPath(workspace)
        if path.is_absolute() or any(part in {"..", "."} for part in path.parts):
            raise AdapterRejected("workspace must remain inside the assigned workspace")
        if "\\" in workspace or "\x00" in workspace:
            raise AdapterRejected("workspace contains unsupported path characters")

        # Fail closed even if a caller attempts to opt into execution/provider access.
        if self.policy.allow_provider_calls or self.policy.allow_execution or self.policy.allow_network:
            raise AdapterRejected("this adapter version is plan-only; provider, execution and network are disabled")

        return PreparedMission(
            mission_id=mission_id.strip(),
            workspace_relative_path=path.as_posix(),
            instruction=instruction.strip(),
        )
