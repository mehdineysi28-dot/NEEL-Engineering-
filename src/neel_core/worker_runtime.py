"""Allowlisted, synchronous Worker runtime for short, bounded tasks.

This runtime deliberately does not load handlers from user payloads, import
modules dynamically, execute shell commands, or run arbitrary code. Long-running
handlers need a separately designed heartbeat/cancellation supervisor.
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from .worker_queue import PersistentTaskQueue, QueueConflict


@dataclass(frozen=True)
class WorkerContext:
    task_id: str
    worker_id: str
    fencing_token: int
    attempt: int
    lease_until: int


Handler = Callable[[dict[str, Any], WorkerContext], dict[str, Any]]


class WorkerRuntime:
    """Run one allowlisted queue task at a time; stop between tasks gracefully."""

    def __init__(
        self,
        queue: PersistentTaskQueue,
        worker_id: str,
        handlers: dict[str, Handler],
        *,
        lease_seconds: int = 60,
        poll_interval: float = 0.5,
    ) -> None:
        queue._validate_id(worker_id, "worker_id")
        if not isinstance(handlers, dict) or not handlers:
            raise ValueError("at least one explicitly registered handler is required")
        for name, handler in handlers.items():
            if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", name):
                raise ValueError("handler names must be stable lowercase operation identifiers")
            if not callable(handler):
                raise ValueError("every registered handler must be callable")
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or not 5 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be between 5 and 3600")
        if isinstance(poll_interval, bool) or not isinstance(poll_interval, (int, float)) or not 0.05 <= poll_interval <= 30:
            raise ValueError("poll_interval must be between 0.05 and 30 seconds")
        self.queue = queue
        self.worker_id = worker_id
        self.handlers = dict(handlers)
        self.lease_seconds = lease_seconds
        self.poll_interval = float(poll_interval)

    def run_once(self, *, now: int | None = None) -> dict[str, Any] | None:
        claimed_at = int(time.time()) if now is None else now
        claim = self.queue.claim(
            self.worker_id, now=claimed_at, lease_seconds=self.lease_seconds
        )
        if claim is None:
            return None

        task_id = claim["task_id"]
        context = WorkerContext(
            task_id=task_id,
            worker_id=self.worker_id,
            fencing_token=claim["fencing_token"],
            attempt=claim["attempt"],
            lease_until=claim["lease_until"],
        )
        try:
            task_payload = claim["payload"]
            if not isinstance(task_payload, dict) or set(task_payload) != {"operation", "payload"}:
                raise ValueError("invalid_task_envelope")
            operation = task_payload["operation"]
            payload = task_payload["payload"]
            if not isinstance(operation, str) or not isinstance(payload, dict):
                raise ValueError("invalid_task_envelope")
            handler = self.handlers.get(operation)
            if handler is None:
                self.queue.fail(
                    task_id, self.worker_id, claim["fencing_token"],
                    "unsupported_operation", now=(claimed_at if now is not None else int(time.time())), retryable=False,
                )
                return {"task_id": task_id, "status": "failed", "error": "unsupported_operation"}
            if (claimed_at if now is not None else int(time.time())) >= claim["lease_until"]:
                raise QueueConflict("worker lease expired before handler start")
            result = handler(payload, context)
            if not isinstance(result, dict):
                raise ValueError("handler_result_must_be_object")
            self.queue.complete(
                task_id, self.worker_id, claim["fencing_token"],
                result, now=(claimed_at if now is not None else int(time.time())),
            )
            return {"task_id": task_id, "status": "completed", "result": result}
        except QueueConflict:
            # A stale worker must never overwrite a newer owner's state.
            return {"task_id": task_id, "status": "lease_lost"}
        except Exception:
            try:
                self.queue.fail(
                    task_id, self.worker_id, claim["fencing_token"],
                    "handler_failed", now=(claimed_at if now is not None else int(time.time())), retryable=True,
                )
            except QueueConflict:
                return {"task_id": task_id, "status": "lease_lost"}
            return {"task_id": task_id, "status": "failed", "error": "handler_failed"}

    def run_forever(self, stop_event: threading.Event) -> None:
        """Poll until asked to stop; current handler is allowed to finish."""
        while not stop_event.is_set():
            outcome = self.run_once()
            if outcome is None:
                stop_event.wait(self.poll_interval)
