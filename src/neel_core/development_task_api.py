"""Authenticated development mission API connected to NEEL's durable Worker queue."""
from __future__ import annotations

import re
from urllib.parse import parse_qs
from typing import Any

from .chat_api import NEELChatAPI
from .development_agent import DevelopmentMissionError, DevelopmentMissionManager
from .development_core import DevelopmentTask
from .development_store import (
    DevelopmentStoreError, DevelopmentTaskConflict,
    DevelopmentTaskNotFound, DevelopmentTaskStore,
)

BASE = "/api/v1/development/tasks"
ITEM = re.compile(r"^/api/v1/development/tasks/([A-Za-z0-9._:-]{1,128})$")
EVENTS = re.compile(r"^/api/v1/development/tasks/([A-Za-z0-9._:-]{1,128})/events$")
CANCEL = re.compile(r"^/api/v1/development/tasks/([A-Za-z0-9._:-]{1,128})/cancel$")
DECISION = re.compile(r"^/api/v1/development/tasks/([A-Za-z0-9._:-]{1,128})/decision$")


class NEELDevelopmentTaskAPI:
    """Session-authenticated mission intake/status API.

    The durable DevelopmentTaskStore remains the owner-scoped audit/domain
    record. When a mission manager is supplied, the same task ID is admitted
    to the existing PersistentTaskQueue; no second queue is created.
    """

    def __init__(
        self,
        chat_api: NEELChatAPI,
        store: DevelopmentTaskStore,
        mission_manager: DevelopmentMissionManager | None = None,
    ):
        if not isinstance(store, DevelopmentTaskStore):
            raise TypeError("store must be DevelopmentTaskStore")
        if mission_manager is not None and not isinstance(mission_manager, DevelopmentMissionManager):
            raise TypeError("mission_manager must be DevelopmentMissionManager")
        self.chat_api = chat_api
        self.store = store
        self.mission_manager = mission_manager

    @staticmethod
    def _respond(start_response, status: str, data: dict[str, Any]):
        return NEELChatAPI._respond(start_response, status, data)

    @staticmethod
    def _serialize(task: DevelopmentTask, revision: int):
        return {
            "task_id": task.task_id,
            "owner_id": task.owner_id,
            "project_id": task.project_id,
            "request": task.request,
            "stage": task.stage.value,
            "revision": revision,
            "artifacts": [
                {"kind": a.kind.value, "path": a.relative_path, "sha256": a.sha256,
                 "size_bytes": a.size_bytes}
                for a in task.artifacts
            ],
            "owner_decision_by": task.owner_decision_by,
            "owner_decision_note": task.owner_decision_note,
        }

    def _worker_status(self, task_id: str, owner: str):
        if self.mission_manager is None:
            return None
        task = self.mission_manager.get(task_id, owner_id=owner)
        if task is None:
            return None
        return {
            "state": task["state"],
            "attempts": task["attempts"],
            "max_attempts": task["max_attempts"],
            "error_code": task["error_code"],
            "result": task["result"],
            "lease_until": task["lease_until"],
        }

    @staticmethod
    def _query(environ):
        parsed = parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True, strict_parsing=True)
        if any(len(values) != 1 for values in parsed.values()):
            raise ValueError("duplicate query parameter")
        return {key: values[0] for key, values in parsed.items()}

    def __call__(self, environ, start_response):
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "/")
        item = ITEM.fullmatch(path)
        events = EVENTS.fullmatch(path)
        cancel = CANCEL.fullmatch(path)
        decision = DECISION.fullmatch(path)
        if path != BASE and item is None and events is None and cancel is None and decision is None:
            return self._respond(start_response, "404 Not Found", {"error": "not_found"})
        if method not in {"GET", "POST"}:
            return self._respond(start_response, "405 Method Not Allowed", {"error": "method_not_allowed"})
        if method == "POST" and environ.get("HTTP_ORIGIN") != self.chat_api.public_origin:
            return self._respond(start_response, "403 Forbidden", {"error": "origin_rejected"})
        token = self.chat_api._cookie(environ)
        session = self.chat_api.store.session(token) if token else None
        if not session:
            return self._respond(start_response, "401 Unauthorized", {"error": "authentication_required"})
        if method == "POST" and not self.chat_api._csrf_matches(session, environ.get("HTTP_X_CSRF_TOKEN", "")):
            return self._respond(start_response, "403 Forbidden", {"error": "csrf_rejected"})
        owner = self.chat_api.username

        try:
            if method == "POST" and path == BASE:
                data = self.chat_api._json_body(environ)
                if set(data) - {"task_id", "project_id", "request"}:
                    raise ValueError("unexpected fields")
                task_id = data.get("task_id")
                if not isinstance(task_id, str) or not re.fullmatch(
                    r"[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}", task_id
                ):
                    raise ValueError("invalid task id")
                task = DevelopmentTask.create(
                    task_id, owner, data.get("project_id", "general"), data.get("request")
                )
                stored, revision = self.store.create(
                    task, idempotency_key=environ.get("HTTP_IDEMPOTENCY_KEY")
                )
                worker = None
                if self.mission_manager is not None:
                    try:
                        admission = self.mission_manager.submit(
                            task_id, owner_id=owner, project_id=task.project_id,
                            request=task.request,
                        )
                    except (DevelopmentMissionError, ValueError):
                        self.store.fail(task_id, owner, revision, reason_code="queue_admission_failed")
                        return self._respond(
                            start_response, "503 Service Unavailable",
                            {"error": "development_queue_unavailable"},
                        )
                    if admission.get("reason"):
                        reason = admission["reason"]
                        self.store.fail(task_id, owner, revision, reason_code=reason)
                        status = "429 Too Many Requests" if reason == "rate_limited" else "503 Service Unavailable"
                        return self._respond(start_response, status, {"error": reason})
                    worker = self._worker_status(task_id, owner)
                return self._respond(
                    start_response, "202 Accepted" if self.mission_manager else "201 Created",
                    {
                        "task": self._serialize(stored, revision),
                        "worker": worker,
                        "capabilities": {
                            "code_execution": False, "patch_apply": False, "git_write": False,
                            "merge": False, "deploy": False,
                        },
                    },
                )

            if method == "GET" and path == BASE:
                params = self._query(environ)
                if set(params) - {"limit", "project_id"}:
                    raise ValueError("unexpected query")
                limit = int(params.get("limit", "50"))
                tasks = self.store.list_for_owner(
                    owner, project_id=params.get("project_id"), limit=limit
                )
                return self._respond(
                    start_response, "200 OK",
                    {"tasks": [
                        {
                            "task": self._serialize(task, revision),
                            "worker": self._worker_status(task.task_id, owner),
                        }
                        for task, revision in tasks
                    ]},
                )

            if method == "GET" and item:
                task, revision = self.store.get(item.group(1), owner)
                return self._respond(
                    start_response, "200 OK",
                    {
                        "task": self._serialize(task, revision),
                        "worker": self._worker_status(task.task_id, owner),
                    },
                )

            if method == "POST" and decision:
                data = self.chat_api._json_body(environ)
                if set(data) - {"approved", "note", "expected_revision"}:
                    raise ValueError("unexpected decision fields")
                approved = data.get("approved")
                note = data.get("note", "")
                expected_revision = data.get("expected_revision")
                if type(approved) is not bool:
                    raise ValueError("approved must be a boolean")
                if not isinstance(note, str) or len(note) > 1000:
                    raise ValueError("decision note must be at most 1000 characters")
                if type(expected_revision) is not int or expected_revision < 1:
                    raise ValueError("expected_revision must be a positive integer")
                updated, next_revision = self.store.decide(
                    decision.group(1), owner, expected_revision,
                    approved=approved, note=note,
                )
                return self._respond(
                    start_response, "200 OK",
                    {"task": self._serialize(updated, next_revision),
                     "capabilities": {
                         "code_execution": False, "patch_apply": False, "git_write": False,
                         "merge": False, "deploy": False,
                     }},
                )

            if method == "POST" and cancel:
                if self.mission_manager is None:
                    return self._respond(
                        start_response, "503 Service Unavailable",
                        {"error": "development_worker_unavailable"},
                    )
                task, revision = self.store.get(cancel.group(1), owner)
                cancelled = self.mission_manager.cancel(task.task_id, owner_id=owner)
                if not cancelled:
                    return self._respond(start_response, "409 Conflict", {"error": "task_not_cancellable"})
                updated, next_revision = self.store.record_queue_cancellation(
                    task.task_id, owner
                )
                return self._respond(
                    start_response, "200 OK",
                    {
                        "task": self._serialize(updated, next_revision),
                        "worker": self._worker_status(task.task_id, owner),
                    },
                )

            if method == "GET" and events:
                params = self._query(environ)
                if set(params) - {"after_sequence", "limit"}:
                    raise ValueError("unexpected query")
                result = self.store.events(
                    events.group(1), owner,
                    after_sequence=int(params.get("after_sequence", "0")),
                    limit=int(params.get("limit", "100")),
                )
                return self._respond(start_response, "200 OK", {"events": result})

        except DevelopmentTaskNotFound:
            return self._respond(start_response, "404 Not Found", {"error": "task_not_found"})
        except DevelopmentTaskConflict:
            return self._respond(start_response, "409 Conflict", {"error": "task_conflict"})
        except (ValueError, TypeError, KeyError, DevelopmentStoreError):
            return self._respond(start_response, "400 Bad Request", {"error": "invalid_development_task_request"})
        return self._respond(start_response, "404 Not Found", {"error": "not_found"})
