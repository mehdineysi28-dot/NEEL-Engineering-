"""Owner-authenticated task submission/status API backed by the durable Worker queue."""
from __future__ import annotations

import os
import re
import time
from typing import Any, Callable
from uuid import uuid4

from .chat_api import NEELChatAPI
from .development_agent import DevelopmentMissionError, DevelopmentMissionManager
from .worker_queue import PersistentTaskQueue, QueueConflict


_TASK_PATH = re.compile(r"^/api/v1/tasks/([A-Za-z0-9._:-]{8,128})$")
_CANCEL_PATH = re.compile(r"^/api/v1/tasks/([A-Za-z0-9._:-]{8,128})/cancel$")
_TASK_ID = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")


class NEELTaskAPI:
    """Expose only safe, allowlisted queued operations to an authenticated owner.

    Browser clients use the same-origin session and CSRF controls as Chat API.
    No Bridge HMAC secret or provider credential is sent to the browser.
    """

    def __init__(
        self,
        chat_api: NEELChatAPI,
        queue: PersistentTaskQueue,
        *,
        clock: Callable[[], float] = time.time,
        enable_sandbox_python: bool | None = None,
    ) -> None:
        self.chat_api = chat_api
        self.queue = queue
        self.development_missions = DevelopmentMissionManager(queue, clock=clock)
        self.clock = clock
        self.enable_sandbox_python = (
            os.environ.get("NEEL_ENABLE_SANDBOX_PYTHON", "0").strip() == "1"
            if enable_sandbox_python is None else bool(enable_sandbox_python)
        )

    @staticmethod
    def _respond(start_response, status: str, data: dict[str, Any]):
        return NEELChatAPI._respond(start_response, status, data)

    def __call__(self, environ, start_response):
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "/")
        status_match = _TASK_PATH.fullmatch(path)
        cancel_match = _CANCEL_PATH.fullmatch(path)
        if path != "/api/v1/tasks" and status_match is None and cancel_match is None:
            return self._respond(start_response, "404 Not Found", {"error": "not_found"})

        if method not in {"GET", "POST"}:
            return self._respond(start_response, "405 Method Not Allowed", {"error": "method_not_allowed"})
        if method == "POST" and environ.get("HTTP_ORIGIN") != self.chat_api.public_origin:
            return self._respond(start_response, "403 Forbidden", {"error": "origin_rejected"})

        token = self.chat_api._cookie(environ)
        session = self.chat_api.store.session(token) if token else None
        if not session:
            return self._respond(start_response, "401 Unauthorized", {"error": "authentication_required"})

        if method == "POST":
            supplied = environ.get("HTTP_X_CSRF_TOKEN", "")
            if not self.chat_api._csrf_matches(session, supplied):
                return self._respond(start_response, "403 Forbidden", {"error": "csrf_rejected"})

        if method == "GET" and path == "/api/v1/tasks":
            tasks = self.queue.list_for_owner(self.chat_api.username, limit=100)
            return self._respond(start_response, "200 OK", {
                "tasks": [
                    {
                        "task_id": task["task_id"],
                        "status": "cancelled" if task["state"] == "failed" and task["error_code"] == "cancelled" else task["state"],
                        "operation": task["payload"].get("operation"),
                        "payload": task["payload"].get("payload"),
                        "attempts": task["attempts"],
                        "error": task["error_code"],
                        "result": task["result"],
                        "project_id": task["project_id"],
                        "created_at": task["created_at"],
                    }
                    for task in tasks
                ]
            })

        if method == "POST" and path == "/api/v1/tasks":
            try:
                data = self.chat_api._json_body(environ)
                if set(data) - {"task_id", "operation", "payload", "project_id"}:
                    raise ValueError("unexpected task fields")
                task_id = data.get("task_id") or uuid4().hex
                operation = data.get("operation")
                payload = data.get("payload")
                project_id = data.get("project_id")
                if not isinstance(task_id, str) or not _TASK_ID.fullmatch(task_id):
                    raise ValueError("invalid task id")
                if operation not in {"calculate", "analyze_text", "concrete_volume", "sandbox_python", "development_plan"} or not isinstance(payload, dict):
                    raise ValueError("unsupported operation or invalid payload")
                if operation == "sandbox_python" and not self.enable_sandbox_python:
                    raise ValueError("sandbox Python execution is disabled")
                if operation == "concrete_volume":
                    from .engineering_calculations import validate_rectangular_concrete_volume
                    validate_rectangular_concrete_volume(payload)
                elif operation == "calculate":
                    if set(payload) != {"action", "a", "b"}:
                        raise ValueError("invalid calculation payload")
                    if payload["action"] not in {"add", "subtract", "multiply", "divide"}:
                        raise ValueError("invalid calculation action")
                    for key in ("a", "b"):
                        value = payload[key]
                        if isinstance(value, bool) or not isinstance(value, (int, float)):
                            raise ValueError("calculation values must be numeric")
                elif operation == "analyze_text":
                    if set(payload) != {"text"} or not isinstance(payload["text"], str) or len(payload["text"]) > 20000:
                        raise ValueError("invalid text-analysis payload")
                elif operation == "development_plan":
                    request = payload.get("request")
                    if set(payload) != {"request"} or not isinstance(request, str) or not request.strip() or len(request) > 4000:
                        raise ValueError("invalid development mission request")
                elif operation == "sandbox_python":
                    code = payload.get("code")
                    if set(payload) != {"code"} or not isinstance(code, str) or not code.strip() or len(code.encode("utf-8")) > 32768 or "\x00" in code:
                        raise ValueError("invalid sandbox Python payload")

                if project_id is not None:
                    if (
                        not isinstance(project_id, str)
                        or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}", project_id)
                        or self.chat_api.project_memory is None
                        or not self.chat_api.project_memory.project_exists(self.chat_api.username, project_id)
                    ):
                        return self._respond(start_response, "404 Not Found", {"error": "project_not_found"})

                owner_rate_key = self.chat_api.store.digest(self.chat_api.username)
                if not self.chat_api.store.claim_chat_attempt(owner_rate_key):
                    return self._respond(start_response, "429 Too Many Requests", {"error": "task_rate_limited"})

                if operation == "development_plan":
                    result = self.development_missions.submit(
                        task_id,
                        owner_id=self.chat_api.username,
                        project_id=project_id or "general",
                        request=payload["request"],
                    )
                else:
                    result = self.queue.enqueue(
                        task_id,
                        {"operation": operation, "payload": payload},
                        now=int(self.clock()),
                        owner_id=self.chat_api.username,
                        project_id=project_id,
                    )
                return self._respond(start_response, "202 Accepted", {
                    "task_id": task_id,
                    "status": result["state"],
                    "created": result["created"],
                    "attempts": result["attempts"],
                })
            except QueueConflict:
                return self._respond(start_response, "409 Conflict", {"error": "task_id_conflict"})
            except (ValueError, TypeError, KeyError, DevelopmentMissionError):
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_task_request"})

        if method == "GET" and status_match:
            task = self.queue.get_for_owner(status_match.group(1), self.chat_api.username)
            if task is None:
                return self._respond(start_response, "404 Not Found", {"error": "task_not_found"})
            return self._respond(start_response, "200 OK", {
                "task_id": task["task_id"],
                "status": "cancelled" if task["state"] == "failed" and task["error_code"] == "cancelled" else task["state"],
                "attempts": task["attempts"],
                "error": task["error_code"],
                "result": task["result"],
                "project_id": task["project_id"],
            })

        if method == "POST" and cancel_match:
            cancelled = self.queue.cancel_for_owner(
                cancel_match.group(1), self.chat_api.username, now=int(self.clock())
            )
            if not cancelled:
                task = self.queue.get_for_owner(cancel_match.group(1), self.chat_api.username)
                if task is None:
                    return self._respond(start_response, "404 Not Found", {"error": "task_not_found"})
                return self._respond(start_response, "409 Conflict", {"error": "task_not_cancellable"})
            return self._respond(start_response, "200 OK", {"task_id": cancel_match.group(1), "status": "cancelled"})

        return self._respond(start_response, "404 Not Found", {"error": "not_found"})
