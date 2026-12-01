"""Lease-based NEEL task worker. Executes only explicitly registered operations."""
from __future__ import annotations

import os
import signal
import threading
import time
from typing import Any, Callable

from .audit import JsonlAuditLog
from .engine import RetryableTaskError, TaskEngine
from .models import RiskLevel, Task, TaskStatus
from .security import classify_risk
from .task_queue import TaskQueue


Handler = Callable[[Task], Any]


def safe_operation_handlers() -> dict[str, Handler]:
    """Small allow-list of deterministic, local operations; no shell or network."""
    def calculate(task: Task) -> dict[str, float | int]:
        p = task.payload
        if set(p) != {"action", "a", "b"}:
            raise ValueError("calculate payload must contain only action, a and b")
        action, a, b = p["action"], p["a"], p["b"]
        if action not in {"add", "subtract", "multiply", "divide"}:
            raise ValueError("unsupported calculation action")
        if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
            raise ValueError("a and b must be numeric")
        import math
        if not math.isfinite(float(a)) or not math.isfinite(float(b)) or abs(a) > 1e100 or abs(b) > 1e100:
            raise ValueError("numeric inputs must be finite and within range")
        if action == "divide" and b == 0:
            raise ValueError("division by zero")
        result = {"add": lambda: a + b, "subtract": lambda: a - b,
                  "multiply": lambda: a * b, "divide": lambda: a / b}[action]()
        if not math.isfinite(float(result)):
            raise ValueError("calculation result must be finite")
        return {"result": result}

    def analyze_text(task: Task) -> dict[str, int]:
        if set(task.payload) != {"text"}:
            raise ValueError("analyze_text payload must contain only text")
        value = task.payload["text"]
        if not isinstance(value, str) or len(value) > 20000:
            raise ValueError("text must be a string up to 20000 characters")
        return {"characters": len(value), "words": len(value.split())}

    return {"calculate": calculate, "analyze_text": analyze_text}


class TaskWorker:
    """Claims one queued task, routes it through TaskEngine, and records its outcome."""

    def __init__(
        self, queue: TaskQueue, engine: TaskEngine, audit: JsonlAuditLog,
        worker_id: str, handlers: dict[str, Handler] | None = None,
        *, lease_seconds: int = 60, max_attempts: int = 3,
        retry_base_seconds: int = 5, retry_max_seconds: int = 300,
    ) -> None:
        if not isinstance(worker_id, str) or not worker_id.strip() or len(worker_id) > 128:
            raise ValueError("worker_id must be a non-empty string up to 128 characters")
        self.queue, self.engine, self.audit = queue, engine, audit
        self.worker_id = worker_id
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or not 1 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be an integer from 1 to 3600")
        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 10:
            raise ValueError("max_attempts must be an integer from 1 to 10")
        if isinstance(retry_base_seconds, bool) or not isinstance(retry_base_seconds, int) or not 1 <= retry_base_seconds <= 3600:
            raise ValueError("retry_base_seconds must be an integer from 1 to 3600")
        if isinstance(retry_max_seconds, bool) or not isinstance(retry_max_seconds, int) or not retry_base_seconds <= retry_max_seconds <= 3600:
            raise ValueError("retry_max_seconds must be between retry_base_seconds and 3600")
        self.handlers = dict(handlers if handlers is not None else safe_operation_handlers())
        self.lease_seconds = lease_seconds
        self.max_attempts = max_attempts
        self.retry_base_seconds = retry_base_seconds
        self.retry_max_seconds = retry_max_seconds

    def _run_with_heartbeat(self, task: Task, handler: Handler):
        stop = threading.Event()
        lease_lost = threading.Event()
        interval = max(0.05, self.lease_seconds / 3)

        def heartbeat():
            while not stop.wait(interval):
                try:
                    self.queue.renew_lease(task.task_id, self.worker_id, lease_seconds=self.lease_seconds)
                except Exception:
                    lease_lost.set()
                    return
                try:
                    self.audit.record("worker_lease_renewed", task_id=task.task_id,
                                      worker_id=self.worker_id, lease_seconds=self.lease_seconds)
                except Exception:
                    pass

        thread = threading.Thread(target=heartbeat, name="neel-lease-heartbeat", daemon=True)
        thread.start()
        try:
            risk = classify_risk(task)
            approval = None
            if risk != RiskLevel.SAFE:
                approval = self.queue.take_approval(task.task_id, self.worker_id)
                if approval is None:
                    self.queue.finish(
                        task.task_id, self.worker_id,
                        error="owner approval is unavailable; owner must approve again",
                    )
                    self.audit.record(
                        "worker_owner_approval_missing", task_id=task.task_id,
                        worker_id=self.worker_id,
                    )
                    return True
            result = self.engine.execute(task, handler, approval=approval)
        finally:
            stop.set()
            thread.join(timeout=max(1.0, interval * 2))
        if thread.is_alive() or lease_lost.is_set():
            raise RuntimeError("Worker lease was lost while task was executing")
        return result

    def run_once(self) -> bool:
        item = self.queue.claim(self.worker_id, lease_seconds=self.lease_seconds, max_attempts=self.max_attempts)
        if item is None:
            return False
        task = item.task
        self.audit.record("worker_task_claimed", task_id=task.task_id,
                          worker_id=self.worker_id, attempt=item.attempts)
        handler = self.handlers.get(task.operation)
        if handler is None:
            message = "operation is not registered for worker execution"
            self.queue.finish(task.task_id, self.worker_id, error=message)
            self.audit.record("worker_task_rejected", task_id=task.task_id,
                              worker_id=self.worker_id, reason=message)
            return True
        try:
            result = self._run_with_heartbeat(task, handler)
        except RetryableTaskError as exc:
            if classify_risk(task) != RiskLevel.SAFE:
                self.queue.finish(task.task_id, self.worker_id, error="owner approval was consumed; owner must approve again before retry")
                self.audit.record("worker_sensitive_retry_blocked", task_id=task.task_id,
                                  worker_id=self.worker_id, reason=str(exc))
                return True
            delay = min(self.retry_base_seconds * (2 ** max(0, item.attempts - 1)), self.retry_max_seconds)
            retried = self.queue.retry(task.task_id, self.worker_id, error=str(exc),
                                       max_attempts=self.max_attempts, delay_seconds=delay)
            event = "worker_task_failed" if retried.status == "failed" else "worker_task_retry_scheduled"
            self.audit.record(event, task_id=task.task_id, worker_id=self.worker_id,
                              attempt=item.attempts, reason=str(exc), status=retried.status,
                              delay_seconds=(None if retried.status == "failed" else delay))
            return True
        except RuntimeError as exc:
            self.audit.record("worker_lease_lost", task_id=task.task_id,
                              worker_id=self.worker_id, reason=str(exc))
            return True
        if result.status == TaskStatus.SUCCEEDED:
            self.queue.finish(task.task_id, self.worker_id, result=result.output)
            self.audit.record("worker_task_completed", task_id=task.task_id,
                              worker_id=self.worker_id, status=result.status.value)
        else:
            message = result.error or result.status.value
            self.queue.finish(task.task_id, self.worker_id, error=message)
            self.audit.record("worker_task_failed", task_id=task.task_id,
                              worker_id=self.worker_id, status=result.status.value,
                              reason=message)
        return True

    def run_forever(self, *, idle_seconds: float = 1.0) -> None:
        if not 0.05 <= idle_seconds <= 60:
            raise ValueError("idle_seconds must be between 0.05 and 60")
        stopping = False
        def stop(_signum, _frame):
            nonlocal stopping
            stopping = True
        previous = {}
        for sig in (signal.SIGINT, signal.SIGTERM):
            previous[sig] = signal.signal(sig, stop)
        consecutive_failures = 0
        try:
            while not stopping:
                try:
                    did_work = self.run_once()
                    consecutive_failures = 0
                    if not did_work:
                        time.sleep(idle_seconds)
                except Exception as exc:
                    consecutive_failures = min(consecutive_failures + 1, 8)
                    try:
                        self.audit.record(
                            "worker_loop_error", worker_id=self.worker_id,
                            error_type=type(exc).__name__,
                            consecutive_failures=consecutive_failures,
                        )
                    except Exception:
                        pass
                    delay = min(idle_seconds * (2 ** (consecutive_failures - 1)), 30.0)
                    time.sleep(delay)
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)


def main() -> None:
    """Run the configured worker process; secrets remain environment-only."""
    from .app import build_bridge_from_environment
    app = build_bridge_from_environment()
    worker = getattr(app, "task_worker", None)
    if worker is None:
        raise RuntimeError("Task worker was not configured by the application factory")
    worker.run_forever(idle_seconds=float(os.environ.get("NEEL_WORKER_IDLE_SECONDS", "1")))


if __name__ == "__main__":
    main()
