"""Typed domain models for NEEL task execution."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from uuid import uuid4


class RiskLevel(str, Enum):
    SAFE = "safe"
    CONTROLLED = "controlled"
    SENSITIVE = "sensitive"
    DESTRUCTIVE = "destructive"


class TaskStatus(str, Enum):
    PENDING = "pending"
    BLOCKED = "blocked"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True)
class Task:
    title: str
    operation: str
    payload: dict[str, Any] = field(default_factory=dict)
    task_id: str = field(default_factory=lambda: str(uuid4()))
    requested_by: str = "user"

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("Task title cannot be empty")
        if not self.operation.strip():
            raise ValueError("Task operation cannot be empty")


@dataclass(frozen=True)
class ApprovalDecision:
    """Signed, time-limited approval; never construct manually in production."""
    task_id: str
    owner_id: str
    expires_at: int
    nonce: str
    signature: str
    task_fingerprint: str = ""


@dataclass(frozen=True)
class TaskResult:
    task_id: str
    status: TaskStatus
    risk: RiskLevel
    output: Any = None
    error: str | None = None
