"""Authenticated WSGI bridge for a deliberately small, safe task surface.

This is an integration MVP. Deploy only behind TLS and a private network boundary.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import hmac
import json
import math
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Callable
from wsgiref.util import setup_testing_defaults

from .audit import JsonlAuditLog
from .engine import TaskEngine
from .models import Task, TaskStatus
from .orchestrator import TaskOrchestrator
from .task_queue import TaskQueue


MAX_BODY_BYTES = 64 * 1024
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
NONCE_RE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")


class BridgeAuthError(PermissionError):
    pass


class BridgeConflict(RuntimeError):
    pass


class BridgeRateLimitError(RuntimeError):
    pass


class BridgeStore:
    """SQLite-backed nonce and idempotency store with transactional claims."""

    def __init__(self, path: str | Path, *, rate_limit_per_minute: int = 60) -> None:
        if isinstance(rate_limit_per_minute, bool) or not isinstance(rate_limit_per_minute, int) or rate_limit_per_minute < 1:
            raise ValueError("rate_limit_per_minute must be a positive integer")
        self.rate_limit_per_minute = rate_limit_per_minute
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS used_nonces (
                nonce TEXT PRIMARY KEY, expires_at INTEGER NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS requests (
                request_id TEXT PRIMARY KEY, body_hash TEXT NOT NULL,
                state TEXT NOT NULL, response_json TEXT,
                created_at INTEGER NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS request_rate_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_request_rate_client_time ON request_rate_events(client_id, created_at)")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    def claim(self, request_id: str, body_hash: str, nonce: str, now: int, client_id: str) -> dict[str, Any]:
        # Idempotency keys are scoped to the authenticated client.
        storage_id = hashlib.sha256((client_id + "\0" + request_id).encode("utf-8")).hexdigest()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM used_nonces WHERE expires_at < ?", (now,))
            db.execute("DELETE FROM request_rate_events WHERE created_at < ?", (now - 60,))
            recent = db.execute(
                "SELECT COUNT(*) AS count FROM request_rate_events WHERE client_id=? AND created_at > ?",
                (client_id, now - 60),
            ).fetchone()["count"]
            if recent >= self.rate_limit_per_minute:
                db.rollback()
                raise BridgeRateLimitError("client request rate limit exceeded")
            db.execute(
                "INSERT INTO request_rate_events(client_id, created_at) VALUES(?, ?)",
                (client_id, now),
            )
            try:
                # Consume every authenticated nonce, including idempotent retries.
                db.execute(
                    "INSERT INTO used_nonces(nonce, expires_at) VALUES(?, ?)",
                    (nonce, now + 300),
                )
            except sqlite3.IntegrityError as exc:
                db.rollback()
                raise BridgeAuthError("nonce has already been used") from exc
            row = db.execute(
                "SELECT body_hash, state, response_json FROM requests WHERE request_id=?",
                (storage_id,),
            ).fetchone()
            if row:
                if row["body_hash"] != body_hash:
                    db.rollback()
                    raise BridgeConflict("request_id was already used with a different body")
                if row["state"] == "completed":
                    db.commit()
                    return {"replay": True, "response": json.loads(row["response_json"])}
                db.rollback()
                raise BridgeConflict("request is already being processed")
            db.execute(
                "INSERT INTO requests(request_id, body_hash, state, created_at) VALUES(?, ?, 'pending', ?)",
                (storage_id, body_hash, now),
            )
            db.commit()
            return {"replay": False}

    def authorize_read(self, nonce: str, now: int, client_id: str) -> None:
        """Consume a one-time nonce and enforce the same per-client read rate limit."""
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM used_nonces WHERE expires_at < ?", (now,))
            db.execute("DELETE FROM request_rate_events WHERE created_at < ?", (now - 60,))
            recent = db.execute(
                "SELECT COUNT(*) AS count FROM request_rate_events WHERE client_id=? AND created_at > ?",
                (client_id, now - 60),
            ).fetchone()["count"]
            if recent >= self.rate_limit_per_minute:
                db.rollback()
                raise BridgeRateLimitError("client request rate limit exceeded")
            db.execute("INSERT INTO request_rate_events(client_id, created_at) VALUES(?, ?)", (client_id, now))
            try:
                db.execute("INSERT INTO used_nonces(nonce, expires_at) VALUES(?, ?)", (nonce, now + 300))
            except sqlite3.IntegrityError as exc:
                db.rollback()
                raise BridgeAuthError("nonce has already been used") from exc
            db.commit()

    def complete(self, request_id: str, response: dict[str, Any], client_id: str) -> None:
        storage_id = hashlib.sha256((client_id + "\0" + request_id).encode("utf-8")).hexdigest()
        with closing(self._connect()) as db:
            cursor = db.execute(
                "UPDATE requests SET state='completed', response_json=? WHERE request_id=? AND state='pending'",
                (json.dumps(response, ensure_ascii=False, separators=(",", ":")), storage_id),
            )
            if cursor.rowcount != 1:
                raise BridgeConflict("request is not pending or was already completed")


def canonical_request(method: str, path: str, timestamp: str, nonce: str, body: bytes, key_id: str) -> bytes:
    body_hash = hashlib.sha256(body).hexdigest()
    return "\n".join([key_id, method.upper(), path, timestamp, nonce, body_hash]).encode("utf-8")


def sign_request(secret: bytes, method: str, path: str, timestamp: str, nonce: str, body: bytes, key_id: str) -> str:
    return hmac.new(
        secret, canonical_request(method, path, timestamp, nonce, body, key_id), hashlib.sha256
    ).hexdigest()


class NEELBridge:
    """Small WSGI app; client_keys maps key IDs to >=32-byte shared secrets."""

    def __init__(
        self, engine: TaskEngine, store: BridgeStore, audit: JsonlAuditLog,
        client_keys: dict[str, bytes], *, clock: Callable[[], float] = time.time,
        task_queue: TaskQueue | None = None,
    ) -> None:
        if not client_keys or any(
            not isinstance(key_id, str) or not key_id.strip() or len(key_id) > 128
            or not isinstance(secret, bytes) or len(secret) < 32
            for key_id, secret in client_keys.items()
        ):
            raise ValueError("Client keys require non-empty IDs (max 128 chars) and secrets of 32+ bytes")
        self.engine, self.store, self.audit = engine, store, audit
        self.orchestrator = TaskOrchestrator()
        self.task_queue = task_queue
        self.client_keys, self.clock = dict(client_keys), clock

    @classmethod
    def from_environment(cls, engine: TaskEngine, store: BridgeStore, audit: JsonlAuditLog, *, task_queue: TaskQueue | None = None):
        raw = os.environ.get("NEEL_BRIDGE_CLIENT_KEYS", "")
        if not raw:
            raise RuntimeError("NEEL_BRIDGE_CLIENT_KEYS is not configured")
        try:
            values = json.loads(raw)
            keys = {str(k): bytes.fromhex(v) for k, v in values.items()}
        except (ValueError, TypeError, AttributeError) as exc:
            raise RuntimeError("NEEL_BRIDGE_CLIENT_KEYS must be a JSON object of hex secrets") from exc
        return cls(engine, store, audit, keys, task_queue=task_queue)

    def _authenticate(self, environ: dict[str, Any], path: str, body: bytes) -> tuple[str, str, str]:
        key_id = environ.get("HTTP_X_NEEL_KEY_ID", "")
        timestamp = environ.get("HTTP_X_NEEL_TIMESTAMP", "")
        nonce = environ.get("HTTP_X_NEEL_NONCE", "")
        signature = environ.get("HTTP_X_NEEL_SIGNATURE", "")
        secret = self.client_keys.get(key_id)
        if secret is None or not timestamp.isdigit() or not NONCE_RE.fullmatch(nonce):
            raise BridgeAuthError("missing or invalid authentication headers")
        now = int(self.clock())
        sent = int(timestamp)
        if abs(now - sent) > 60:
            raise BridgeAuthError("request timestamp is outside the allowed window")
        expected = sign_request(secret, environ.get("REQUEST_METHOD", "GET"), path, timestamp, nonce, body, key_id)
        if not hmac.compare_digest(expected, signature):
            raise BridgeAuthError("invalid request signature")
        return key_id, timestamp, nonce

    @staticmethod
    def _execute_task(engine: TaskEngine, data: dict[str, Any]) -> dict[str, Any]:
        if set(data) - {"request_id", "task"}:
            raise ValueError("unknown top-level request fields")
        task_data = data.get("task")
        if not isinstance(task_data, dict) or set(task_data) - {"title", "operation", "payload"}:
            raise ValueError("task must contain only title, operation and payload")
        title, operation, payload = task_data.get("title"), task_data.get("operation"), task_data.get("payload", {})
        if not isinstance(title, str) or not isinstance(operation, str) or not isinstance(payload, dict):
            raise ValueError("invalid task fields")
        if len(title) > 200 or len(operation) > 64:
            raise ValueError("task fields exceed limits")
        task = Task(title=title, operation=operation, payload=payload, requested_by="bridge")
        def handler(item: Task):
            p = item.payload
            if item.operation == "calculate":
                if set(p) != {"action", "a", "b"}:
                    raise ValueError("calculate payload must contain only action, a and b")
                action = p.get("action")
                a, b = p.get("a"), p.get("b")
                if action not in {"add", "subtract", "multiply", "divide"}:
                    raise ValueError("unsupported calculation action")
                if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
                    raise ValueError("a and b must be numeric")
                if abs(a) > 1e100 or abs(b) > 1e100:
                    raise ValueError("numeric inputs exceed the supported range")
                if (isinstance(a, float) and not math.isfinite(a)) or (isinstance(b, float) and not math.isfinite(b)):
                    raise ValueError("numeric inputs must be finite")
                if action == "divide" and b == 0:
                    raise ValueError("division by zero")
                value = {"add": lambda: a+b, "subtract": lambda: a-b,
                         "multiply": lambda: a*b, "divide": lambda: a/b}[action]()
                if not math.isfinite(float(value)):
                    raise ValueError("calculation result must be finite")
                return {"result": value}
            if item.operation == "analyze_text":
                if set(p) != {"text"}:
                    raise ValueError("analyze_text payload must contain only text")
                text = p.get("text")
                if not isinstance(text, str) or len(text) > 20000:
                    raise ValueError("text must be a string up to 20000 characters")
                return {"characters": len(text), "words": len(text.split())}
            raise ValueError("operation is not exposed by the bridge")
        result = engine.execute(task, handler)
        if result.status != TaskStatus.SUCCEEDED:
            # A task-engine failure must not be reported as a successful HTTP exchange.
            raise ValueError(result.error or "task execution failed")
        return {
            "task_id": result.task_id, "status": result.status.value,
            "risk": result.risk.value, "output": result.output, "error": result.error,
        }

    def __call__(self, environ, start_response):
        setup_testing_defaults(environ)
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "/")
        if method == "GET" and path == "/health":
            payload = {"status": "ok", "service": "neel-bridge", "protocol_version": "1"}
            return self._respond(start_response, "200 OK", payload)
        if method == "GET" and path.startswith("/v1/queue/"):
            task_id = path.removeprefix("/v1/queue/")
            if not task_id or "/" in task_id or len(task_id) > 128:
                return self._respond(start_response, "404 Not Found", {"error": "not_found"})
            try:
                key_id, _timestamp, nonce = self._authenticate(environ, path, b"")
                self.store.authorize_read(nonce, int(self.clock()), key_id)
                if self.task_queue is None:
                    raise RuntimeError("durable task queue is not configured")
                item = self.task_queue.get(task_id)
                if item is None or item.task.requested_by != key_id:
                    return self._respond(start_response, "404 Not Found", {"error": "task_not_found"})
                response = {
                    "task_id": task_id, "status": item.status, "attempts": item.attempts,
                    "lease_until": item.lease_until, "result": json.loads(item.result_json) if item.result_json else None,
                    "error": item.error,
                }
                return self._respond(start_response, "200 OK", response)
            except BridgeAuthError as exc:
                return self._respond(start_response, "401 Unauthorized", {"error": str(exc)})
            except BridgeRateLimitError as exc:
                return self._respond(start_response, "429 Too Many Requests", {"error": str(exc)})
            except Exception:
                self.audit.record("bridge_internal_error", path=path)
                return self._respond(start_response, "500 Internal Server Error", {"error": "internal_error"})
        approval_match = re.fullmatch(r"/v1/queue/([A-Za-z0-9._:-]{1,128})/approve", path)
        if method != "POST" or (path not in {"/v1/tasks", "/v1/plans", "/v1/queue"} and approval_match is None):
            return self._respond(start_response, "404 Not Found", {"error": "not_found"})
        try:
            try:
                length = int(environ.get("CONTENT_LENGTH") or "0")
            except ValueError:
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_content_length"})
            if length < 1 or length > MAX_BODY_BYTES:
                return self._respond(start_response, "413 Payload Too Large", {"error": "invalid_body_size"})
            body = environ["wsgi.input"].read(length)
            if len(body) != length:
                return self._respond(start_response, "400 Bad Request", {"error": "incomplete_body"})
            key_id, timestamp, nonce = self._authenticate(environ, path, body)
            try:
                data = json.loads(body)
            except (UnicodeDecodeError, json.JSONDecodeError):
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_json"})
            if not isinstance(data, dict):
                return self._respond(start_response, "400 Bad Request", {"error": "json_object_required"})
            request_id = data.get("request_id")
            if not isinstance(request_id, str) or not REQUEST_ID_RE.fullmatch(request_id):
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_request_id"})
            if approval_match is not None and key_id != self.engine.owner_id:
                return self._respond(start_response, "403 Forbidden", {"error": "owner_approval_required"})
            body_hash = hashlib.sha256(body).hexdigest()
            claim = self.store.claim(request_id, body_hash, nonce, int(self.clock()), key_id)
            if claim["replay"]:
                return self._respond(start_response, "200 OK", claim["response"])
            try:
                if approval_match is not None:
                    if set(data) != {"request_id", "approve"} or data.get("approve") is not True:
                        raise ValueError("owner approval requires approve=true")
                    if self.task_queue is None or self.engine.approval_authority is None:
                        raise RuntimeError("owner approval service is not configured")
                    task_id = approval_match.group(1)
                    item = self.task_queue.get(task_id)
                    if item is None:
                        raise ValueError("task_not_found")
                    if item.status != "pending":
                        raise ValueError("task_must_be_pending_for_approval")
                    decision = self.engine.approval_authority.issue(item.task, self.engine.owner_id)
                    self.task_queue.store_approval(task_id, decision, self.engine.owner_id)
                    response = {
                        "request_id": request_id, "task_id": task_id,
                        "status": "approved", "expires_at": decision.expires_at,
                    }
                    self.store.complete(request_id, response, key_id)
                    self.audit.record(
                        "bridge_owner_approval_granted", request_id=request_id,
                        client_id=key_id, task_id=task_id,
                        expires_at=decision.expires_at,
                    )
                    return self._respond(start_response, "200 OK", response)
                if path == "/v1/plans":
                    if set(data) != {"request_id", "request"}:
                        raise ValueError("plan request must contain only request_id and request")
                    request_text = data.get("request")
                    if not isinstance(request_text, str):
                        raise ValueError("request must be a string")
                    plan = self.orchestrator.plan(request_text)
                    result = {
                        "plan_id": plan.plan_id,
                        "status": plan.status,
                        "needs_clarification": plan.needs_clarification,
                        "clarification_question": plan.clarification_question,
                        "execution_ready": plan.execution_ready,
                        "steps": [
                            {
                                "step_id": step.step_id,
                                "specialist": step.specialist.value,
                                "title": step.title,
                                "scope": step.scope,
                                "depends_on": list(step.depends_on),
                            }
                            for step in plan.steps
                        ],
                    }
                    response = {"request_id": request_id, **result}
                    self.store.complete(request_id, response, key_id)
                    self.audit.record(
                        "bridge_plan_created", request_id=request_id,
                        client_id=key_id, plan_id=plan.plan_id,
                        step_count=len(plan.steps),
                    )
                    return self._respond(start_response, "200 OK", response)
                if path == "/v1/queue":
                    if self.task_queue is None:
                        raise RuntimeError("durable task queue is not configured")
                    if set(data) - {"request_id", "task"}:
                        raise ValueError("unknown top-level request fields")
                    task_data = data.get("task")
                    if not isinstance(task_data, dict) or set(task_data) - {"title", "operation", "payload"}:
                        raise ValueError("task must contain only title, operation and payload")
                    title, operation, payload = task_data.get("title"), task_data.get("operation"), task_data.get("payload", {})
                    if not isinstance(title, str) or not isinstance(operation, str) or not isinstance(payload, dict):
                        raise ValueError("invalid task fields")
                    if len(title) > 200 or len(operation) > 64:
                        raise ValueError("task fields exceed limits")
                    task = Task(title=title, operation=operation, payload=payload, requested_by=key_id)
                    queued = self.task_queue.enqueue(task)
                    response = {"request_id": request_id, "task_id": task.task_id, "status": queued.status, "attempts": queued.attempts}
                    self.store.complete(request_id, response, key_id)
                    self.audit.record("bridge_task_queued", request_id=request_id, client_id=key_id, task_id=task.task_id, operation=task.operation)
                    return self._respond(start_response, "202 Accepted", response)
                result = self._execute_task(self.engine, data)
                response = {"request_id": request_id, **result}
                self.store.complete(request_id, response, key_id)
                self.audit.record("bridge_request_completed", request_id=request_id, client_id=key_id, task_id=result["task_id"])
                return self._respond(start_response, "200 OK", response)
            except Exception as exc:
                expected_input_error = isinstance(exc, ValueError)
                public_error = str(exc) if expected_input_error else "internal_error"
                response = {"request_id": request_id, "status": "failed", "error": public_error}
                self.store.complete(request_id, response, key_id)
                self.audit.record(
                    "bridge_request_failed", request_id=request_id, client_id=key_id,
                    error=public_error,
                    error_type=type(exc).__name__,
                )
                status = "400 Bad Request" if expected_input_error else "500 Internal Server Error"
                return self._respond(start_response, status, response)
        except BridgeAuthError as exc:
            return self._respond(start_response, "401 Unauthorized", {"error": str(exc)})
        except BridgeConflict as exc:
            return self._respond(start_response, "409 Conflict", {"error": str(exc)})
        except BridgeRateLimitError as exc:
            return self._respond(start_response, "429 Too Many Requests", {"error": str(exc)})
        except Exception as exc:
            self.audit.record(
                "bridge_internal_error", path=path,
                error_type=type(exc).__name__,
            )
            return self._respond(start_response, "500 Internal Server Error", {"error": "internal_error"})

    @staticmethod
    def _respond(start_response, status: str, data: dict[str, Any]):
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        start_response(status, [
            ("Content-Type", "application/json; charset=utf-8"),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
        ])
        return [body]
