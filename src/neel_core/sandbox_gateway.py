"""Bearer-authenticated HTTPS gateway from Floot to the isolated Worker queue.

The gateway never executes code itself. It only enqueues the allowlisted
sandbox_python operation and waits for the existing Bubblewrap Worker result.
"""
from __future__ import annotations

import hmac
import json
import time
from typing import Any, Callable
from uuid import uuid4

from .worker_queue import PersistentTaskQueue, QueueConflict

MAX_REQUEST_BYTES = 40 * 1024
MAX_SOURCE_BYTES = 32 * 1024
SANDBOX_OWNER_ID = "floot-sandbox-gateway"


class NEELSandboxGateway:
    def __init__(
        self,
        queue: PersistentTaskQueue,
        token: str | None,
        *,
        clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        wait_seconds: float = 22.0,
        poll_interval: float = 0.2,
    ) -> None:
        if not isinstance(wait_seconds, (int, float)) or not 1 <= wait_seconds <= 30:
            raise ValueError("wait_seconds must be between 1 and 30")
        if not isinstance(poll_interval, (int, float)) or not 0.01 <= poll_interval <= 2:
            raise ValueError("poll_interval must be between 0.01 and 2")
        self.queue = queue
        self.token = token if isinstance(token, str) and len(token.encode("utf-8")) >= 32 else None
        self.clock = clock
        self.monotonic = monotonic
        self.sleep = sleep
        self.wait_seconds = float(wait_seconds)
        self.poll_interval = float(poll_interval)

    @staticmethod
    def _respond(start_response, status: str, payload: dict[str, Any]):
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        start_response(status, [
            ("Content-Type", "application/json; charset=utf-8"),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
        ])
        return [body]

    def _authorized(self, environ: dict[str, Any]) -> bool:
        if self.token is None:
            return False
        supplied = environ.get("HTTP_AUTHORIZATION", "")
        prefix = "Bearer "
        if not isinstance(supplied, str) or not supplied.startswith(prefix):
            return False
        candidate = supplied[len(prefix):]
        return hmac.compare_digest(candidate.encode("utf-8"), self.token.encode("utf-8"))

    def __call__(self, environ, start_response):
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "")
        if path not in {"/api/v1/sandbox/health", "/api/v1/sandbox/execute"}:
            return self._respond(start_response, "404 Not Found", {"error": "not_found"})
        if method not in ({"GET"} if path.endswith("/health") else {"POST"}):
            return self._respond(start_response, "405 Method Not Allowed", {"error": "method_not_allowed"})
        if not self._authorized(environ):
            return self._respond(start_response, "401 Unauthorized", {"error": "authentication_required"})

        if path.endswith("/health"):
            try:
                self.queue.list_for_owner(SANDBOX_OWNER_ID, limit=1)
            except Exception:
                return self._respond(start_response, "503 Service Unavailable", {"status": "unavailable"})
            return self._respond(start_response, "200 OK", {
                "status": "ok",
                "service": "neel-sandbox-gateway",
                "execution": "bubblewrap-worker-queue",
                "worker_liveness": "verified_on_execution",
                "limits": {"max_source_bytes": MAX_SOURCE_BYTES, "timeout_seconds": 15},
            })

        try:
            raw_length = environ.get("CONTENT_LENGTH", "")
            if raw_length:
                length = int(raw_length)
                if length < 0 or length > MAX_REQUEST_BYTES:
                    return self._respond(start_response, "413 Payload Too Large", {"error": "request_too_large"})
            else:
                length = MAX_REQUEST_BYTES + 1
            raw_body = environ["wsgi.input"].read(min(length, MAX_REQUEST_BYTES + 1))
            if len(raw_body) > MAX_REQUEST_BYTES:
                return self._respond(start_response, "413 Payload Too Large", {"error": "request_too_large"})
            payload = json.loads(raw_body.decode("utf-8"))
            if not isinstance(payload, dict) or set(payload) != {"source"}:
                raise ValueError("invalid_payload")
            source = payload["source"]
            if not isinstance(source, str) or not source.strip() or "\x00" in source:
                raise ValueError("invalid_source")
            source_bytes = source.encode("utf-8")
            if len(source_bytes) > MAX_SOURCE_BYTES:
                return self._respond(start_response, "413 Payload Too Large", {"error": "source_too_large"})
        except (ValueError, TypeError, KeyError, UnicodeDecodeError, json.JSONDecodeError):
            return self._respond(start_response, "400 Bad Request", {"error": "invalid_request"})

        now = int(self.clock())
        task_id = uuid4().hex
        started = self.monotonic()
        try:
            admission = self.queue.enqueue_with_owner_limits(
                task_id,
                {"operation": "sandbox_python", "payload": {"code": source}},
                now=now,
                owner_id=SANDBOX_OWNER_ID,
                window_seconds=60,
                max_recent=10,
                max_active=2,
                max_attempts=1,
            )
        except Exception:
            return self._respond(start_response, "503 Service Unavailable", {"error": "queue_unavailable"})
        if not admission.get("created"):
            reason = admission.get("reason")
            if reason == "rate_limited":
                return self._respond(start_response, "429 Too Many Requests", {"error": "sandbox_rate_limited"})
            if reason == "capacity_reached":
                return self._respond(start_response, "429 Too Many Requests", {"error": "sandbox_capacity_reached"})
            return self._respond(start_response, "503 Service Unavailable", {"error": "queue_unavailable"})

        deadline = started + self.wait_seconds
        while self.monotonic() < deadline:
            task = self.queue.get_for_owner(task_id, SANDBOX_OWNER_ID)
            if task is None:
                return self._respond(start_response, "503 Service Unavailable", {"error": "task_unavailable"})
            if task["state"] == "completed":
                result = task.get("result") or {}
                stdout = result.get("stdout", "") if isinstance(result.get("stdout"), str) else ""
                stderr = result.get("stderr", "") if isinstance(result.get("stderr"), str) else ""
                timed_out = result.get("timed_out") is True
                exit_code = result.get("exit_code")
                return self._respond(start_response, "200 OK", {
                    "ok": exit_code == 0 and not timed_out,
                    "stdout": stdout[:65536],
                    "stderr": stderr[:65536],
                    "elapsedSeconds": round(max(0.0, self.monotonic() - started), 3),
                    "timedOut": timed_out,
                    "outputTruncated": result.get("output_truncated") is True,
                    "sha256": __import__("hashlib").sha256(source_bytes).hexdigest(),
                    "execution": result.get("execution", "unknown"),
                    "engineeringReviewRequired": True,
                })
            if task["state"] == "failed":
                error_code = task.get("error_code") or "execution_failed"
                if error_code == "unsupported_operation":
                    return self._respond(start_response, "503 Service Unavailable", {"error": "sandbox_disabled"})
                status = "503 Service Unavailable" if error_code == "sandbox_unavailable" else "500 Internal Server Error"
                return self._respond(start_response, status, {"error": error_code})
            self.sleep(self.poll_interval)

        try:
            self.queue.cancel_for_owner(task_id, SANDBOX_OWNER_ID, now=int(self.clock()))
        except Exception:
            pass
        return self._respond(start_response, "504 Gateway Timeout", {"error": "execution_timeout"})
