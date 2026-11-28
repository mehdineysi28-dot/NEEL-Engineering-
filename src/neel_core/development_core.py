"""Owner-gated lifecycle contract for NEEL's isolated development core.

This module is deliberately a pure domain model: it does not execute commands,
read or write workspaces, call agents, persist state, or apply patches. Runtime
adapters must enforce OS isolation and persist transitions before being enabled.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import PurePosixPath


_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_MAX_ARTIFACT_BYTES = 20 * 1024 * 1024
_MAX_ARTIFACTS = 32


class DevelopmentCoreError(ValueError):
    """A development task violates its lifecycle or artifact contract."""


class DevelopmentStage(str, Enum):
    PLANNED = "planned"
    INSPECTED = "inspected"
    PATCHED = "patched"
    TESTED = "tested"
    DIFF_READY = "diff_ready"
    AWAITING_OWNER = "awaiting_owner"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"


class ArtifactKind(str, Enum):
    INSPECTION_REPORT = "inspection_report"
    PATCH = "patch"
    TEST_REPORT = "test_report"
    DIFF = "diff"


_REQUIRED_ARTIFACT = {
    DevelopmentStage.INSPECTED: ArtifactKind.INSPECTION_REPORT,
    DevelopmentStage.PATCHED: ArtifactKind.PATCH,
    DevelopmentStage.TESTED: ArtifactKind.TEST_REPORT,
    DevelopmentStage.DIFF_READY: ArtifactKind.DIFF,
}

_NEXT_STAGE = {
    DevelopmentStage.PLANNED: DevelopmentStage.INSPECTED,
    DevelopmentStage.INSPECTED: DevelopmentStage.PATCHED,
    DevelopmentStage.PATCHED: DevelopmentStage.TESTED,
    DevelopmentStage.TESTED: DevelopmentStage.DIFF_READY,
    DevelopmentStage.DIFF_READY: DevelopmentStage.AWAITING_OWNER,
}


@dataclass(frozen=True)
class DevelopmentArtifact:
    """Metadata for an artifact stored in a separately guarded workspace."""

    kind: ArtifactKind
    relative_path: str
    sha256: str
    size_bytes: int

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ArtifactKind):
            raise DevelopmentCoreError("artifact kind must be an ArtifactKind")
        if not isinstance(self.relative_path, str) or not self.relative_path or len(self.relative_path) > 512:
            raise DevelopmentCoreError("artifact path must be a non-empty relative path")
        path = PurePosixPath(self.relative_path)
        if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
            raise DevelopmentCoreError("artifact path must not escape its task workspace")
        if str(path) != self.relative_path:
            raise DevelopmentCoreError("artifact path must use normalized relative-path syntax")
        if "\\" in self.relative_path or "\x00" in self.relative_path:
            raise DevelopmentCoreError("artifact path contains an invalid character")
        if not isinstance(self.sha256, str) or not _SHA256.fullmatch(self.sha256):
            raise DevelopmentCoreError("artifact sha256 must be 64 lowercase hexadecimal characters")
        if (isinstance(self.size_bytes, bool) or not isinstance(self.size_bytes, int)
                or not 0 <= self.size_bytes <= _MAX_ARTIFACT_BYTES):
            raise DevelopmentCoreError("artifact size is outside the allowed range")


@dataclass(frozen=True)
class DevelopmentTask:
    """Immutable, owner-scoped development lifecycle with an explicit approval gate."""

    task_id: str
    owner_id: str
    project_id: str
    request: str
    stage: DevelopmentStage = DevelopmentStage.PLANNED
    artifacts: tuple[DevelopmentArtifact, ...] = ()
    owner_decision_by: str | None = None
    owner_decision_note: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("task_id", "owner_id", "project_id"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not _SAFE_ID.fullmatch(value):
                raise DevelopmentCoreError(f"{field_name} has an invalid format")
        if not isinstance(self.request, str) or not self.request.strip() or len(self.request) > 4000:
            raise DevelopmentCoreError("request must contain 1-4000 characters")
        if not isinstance(self.stage, DevelopmentStage):
            raise DevelopmentCoreError("stage must be a DevelopmentStage")
        if not isinstance(self.artifacts, tuple) or len(self.artifacts) > _MAX_ARTIFACTS:
            raise DevelopmentCoreError("artifacts must be a bounded tuple")
        if any(not isinstance(item, DevelopmentArtifact) for item in self.artifacts):
            raise DevelopmentCoreError("all artifacts must be DevelopmentArtifact values")
        paths = [item.relative_path for item in self.artifacts]
        if len(paths) != len(set(paths)):
            raise DevelopmentCoreError("artifact paths must be unique within a task")

        required_sequence = (
            ArtifactKind.INSPECTION_REPORT,
            ArtifactKind.PATCH,
            ArtifactKind.TEST_REPORT,
            ArtifactKind.DIFF,
        )
        actual_sequence = tuple(item.kind for item in self.artifacts)
        required_count_by_stage = {
            DevelopmentStage.PLANNED: 0,
            DevelopmentStage.INSPECTED: 1,
            DevelopmentStage.PATCHED: 2,
            DevelopmentStage.TESTED: 3,
            DevelopmentStage.DIFF_READY: 4,
            DevelopmentStage.AWAITING_OWNER: 4,
            DevelopmentStage.APPROVED: 4,
            DevelopmentStage.REJECTED: 4,
        }
        if self.stage is DevelopmentStage.FAILED:
            valid_evidence = actual_sequence == required_sequence[:len(actual_sequence)]
        else:
            required_count = required_count_by_stage[self.stage]
            valid_evidence = actual_sequence == required_sequence[:required_count]
        if not valid_evidence:
            raise DevelopmentCoreError("stage does not match its ordered evidence artifacts")

        if self.stage in {DevelopmentStage.APPROVED, DevelopmentStage.REJECTED}:
            if self.owner_decision_by != self.owner_id:
                raise DevelopmentCoreError("final owner decision must be recorded by the task owner")
            if self.owner_decision_note is not None and (
                not isinstance(self.owner_decision_note, str) or len(self.owner_decision_note) > 1000
            ):
                raise DevelopmentCoreError("owner decision note must be a string of at most 1000 characters")
        elif self.owner_decision_by is not None or self.owner_decision_note is not None:
            raise DevelopmentCoreError("owner decision metadata is only valid for a final decision")

    @classmethod
    def create(cls, task_id: str, owner_id: str, project_id: str, request: str) -> "DevelopmentTask":
        return cls(task_id=task_id, owner_id=owner_id, project_id=project_id, request=request)

    def advance(
        self,
        next_stage: DevelopmentStage,
        artifact: DevelopmentArtifact | None = None,
    ) -> "DevelopmentTask":
        """Advance exactly one stage, requiring the evidence artifact for that stage."""
        expected = _NEXT_STAGE.get(self.stage)
        if expected is None or next_stage is not expected:
            raise DevelopmentCoreError("invalid development lifecycle transition")
        required_kind = _REQUIRED_ARTIFACT.get(next_stage)
        if required_kind is None or artifact is None or artifact.kind is not required_kind:
            raise DevelopmentCoreError("the required stage evidence artifact is missing or has the wrong kind")
        if any(item.relative_path == artifact.relative_path for item in self.artifacts):
            raise DevelopmentCoreError("artifact path already exists in this task")
        if len(self.artifacts) >= _MAX_ARTIFACTS:
            raise DevelopmentCoreError("task artifact limit reached")
        return replace(self, stage=next_stage, artifacts=(*self.artifacts, artifact))

    def request_owner_decision(self) -> "DevelopmentTask":
        if self.stage is not DevelopmentStage.DIFF_READY:
            raise DevelopmentCoreError("owner review requires a completed test report and diff")
        if not any(item.kind is ArtifactKind.TEST_REPORT for item in self.artifacts):
            raise DevelopmentCoreError("owner review requires test evidence")
        if not any(item.kind is ArtifactKind.DIFF for item in self.artifacts):
            raise DevelopmentCoreError("owner review requires a diff artifact")
        return replace(self, stage=DevelopmentStage.AWAITING_OWNER)

    def decide(self, actor_id: str, *, approved: bool, note: str = "") -> "DevelopmentTask":
        """Record the owner's decision; approval does not apply, commit, push or deploy a patch."""
        if self.stage is not DevelopmentStage.AWAITING_OWNER:
            raise DevelopmentCoreError("task is not awaiting owner approval")
        if actor_id != self.owner_id:
            raise DevelopmentCoreError("only the authenticated task owner may decide")
        if type(approved) is not bool:
            raise DevelopmentCoreError("approved must be boolean")
        if not isinstance(note, str) or len(note) > 1000:
            raise DevelopmentCoreError("decision note must be a string of at most 1000 characters")
        return replace(
            self,
            stage=DevelopmentStage.APPROVED if approved else DevelopmentStage.REJECTED,
            owner_decision_by=actor_id,
            owner_decision_note=note,
        )

    def fail(self) -> "DevelopmentTask":
        """Mark a non-final task failed; no transition out of a final state is allowed."""
        if self.stage in {DevelopmentStage.APPROVED, DevelopmentStage.REJECTED, DevelopmentStage.FAILED}:
            raise DevelopmentCoreError("final development task cannot be failed or reopened")
        return replace(self, stage=DevelopmentStage.FAILED)
