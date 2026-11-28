"""Risk classification and owner-approval policy."""

from .models import ApprovalDecision, RiskLevel, Task


class ApprovalRequiredError(PermissionError):
    """Raised when an operation lacks a valid owner approval."""


# Explicit allowlists are safer than guessing from arbitrary natural-language text.
_SAFE_OPERATIONS = {
    "read_file", "list_files", "analyze_text", "calculate", "run_unit_tests",
}
_CONTROLLED_OPERATIONS = {
    "write_workspace_file", "create_branch", "create_commit",
}
_SENSITIVE_OPERATIONS = {
    "network_request", "install_dependency", "deploy", "change_permissions",
}
_DESTRUCTIVE_OPERATIONS = {
    "delete_file", "delete_directory", "drop_database", "force_push",
}


def classify_risk(task: Task) -> RiskLevel:
    operation = task.operation.strip().lower()
    if operation in _DESTRUCTIVE_OPERATIONS:
        return RiskLevel.DESTRUCTIVE
    if operation in _SENSITIVE_OPERATIONS:
        return RiskLevel.SENSITIVE
    if operation in _CONTROLLED_OPERATIONS:
        return RiskLevel.CONTROLLED
    if operation in _SAFE_OPERATIONS:
        return RiskLevel.SAFE
    # Unknown operations fail closed.
    return RiskLevel.SENSITIVE


def require_owner_approval(
    task: Task,
    risk: RiskLevel,
    decision: ApprovalDecision | None,
    owner_id: str,
) -> None:
    if risk in (RiskLevel.SAFE, RiskLevel.CONTROLLED):
        return
    if decision is None:
        raise ApprovalRequiredError(f"Owner approval required for {risk.value} operation")
    if decision.task_id != task.task_id or decision.owner_id != owner_id or not decision.approved:
        raise ApprovalRequiredError("Approval is missing, denied, or does not match this task and owner")
