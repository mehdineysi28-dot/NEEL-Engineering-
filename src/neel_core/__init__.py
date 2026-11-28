"""NEEL Core: safety-first task orchestration primitives."""

from .audit import JsonlAuditLog
from .engine import TaskEngine, TaskExecutionError
from .models import ApprovalDecision, RiskLevel, Task, TaskResult, TaskStatus
from .security import ApprovalAuthority, ApprovalRequiredError, classify_risk
from .workspace import WorkspaceGuard, WorkspaceViolation

__all__ = [
    "ApprovalAuthority", "ApprovalDecision", "ApprovalRequiredError",
    "JsonlAuditLog", "RiskLevel", "Task", "TaskEngine",
    "TaskExecutionError", "TaskResult", "TaskStatus", "WorkspaceGuard",
    "WorkspaceViolation", "classify_risk",
]
