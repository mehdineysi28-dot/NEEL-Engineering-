"""Allowlisted Worker runtime with lease heartbeats and cooperative cancellation."""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .worker_queue import PersistentTaskQueue, QueueConflict
from .sandbox import SandboxPolicyError, SandboxUnavailable


@dataclass(frozen=True)
class WorkerContext:
    task_id: str
    worker_id: str
    fencing_token: int
    attempt: int
    lease_until: int
    owner_id: str = ""
    project_id: str | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event, compare=False)


Handler = Callable[[dict[str, Any], WorkerContext], dict[str, Any]]


class WorkerRuntime:
    """Run allowlisted tasks; renew leases while handlers run and signal stale work."""

    def __init__(
        self,
        queue: PersistentTaskQueue,
        worker_id: str,
        handlers: dict[str, Handler],
        *,
        lease_seconds: int = 60,
        poll_interval: float = 0.5,
        heartbeat_interval_seconds: float | None = None,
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
        heartbeat = max(0.05, lease_seconds / 3) if heartbeat_interval_seconds is None else heartbeat_interval_seconds
        if (
            isinstance(heartbeat, bool) or not isinstance(heartbeat, (int, float))
            or not 0.01 <= heartbeat < lease_seconds
        ):
            raise ValueError("heartbeat interval must be positive and shorter than the lease")
        self.queue = queue
        self.worker_id = worker_id
        self.handlers = dict(handlers)
        self.lease_seconds = lease_seconds
        self.poll_interval = float(poll_interval)
        self.heartbeat_interval_seconds = float(heartbeat)

    def _cancelled_or_stale(self, task_id: str) -> dict[str, Any]:
        task = self.queue.get(task_id)
        if task is not None and task.get("error_code") == "cancelled":
            return {"task_id": task_id, "status": "cancelled"}
        return {"task_id": task_id, "status": "lease_lost"}

    def run_once(self, *, now: int | None = None, stop_event: Any | None = None) -> dict[str, Any] | None:
        if stop_event is not None and stop_event.is_set():
            return None
        deterministic_clock = now is not None
        claimed_at = int(time.time()) if now is None else now
        claim = self.queue.claim(
            self.worker_id, now=claimed_at, lease_seconds=self.lease_seconds
        )
        if claim is None:
            return None

        task_id = claim["task_id"]
        cancel_event = threading.Event()
        heartbeat_stop = threading.Event()
        heartbeat_lost = threading.Event()
        context = WorkerContext(
            task_id=task_id,
            worker_id=self.worker_id,
            fencing_token=claim["fencing_token"],
            attempt=claim["attempt"],
            lease_until=claim["lease_until"],
            owner_id=claim.get("owner_id", ""),
            project_id=claim.get("project_id"),
            cancel_event=cancel_event,
        )

        heartbeat_thread = None
        if not deterministic_clock:
            def maintain_lease() -> None:
                next_heartbeat = time.monotonic() + self.heartbeat_interval_seconds
                while not heartbeat_stop.is_set():
                    # Observe shutdown independently of lease renewal cadence.
                    wait_seconds = min(0.1, max(0.0, next_heartbeat - time.monotonic()))
                    if heartbeat_stop.wait(wait_seconds):
                        return
                    if stop_event is not None and stop_event.is_set():
                        cancel_event.set()
                        return
                    if time.monotonic() < next_heartbeat:
                        continue
                    try:
                        self.queue.heartbeat(
                            task_id, self.worker_id, claim["fencing_token"],
                            now=int(time.time()), lease_seconds=self.lease_seconds,
                        )
                        next_heartbeat = time.monotonic() + self.heartbeat_interval_seconds
                    except QueueConflict:
                        heartbeat_lost.set()
                        cancel_event.set()
                        return
                    except Exception:
                        # Fail closed: inability to renew means this worker must
                        # stop treating itself as the current owner.
                        heartbeat_lost.set()
                        cancel_event.set()
                        return

            heartbeat_thread = threading.Thread(
                target=maintain_lease,
                name=f"neel-heartbeat-{self.worker_id}",
                daemon=True,
            )
            heartbeat_thread.start()

        def stop_heartbeat() -> None:
            heartbeat_stop.set()
            if heartbeat_thread is not None:
                heartbeat_thread.join(timeout=max(1.0, self.heartbeat_interval_seconds * 2))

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
                stop_heartbeat()
                self.queue.fail(
                    task_id, self.worker_id, claim["fencing_token"],
                    "unsupported_operation",
                    now=(claimed_at if deterministic_clock else int(time.time())),
                    retryable=False,
                )
                return {"task_id": task_id, "status": "failed", "error": "unsupported_operation"}
            if (claimed_at if deterministic_clock else int(time.time())) >= claim["lease_until"]:
                raise QueueConflict("worker lease expired before handler start")
            result = handler(payload, context)
            stop_heartbeat()
            if heartbeat_lost.is_set():
                return self._cancelled_or_stale(task_id)
            if stop_event is not None and stop_event.is_set():
                try:
                    state = self.queue.fail(
                        task_id, self.worker_id, claim["fencing_token"],
                        "worker_shutdown", now=int(time.time()), retryable=True,
                    )
                except QueueConflict:
                    return self._cancelled_or_stale(task_id)
                return {"task_id": task_id, "status": state, "reason": "worker_shutdown"}
            if cancel_event.is_set():
                return self._cancelled_or_stale(task_id)
            if not isinstance(result, dict):
                raise ValueError("handler_result_must_be_object")
            self.queue.complete(
                task_id, self.worker_id, claim["fencing_token"],
                result, now=(claimed_at if deterministic_clock else int(time.time())),
            )
            return {"task_id": task_id, "status": "completed", "result": result}
        except QueueConflict:
            stop_heartbeat()
            return self._cancelled_or_stale(task_id)
        except (SandboxUnavailable, SandboxPolicyError):
            stop_heartbeat()
            if heartbeat_lost.is_set():
                return self._cancelled_or_stale(task_id)
            if stop_event is not None and stop_event.is_set():
                try:
                    state = self.queue.fail(
                        task_id, self.worker_id, claim["fencing_token"],
                        "worker_shutdown", now=int(time.time()), retryable=True,
                    )
                except QueueConflict:
                    return self._cancelled_or_stale(task_id)
                return {"task_id": task_id, "status": state, "reason": "worker_shutdown"}
            try:
                self.queue.fail(
                    task_id, self.worker_id, claim["fencing_token"],
                    "sandbox_unavailable",
                    now=(claimed_at if deterministic_clock else int(time.time())),
                    retryable=False,
                )
            except QueueConflict:
                return self._cancelled_or_stale(task_id)
            return {"task_id": task_id, "status": "failed", "error": "sandbox_unavailable"}
        except Exception:
            stop_heartbeat()
            if heartbeat_lost.is_set():
                return self._cancelled_or_stale(task_id)
            if stop_event is not None and stop_event.is_set():
                try:
                    state = self.queue.fail(
                        task_id, self.worker_id, claim["fencing_token"],
                        "worker_shutdown", now=int(time.time()), retryable=True,
                    )
                except QueueConflict:
                    return self._cancelled_or_stale(task_id)
                return {"task_id": task_id, "status": state, "reason": "worker_shutdown"}
            try:
                self.queue.fail(
                    task_id, self.worker_id, claim["fencing_token"],
                    "handler_failed",
                    now=(claimed_at if deterministic_clock else int(time.time())),
                    retryable=True,
                )
            except QueueConflict:
                return self._cancelled_or_stale(task_id)
            return {"task_id": task_id, "status": "failed", "error": "handler_failed"}
        finally:
            stop_heartbeat()

    def run_forever(self, stop_event: threading.Event) -> None:
        """Poll until stopped; signal active handlers and requeue still-owned work on shutdown."""
        while not stop_event.is_set():
            outcome = self.run_once(stop_event=stop_event)
            if outcome is None:
                stop_event.wait(self.poll_interval)
