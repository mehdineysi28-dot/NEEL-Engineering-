"""Bounded mission contract and fail-closed policy checks for NEEL.

This module is a pure validation layer. It does not execute commands, access the
network, mutate a repository, or grant capabilities to an agent.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import PurePosixPath
import math
import re
from typing import Iterable


class MissionPolicyError(ValueError):
    """A mission violates the bounded execution contract."""


class MissionState(str, Enum):
    PLANNED = "planned"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"


_TERMINAL_STATES = {
    MissionState.COMPLETED,
    MissionState.FAILED,
    MissionState.CANCELLED,
    MissionState.TIMED_OUT,
}
_SAFE_MISSION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_PROTECTED_ROOTS = {
    ".git", ".github", ".secrets", "secrets", "credentials",
    "node_modules", ".venv", "venv",
}


def _bounded_int(name: str, value: int, minimum: int, maximum: int) -> None:
    if type(value) is not int or not minimum <= value <= maximum:
        raise MissionPolicyError(f"{name}_out_of_range")


def _normalize_relative_path(value: str) -> PurePosixPath:
    if not isinstance(value, str) or not value or len(value) > 512:
        raise MissionPolicyError("path_must_be_a_non_empty_relative_string")
    if "\x00" in value or "\\" in value:
        raise MissionPolicyError("path_contains_forbidden_character")
    path = PurePosixPath(value)
    if path.is_absolute() or value.startswith("/") or any(part in {"", ".", ".."} for part in value.split("/")):
        raise MissionPolicyError("path_must_be_normalized_and_relative")
    if str(path) != value:
        raise MissionPolicyError("path_must_be_normalized_and_relative")
    if any(part.lower() in _PROTECTED_ROOTS for part in path.parts):
        raise MissionPolicyError("path_is_protected")
    return path


@dataclass(frozen=True)
class MissionBudget:
    """Hard upper bounds requested by a mission; never grants extra capability."""

    max_runtime_seconds: int = 300
    max_files: int = 20
    max_patch_bytes: int = 256_000
    max_repair_attempts: int = 2

    def __post_init__(self) -> None:
        _bounded_int("max_runtime_seconds", self.max_runtime_seconds, 1, 3600)
        _bounded_int("max_files", self.max_files, 1, 100)
        _bounded_int("max_patch_bytes", self.max_patch_bytes, 1, 2_000_000)
        _bounded_int("max_repair_attempts", self.max_repair_attempts, 0, 5)


@dataclass(frozen=True)
class MissionPolicy:
    """Allowlist and capability boundary applied before any mission is admitted."""

    allowed_path_roots: tuple[str, ...]
    budget: MissionBudget = MissionBudget()
    allow_network: bool = False
    allow_shell: bool = False
    allow_git_write: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.allowed_path_roots, tuple) or not self.allowed_path_roots:
            raise MissionPolicyError("at_least_one_allowed_path_root_required")
        normalized = tuple(str(_normalize_relative_path(item)) for item in self.allowed_path_roots)
        if len(set(normalized)) != len(normalized):
            raise MissionPolicyError("duplicate_allowed_path_root")
        if normalized != self.allowed_path_roots:
            raise MissionPolicyError("allowed_path_roots_must_be_normalized")
        for name in ("allow_network", "allow_shell", "allow_git_write"):
            value = getattr(self, name)
            if type(value) is not bool:
                raise MissionPolicyError(f"{name}_must_be_boolean")
            if value:
                raise MissionPolicyError("unsafe_capability_not_permitted")
        if not isinstance(self.budget, MissionBudget):
            raise MissionPolicyError("budget_must_be_MissionBudget")

    def validate_path(self, value: str) -> str:
        path = _normalize_relative_path(value)
        if not any(path == PurePosixPath(root) or PurePosixPath(root) in path.parents
                   for root in self.allowed_path_roots):
            raise MissionPolicyError("path_outside_allowlist")
        return str(path)

    def validate_paths(self, paths: Iterable[str]) -> tuple[str, ...]:
        if isinstance(paths, (str, bytes)):
            raise MissionPolicyError("paths_must_be_an_iterable_of_paths")
        try:
            iterator = iter(paths)
        except TypeError as exc:
            raise MissionPolicyError("paths_must_be_an_iterable_of_paths") from exc

        # Enforce the budget while consuming the iterable. This also bounds
        # generators and prevents materializing an arbitrarily large input.
        result: list[str] = []
        seen: set[str] = set()
        for item in iterator:
            if len(result) >= self.budget.max_files:
                raise MissionPolicyError("mission_file_budget_exceeded")
            normalized = self.validate_path(item)
            if normalized in seen:
                raise MissionPolicyError("duplicate_mission_path")
            seen.add(normalized)
            result.append(normalized)
        return tuple(result)

    def require_safe_capabilities(self) -> None:
        if self.allow_network or self.allow_shell or self.allow_git_write:
            raise MissionPolicyError("unsafe_capability_not_permitted")


@dataclass(frozen=True)
class MissionSpec:
    """Versioned, bounded mission input with explicit acceptance criteria."""

    mission_id: str
    request: str
    allowed_paths: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]
    policy: MissionPolicy
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise MissionPolicyError("unsupported_mission_schema_version")
        if not isinstance(self.mission_id, str) or not _SAFE_MISSION_ID.fullmatch(self.mission_id):
            raise MissionPolicyError("invalid_mission_id")
        if not isinstance(self.request, str) or not self.request.strip() or len(self.request) > 4000:
            raise MissionPolicyError("request_must_contain_1_to_4000_characters")
        if not isinstance(self.policy, MissionPolicy):
            raise MissionPolicyError("mission_policy_required")
        if not isinstance(self.allowed_paths, tuple):
            raise MissionPolicyError("allowed_paths_must_be_a_tuple")
        if not isinstance(self.acceptance_criteria, tuple) or not self.acceptance_criteria:
            raise MissionPolicyError("acceptance_criteria_required")
        if len(self.acceptance_criteria) > 20:
            raise MissionPolicyError("too_many_acceptance_criteria")
        for criterion in self.acceptance_criteria:
            if not isinstance(criterion, str) or not criterion.strip() or len(criterion) > 500:
                raise MissionPolicyError("invalid_acceptance_criterion")
        self.policy.require_safe_capabilities()
        normalized = self.policy.validate_paths(self.allowed_paths)
        if normalized != self.allowed_paths:
            raise MissionPolicyError("mission_paths_must_be_normalized")


def transition_mission(
    current: MissionState,
    target: MissionState,
    *,
    elapsed_seconds: int | float | None = None,
    budget: MissionBudget | None = None,
) -> MissionState:
    """Apply terminal-state, cancellation, and timeout rules deterministically."""
    if not isinstance(current, MissionState) or not isinstance(target, MissionState):
        raise MissionPolicyError("mission_states_must_be_valid")
    if current in _TERMINAL_STATES:
        raise MissionPolicyError("terminal_mission_cannot_transition")
    if elapsed_seconds is not None:
        if (
            isinstance(elapsed_seconds, bool)
            or not isinstance(elapsed_seconds, (int, float))
            or (isinstance(elapsed_seconds, float) and not math.isfinite(elapsed_seconds))
            or elapsed_seconds < 0
        ):
            raise MissionPolicyError("invalid_elapsed_seconds")
        if budget is None or not isinstance(budget, MissionBudget):
            raise MissionPolicyError("budget_required_for_timeout_check")
        if elapsed_seconds >= budget.max_runtime_seconds:
            if current is not MissionState.RUNNING:
                raise MissionPolicyError("timeout_requires_running_mission")
            if target is not MissionState.TIMED_OUT:
                raise MissionPolicyError("mission_budget_exceeded")
            return MissionState.TIMED_OUT
    allowed = {
        MissionState.PLANNED: {MissionState.RUNNING, MissionState.CANCELLED, MissionState.FAILED},
        MissionState.RUNNING: {MissionState.COMPLETED, MissionState.CANCELLED, MissionState.FAILED},
    }
    if target not in allowed.get(current, set()):
        raise MissionPolicyError("invalid_mission_state_transition")
    return target
