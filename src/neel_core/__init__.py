"""NEEL Core: safety-first task orchestration primitives."""

from .audit import JsonlAuditLog
from .bridge import BridgeStore, NEELBridge, sign_request
from .engine import TaskEngine, TaskExecutionError
from .models import ApprovalDecision, RiskLevel, Task, TaskResult, TaskStatus
from .orchestrator import SpecialistRole, TaskOrchestrator, TaskPlan, WorkStep
from .security import ApprovalAuthority, ApprovalRequiredError, classify_risk
from .sandbox import BubblewrapSandbox, SandboxError, SandboxLimitExceeded, SandboxResult, SandboxUnavailableError
from .task_queue import QueuedTask, TaskQueue
from .worker import TaskWorker, safe_operation_handlers
from .workspace import WorkspaceGuard, WorkspaceViolation

__all__ = [
    "ApprovalAuthority", "ApprovalDecision", "ApprovalRequiredError",
    "BridgeStore", "JsonlAuditLog", "NEELBridge", "RiskLevel", "Task",
    "TaskEngine", "TaskExecutionError", "TaskResult", "TaskStatus",
    "SpecialistRole", "TaskOrchestrator", "TaskPlan", "WorkStep",
    "WorkspaceGuard", "WorkspaceViolation", "QueuedTask", "TaskQueue", "TaskWorker", "safe_operation_handlers",
    "BubblewrapSandbox", "SandboxError", "SandboxLimitExceeded",
    "SandboxResult", "SandboxUnavailableError",
    "classify_risk", "sign_request",
]
