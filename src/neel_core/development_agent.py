"""Persistent, owner-scoped intake and bounded planning for NEEL development missions.

This module deliberately remains deterministic and read-only: it does not call
an LLM, inspect a repository, apply patches, execute commands, or write Git.
"""
from __future__ import annotations

import re
import time
from typing import Any, Callable

from .worker_queue import PersistentTaskQueue


class DevelopmentMissionError(ValueError):
    """Raised when a development mission request or scope is invalid."""


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}$")
_SAFE_SCOPE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$")
_MAX_REQUEST_CHARS = 4000

# Deterministic routing is a safe interim capability, not a claim of model
# reasoning. Keep the vocabulary explicit and the fallback conservative.
_WORKSTREAMS = {
    "tests": (
        "test", "tests", "testing", "pytest", "unittest", "تست", "آزمون",
    ),
    "security": (
        "security", "secure", "sandbox", "permission", "auth", "csrf",
        "امنیت", "امن", "سندباکس", "احراز هویت",
    ),
    "api": (
        "api", "endpoint", "route", "http", "wsgi", "پایان", "رابط",
    ),
    "worker": (
        "worker", "queue", "job", "lease", "retry", "worker", "صف", "وظیفه",
        "بازیابی", "تلاش مجدد",
    ),
    "pwa": ("pwa", "frontend", "front-end", "javascript", "ui", "رابط کاربری"),
    "docs": ("docs", "documentation", "readme", "مستند", "راهنما"),
    "integration": ("integrate", "integration", "connect", "wire", "یکپارچه", "اتصال"),
}


def _classify_workstream(request: str) -> str:
    normalized = request.casefold()

    # Integration is a cross-cutting intent: requests such as
    # "integrate the queue with the API" mention API vocabulary too, but
    # should be routed to integration rather than the API-only workstream.
    if any(term in normalized for term in _WORKSTREAMS["integration"]):
        return "integration"

    scores = {
        name: sum(1 for term in terms if term in normalized)
        for name, terms in _WORKSTREAMS.items()
    }
    winner = max(scores, key=scores.get)
    return winner if scores[winner] else "general"


def build_read_only_development_plan(
    payload: dict[str, Any],
    context: Any | None = None,
) -> dict[str, Any]:
    """Build a bounded, deterministic plan without accessing source files or tools."""
    if not isinstance(payload, dict) or set(payload) != {"request"}:
        raise DevelopmentMissionError("invalid_development_mission_payload")
    request = payload["request"]
    if not isinstance(request, str) or not request.strip() or len(request) > _MAX_REQUEST_CHARS:
        raise DevelopmentMissionError("request_must_contain_1_to_4000_characters")

    clean_request = request.strip()
    workstream = _classify_workstream(clean_request)
    steps = [
        {"id": "validate_scope", "status": "planned", "capability": "read_only"},
        {"id": "inspect_existing_design", "status": "planned", "capability": "read_only"},
        {"id": "identify_reusable_components", "status": "planned", "capability": "read_only"},
        {"id": "prepare_isolated_patch", "status": "blocked", "reason": "patch_workspace_not_enabled"},
        {"id": "run_allowlisted_tests", "status": "blocked", "reason": "sandbox_host_not_verified"},
        {"id": "produce_diff_and_report", "status": "blocked", "reason": "patch_execution_not_enabled"},
        {"id": "await_owner_review", "status": "required", "reason": "owner_approval_gate"},
    ]
    criteria_by_workstream = {
        "tests": [
            "Existing tests remain unchanged unless a justified regression test is needed.",
            "New tests cover success, invalid input, and relevant failure paths.",
            "The complete approved test suite reports its result without hiding skips.",
        ],
        "security": [
            "Untrusted input is validated at the boundary.",
            "Access remains owner-scoped and least-privilege.",
            "Unavailable isolation or authorization fails closed.",
        ],
        "api": [
            "Routes preserve authentication, same-origin, and CSRF requirements.",
            "Responses and error codes are bounded and documented.",
            "Cross-owner access does not disclose resource existence.",
        ],
        "worker": [
            "Queue transitions preserve lease ownership and fencing semantics.",
            "Retries, cancellation, and recovery remain bounded and observable.",
            "Handlers remain explicitly allowlisted and idempotent.",
        ],
        "pwa": [
            "Existing application routes and accessibility behavior remain intact.",
            "Client state handles loading, failure, and empty responses.",
            "Static checks and relevant UI tests pass.",
        ],
        "docs": [
            "Documentation matches implemented behavior and current limitations.",
            "Setup, safety boundaries, and verification steps are reproducible.",
        ],
        "integration": [
            "Existing components are reused rather than creating duplicate services.",
            "Dependency wiring remains optional or fails clearly when unavailable.",
            "Integration tests cover both configured and unavailable states.",
        ],
        "general": [
            "Inspect the existing architecture before proposing new components.",
            "Prefer the smallest compatible change and reuse existing modules.",
            "Add focused tests and document any remaining blocked capability.",
        ],
    }
    return {
        "schema_version": 2,
        "mode": "read_only_planning",
        "request": clean_request,
        "workstream": workstream,
        "objective": "Prepare a bounded, reviewable engineering change without performing writes.",
        "steps": steps,
        "acceptance_criteria": criteria_by_workstream[workstream],
        "execution_policy": {
            "max_patch_attempts": 0,
            "test_execution": "blocked_until_verified_sandbox",
            "repository_inspection": "not_available_in_current_worker",
            "owner_review": "required_before_any_change_application",
        },
        "safety": {
            "repository_write": False,
            "shell_execution": False,
            "network_access": False,
            "secret_access": False,
            "automatic_commit_or_push": False,
            "merge_or_deploy": False,
            "owner_approval_required_for_changes": True,
        },
        "limitations": [
            "This version creates a deterministic plan only; it does not inspect repository contents.",
            "Workstream routing uses a small explicit keyword map and is not model reasoning.",
            "Provider integration, patch generation, and sandboxed test execution are not enabled.",
        ],
    }


def build_persisted_development_plan_handler(
    manager: "DevelopmentMissionManager",
    store,
):
    """Create an explicitly injected Worker handler that persists plan checkpoints.

    This handler remains read-only: it does not construct a model provider,
    inspect a checkout, create patches, or execute code. It binds the queue
    task's owner to the matching DevelopmentTaskStore record before writing.
    """
    from .development_store import DevelopmentTaskStore

    if not isinstance(manager, DevelopmentMissionManager):
        raise TypeError("manager must be DevelopmentMissionManager")
    if not isinstance(store, DevelopmentTaskStore):
        raise TypeError("store must be DevelopmentTaskStore")

    def handle(payload: dict[str, Any], context: Any) -> dict[str, Any]:
        if not isinstance(payload, dict) or set(payload) != {"request"}:
            raise DevelopmentMissionError("invalid_development_mission_payload")
        task_id = getattr(context, "task_id", None)
        cancel_event = getattr(context, "cancel_event", None)
        if not isinstance(task_id, str) or cancel_event is None:
            raise DevelopmentMissionError("invalid_worker_context")
        if cancel_event.is_set():
            raise DevelopmentMissionError("mission_cancelled_before_planning")

        queued = manager.queue.get(task_id)
        if queued is None or queued.get("payload", {}).get("operation") != "development_plan":
            raise DevelopmentMissionError("development_queue_task_not_found")
        owner_id = queued.get("owner_id")
        if not isinstance(owner_id, str) or not owner_id:
            raise DevelopmentMissionError("development_queue_owner_missing")
        task, revision = store.get(task_id, owner_id)
        if task.project_id != queued.get("project_id") or task.request != payload["request"]:
            raise DevelopmentMissionError("development_store_queue_mismatch")
        plan = build_read_only_development_plan(payload)
        if cancel_event.is_set():
            raise DevelopmentMissionError("mission_cancelled_before_checkpoint")

        _, next_revision = store.record_progress(
            task_id, owner_id, revision,
            event="mission_checkpoint",
            payload={
                "phase": "read_only_plan_completed",
                "worker_attempt": int(getattr(context, "attempt", 0)),
                "fencing_token": int(getattr(context, "fencing_token", 0)),
                "workstream": plan["workstream"],
            },
        )
        return {
            **plan,
            "checkpoint_revision": next_revision,
            "execution": "not_run",
            "patch_generation": "not_run",
            "git_write": False,
            "merge": False,
            "deploy": False,
        }

    return handle


class PersistedDevelopmentPlanHandler:
    """Pickle-safe, read-only Worker handler with owner-scoped durable checkpoints."""

    def __init__(self, database_path: str):
        if not isinstance(database_path, str) or not database_path:
            raise ValueError("development database path is required")
        self.database_path = database_path

    def __call__(self, payload: dict[str, Any], context: Any) -> dict[str, Any]:
        from .development_store import DevelopmentTaskStore

        if not isinstance(payload, dict) or set(payload) != {"request"}:
            raise DevelopmentMissionError("invalid_development_mission_payload")
        task_id = getattr(context, "task_id", None)
        owner_id = getattr(context, "owner_id", None)
        project_id = getattr(context, "project_id", None)
        cancel_event = getattr(context, "cancel_event", None)
        attempt = getattr(context, "attempt", None)
        fencing_token = getattr(context, "fencing_token", None)
        if (
            not isinstance(task_id, str) or not isinstance(owner_id, str) or not owner_id
            or not isinstance(project_id, str) or not project_id
            or cancel_event is None
            or type(attempt) is not int or attempt < 1
            or type(fencing_token) is not int or fencing_token < 1
        ):
            raise DevelopmentMissionError("invalid_worker_context")
        if cancel_event.is_set():
            return {"status": "cancelled", "execution": "not_run"}

        store = DevelopmentTaskStore(self.database_path)
        task, revision = store.get(task_id, owner_id)
        if task.project_id != project_id or task.request != payload["request"]:
            raise DevelopmentMissionError("development_store_queue_mismatch")
        plan = build_read_only_development_plan(payload)
        if cancel_event.is_set():
            return {"status": "cancelled", "execution": "not_run"}

        _, next_revision = store.record_progress(
            task_id, owner_id, revision,
            event="mission_checkpoint",
            payload={
                "phase": "read_only_plan_completed",
                "worker_attempt": attempt,
                "fencing_token": fencing_token,
                "workstream": plan["workstream"],
            },
        )
        return {
            **plan,
            "checkpoint_revision": next_revision,
            "execution": "not_run",
            "patch_generation": "not_run",
            "git_write": False,
            "merge": False,
            "deploy": False,
        }


class DevelopmentMissionManager:
    """Owner/project-scoped mission API backed by NEEL's existing durable queue."""

    def __init__(
        self,
        queue: PersistentTaskQueue,
        *,
        clock: Callable[[], float] = time.time,
        max_attempts: int = 1,
        admission_window_seconds: int = 3600,
        max_missions_per_window: int = 20,
        max_active_missions: int = 5,
    ) -> None:
        if not isinstance(queue, PersistentTaskQueue):
            raise TypeError("DevelopmentMissionManager requires PersistentTaskQueue")
        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 3:
            raise ValueError("max_attempts must be between 1 and 3")
        for value, field in (
            (admission_window_seconds, "admission_window_seconds"),
            (max_missions_per_window, "max_missions_per_window"),
            (max_active_missions, "max_active_missions"),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{field} must be a positive integer")
        self.queue = queue
        self.clock = clock
        self.max_attempts = max_attempts
        self.admission_window_seconds = admission_window_seconds
        self.max_missions_per_window = max_missions_per_window
        self.max_active_missions = max_active_missions

    @staticmethod
    def _validate_scope(value: str, field: str) -> None:
        if not isinstance(value, str) or not _SAFE_SCOPE.fullmatch(value):
            raise DevelopmentMissionError(f"{field} has an invalid format")

    def submit(
        self,
        mission_id: str,
        *,
        owner_id: str,
        project_id: str,
        request: str,
    ) -> dict[str, Any]:
        if not isinstance(mission_id, str) or not _SAFE_ID.fullmatch(mission_id):
            raise DevelopmentMissionError("mission_id must be 8-128 safe characters")
        self._validate_scope(owner_id, "owner_id")
        self._validate_scope(project_id, "project_id")
        if not isinstance(request, str) or not request.strip() or len(request) > _MAX_REQUEST_CHARS:
            raise DevelopmentMissionError("request must contain 1-4000 characters")

        result = self.queue.enqueue_with_owner_limits(
            mission_id,
            {
                "operation": "development_plan",
                "payload": {"request": request.strip()},
            },
            now=int(self.clock()),
            max_attempts=self.max_attempts,
            owner_id=owner_id,
            project_id=project_id,
            window_seconds=self.admission_window_seconds,
            max_recent=self.max_missions_per_window,
            max_active=self.max_active_missions,
        )
        return {"mission_id": mission_id, **result}

    def get(self, mission_id: str, *, owner_id: str) -> dict[str, Any] | None:
        if not isinstance(owner_id, str) or not owner_id:
            raise DevelopmentMissionError("owner_id is required")
        task = self.queue.get_for_owner(mission_id, owner_id)
        if task is None or task.get("payload", {}).get("operation") != "development_plan":
            return None
        if task.get("error_code") == "cancelled":
            task["state"] = "cancelled"
        return task

    def list(self, *, owner_id: str, limit: int = 50) -> list[dict[str, Any]]:
        tasks = self.queue.list_for_owner(owner_id, limit=limit)
        missions = []
        for task in tasks:
            if task.get("payload", {}).get("operation") == "development_plan":
                if task.get("error_code") == "cancelled":
                    task["state"] = "cancelled"
                missions.append(task)
        return missions

    def cancel(self, mission_id: str, *, owner_id: str) -> bool:
        task = self.get(mission_id, owner_id=owner_id)
        if task is None or task["state"] not in {"queued", "running"}:
            return False
        return self.queue.cancel_for_owner(
            mission_id,
            owner_id,
            now=int(self.clock()),
        )
