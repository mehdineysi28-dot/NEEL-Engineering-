"""Minimal task engine with fail-closed approval and audit behavior."""

from collections.abc import Callable
from typing import Any

from .audit import JsonlAuditLog
from .models import ApprovalDecision, RiskLevel, Task, TaskResult, TaskStatus
from .security import ApprovalAuthority, classify_risk, require_owner_approval


class TaskExecutionError(RuntimeError):
    pass


class RetryableTaskError(TaskExecutionError):
    """Handler signal for a transient failure that is safe to retry."""


class TaskEngine:
    def __init__(
        self, audit_log: JsonlAuditLog, owner_id: str,
        approval_authority: ApprovalAuthority | None = None,
    ) -> None:
        if not owner_id:
            raise ValueError("owner_id is required")
        self.audit_log = audit_log
        self.owner_id = owner_id
        self.approval_authority = approval_authority

    def execute(
        self,
        task: Task,
        handler: Callable[[Task], Any],
        approval: ApprovalDecision | None = None,
    ) -> TaskResult:
        risk = classify_risk(task)
        self.audit_log.record(
            "task_received", task_id=task.task_id, operation=task.operation,
            risk=risk.value, requested_by=task.requested_by,
        )
        try:
            require_owner_approval(
                task, risk, approval, self.owner_id, self.approval_authority
            )
        except PermissionError as exc:
            self.audit_log.record("task_blocked", task_id=task.task_id, reason=str(exc))
            return TaskResult(task.task_id, TaskStatus.BLOCKED, risk, error=str(exc))

        self.audit_log.record("task_started", task_id=task.task_id, risk=risk.value)
        try:
            output = handler(task)
        except RetryableTaskError as exc:
            self.audit_log.record("task_retryable_failure", task_id=task.task_id, error=str(exc))
            raise
        except Exception as exc:
            self.audit_log.record("task_failed", task_id=task.task_id, error=str(exc))
            return TaskResult(task.task_id, TaskStatus.FAILED, risk, error=str(exc))

        self.audit_log.record("task_succeeded", task_id=task.task_id)
        return TaskResult(task.task_id, TaskStatus.SUCCEEDED, risk, output=output)
