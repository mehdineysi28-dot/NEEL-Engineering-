"""NEEL Core: safety-first task orchestration primitives."""

from .audit import JsonlAuditLog
from .bridge import BridgeStore, NEELBridge, sign_request
from .engine import TaskEngine, TaskExecutionError
from .models import ApprovalDecision, RiskLevel, Task, TaskResult, TaskStatus
from .orchestrator import SpecialistRole, TaskOrchestrator, TaskPlan, WorkStep
from .security import ApprovalAuthority, ApprovalRequiredError, classify_risk
from .task_queue import QueuedTask, TaskQueue
from .workspace import WorkspaceGuard, WorkspaceViolation

__all__ = [
    "ApprovalAuthority", "ApprovalDecision", "ApprovalRequiredError",
    "BridgeStore", "JsonlAuditLog", "NEELBridge", "RiskLevel", "Task",
    "TaskEngine", "TaskExecutionError", "TaskResult", "TaskStatus",
    "SpecialistRole", "TaskOrchestrator", "TaskPlan", "WorkStep",
    "WorkspaceGuard", "WorkspaceViolation", "QueuedTask", "TaskQueue",
    "classify_risk", "sign_request",
]
