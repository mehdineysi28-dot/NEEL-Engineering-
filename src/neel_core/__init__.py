"""NEEL Core: safety-first task orchestration primitives."""

from .audit import JsonlAuditLog
from .bridge import BridgeStore, NEELBridge, sign_request
from .engine import TaskEngine, TaskExecutionError
from .models import ApprovalDecision, RiskLevel, Task, TaskResult, TaskStatus
from .security import ApprovalAuthority, ApprovalRequiredError, classify_risk
from .workspace import WorkspaceGuard, WorkspaceViolation

__all__ = [
    "ApprovalAuthority", "ApprovalDecision", "ApprovalRequiredError",
    "BridgeStore", "JsonlAuditLog", "NEELBridge", "RiskLevel", "Task",
    "TaskEngine", "TaskExecutionError", "TaskResult", "TaskStatus",
    "WorkspaceGuard", "WorkspaceViolation", "classify_risk", "sign_request",
]
