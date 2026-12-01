"""Authenticated WSGI bridge for a deliberately small, safe task surface.

This is an integration MVP. Deploy only behind TLS and a private network boundary.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from uuid import uuid4
from pathlib import Path
from typing import Any, Callable
from wsgiref.util import setup_testing_defaults

from .audit import JsonlAuditLog
from .engine import TaskEngine
from .models import Task, TaskStatus
from .orchestrator import TaskOrchestrator
from .workspace import WorkspaceGuard


MAX_BODY_BYTES = 64 * 1024
CLIENT_RATE_WINDOW_SECONDS = 60
CLIENT_RATE_MAX_REQUESTS = 60
CLIENT_MAX_PENDING_REQUESTS = 10
COMPLETED_REQUEST_RETENTION_SECONDS = 30 * 24 * 60 * 60
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
NONCE_RE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
SIGNATURE_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _reject_json_constant(value: str):
    raise ValueError(f"non-standard JSON constant: {value}")


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _parse_strict_json(body: bytes) -> Any:
    """Decode UTF-8 JSON while rejecting duplicate keys and NaN/Infinity."""
    return json.loads(
        body.decode("utf-8"),
        object_pairs_hook=_unique_json_object,
        parse_constant=_reject_json_constant,
    )


class BridgeAuthError(PermissionError):
    pass


class BridgeConflict(RuntimeError):
    pass


class BridgeRateLimited(RuntimeError):
    pass


class BridgeStore:
    """SQLite-backed nonce and idempotency store with transactional claims."""

    def __init__(
        self,
        path: str | Path,
        *,
        pending_timeout_seconds: int = 300,
        workspace_guard: WorkspaceGuard | None = None,
    ) -> None:
        if pending_timeout_seconds < 30:
            raise ValueError("pending_timeout_seconds must be at least 30")
        self.pending_timeout_seconds = pending_timeout_seconds
        self.workspace_guard = workspace_guard
        requested = Path(path).expanduser()
        if workspace_guard is not None:
            if requested.is_absolute():
                try:
                    requested = requested.relative_to(workspace_guard.root)
                except ValueError as exc:
                    raise PermissionError("Bridge database must be inside the guarded workspace") from exc
            self._relative_db_path = requested
            workspace_guard.ensure_parent(requested)
            fd = workspace_guard.open_file(
                requested, os.O_RDWR | os.O_CREAT, 0o600
            )
            try:
                os.fchmod(fd, 0o600)
            finally:
                os.close(fd)
            self.path = str(workspace_guard.root / requested)
        else:
            self._relative_db_path = None
            self.path = str(requested)
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            if Path(self.path).is_symlink():
                raise PermissionError("Bridge database path must not be a symlink")
        with closing(self._connect()) as db:
            db.execute("PRAGMA busy_timeout=10000")
            # Rollback journaling avoids WAL shared-memory sidecar I/O on constrained tmpfs sandboxes.
            # BEGIN IMMEDIATE still serializes writers and preserves atomic capacity claims.
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("""CREATE TABLE IF NOT EXISTS used_nonces (
                nonce TEXT PRIMARY KEY, expires_at INTEGER NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS requests (
                request_id TEXT PRIMARY KEY, body_hash TEXT NOT NULL,
                state TEXT NOT NULL, response_json TEXT,
                created_at INTEGER NOT NULL, owner_token TEXT, client_id TEXT
            )""")
            request_columns = {row["name"] for row in db.execute("PRAGMA table_info(requests)")}
            if "owner_token" not in request_columns:
                db.execute("ALTER TABLE requests ADD COLUMN owner_token TEXT")
            if "client_id" not in request_columns:
                db.execute("ALTER TABLE requests ADD COLUMN client_id TEXT")
            db.execute("""CREATE TABLE IF NOT EXISTS client_attempts (
                client_id TEXT NOT NULL, attempted_at INTEGER NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS client_attempts_time ON client_attempts(client_id, attempted_at)")
            db.execute("CREATE INDEX IF NOT EXISTS requests_client_state ON requests(client_id, state)")
            db.execute("CREATE INDEX IF NOT EXISTS requests_state_created ON requests(state, created_at)")


    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def claim(self, request_id: str, body_hash: str, nonce: str, now: int, client_id: str) -> dict[str, Any]:
        # Idempotency keys are scoped to the authenticated client.
        storage_id = hashlib.sha256((client_id + "\0" + request_id).encode("utf-8")).hexdigest()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM used_nonces WHERE expires_at < ?", (now,))
            # Idempotency response cache is retained for 30 days; current exposed
            # operations are read-only/calculation-only and safe to recompute after expiry.
            db.execute(
                "DELETE FROM requests WHERE state='completed' AND created_at < ?",
                (now - COMPLETED_REQUEST_RETENTION_SECONDS,),
            )
            try:
                # Nonces are unique per authenticated client, not globally.
                nonce_key = hashlib.sha256(
                    (client_id + "\0" + nonce).encode("utf-8")
                ).hexdigest()
                # Consume every authenticated nonce, including idempotent retries.
                db.execute(
                    "INSERT INTO used_nonces(nonce, expires_at) VALUES(?, ?)",
                    (nonce_key, now + 300),
                )
            except sqlite3.IntegrityError as exc:
                db.rollback()
                raise BridgeAuthError("nonce has already been used") from exc
            db.execute("DELETE FROM client_attempts WHERE attempted_at < ?", (now - CLIENT_RATE_WINDOW_SECONDS,))
            attempts = db.execute(
                "SELECT COUNT(*) FROM client_attempts WHERE client_id=? AND attempted_at>=?",
                (client_id, now - CLIENT_RATE_WINDOW_SECONDS),
            ).fetchone()[0]
            if attempts >= CLIENT_RATE_MAX_REQUESTS:
                db.rollback()
                raise BridgeRateLimited("client request rate exceeded")
            db.execute("INSERT INTO client_attempts VALUES(?,?)", (client_id, now))
            row = db.execute(
                "SELECT body_hash, state, response_json, created_at, owner_token FROM requests WHERE request_id=?",
                (storage_id,),
            ).fetchone()
            if row:
                if row["body_hash"] != body_hash:
                    db.commit()
                    raise BridgeConflict("request_id was already used with a different body")
                if row["state"] == "completed":
                    db.commit()
                    return {"replay": True, "response": json.loads(row["response_json"])}
                if now - int(row["created_at"]) >= self.pending_timeout_seconds:
                    # Re-issue ownership on recovery. A stale worker's fencing token
                    # can no longer complete this request.
                    owner_token = secrets.token_urlsafe(32)
                    cursor = db.execute(
                        "UPDATE requests SET created_at=?, owner_token=?, client_id=? "
                        "WHERE request_id=? AND state='pending' AND created_at=?",
                        (now, owner_token, client_id, storage_id, row["created_at"]),
                    )
                    if cursor.rowcount != 1:
                        db.rollback()
                        raise BridgeConflict("request lease changed during recovery")
                    db.commit()
                    return {"replay": False, "recovered": True, "owner_token": owner_token}
                db.commit()
                raise BridgeConflict("request is already being processed")
            owner_token = secrets.token_urlsafe(32)
            pending = db.execute(
                "SELECT COUNT(*) FROM requests WHERE client_id=? AND state='pending'",
                (client_id,),
            ).fetchone()[0]
            # Bound pending work independently for each authenticated client.
            if pending >= CLIENT_MAX_PENDING_REQUESTS:
                # Consume the nonce and account for this authenticated attempt.
                db.commit()
                raise BridgeRateLimited("bridge pending request capacity reached")
            db.execute(
                "INSERT INTO requests(request_id, body_hash, state, created_at, owner_token, client_id) VALUES(?, ?, 'pending', ?, ?, ?)",
                (storage_id, body_hash, now, owner_token, client_id),
            )
            db.commit()
            return {"replay": False, "owner_token": owner_token}

    def complete(self, request_id: str, response: dict[str, Any], client_id: str, owner_token: str) -> None:
        storage_id = hashlib.sha256((client_id + "\0" + request_id).encode("utf-8")).hexdigest()
        with closing(self._connect()) as db:
            cursor = db.execute(
                "UPDATE requests SET state='completed', response_json=? "
                "WHERE request_id=? AND state='pending' AND owner_token=?",
                (json.dumps(response, ensure_ascii=False, separators=(",", ":")), storage_id, owner_token),
            )
            if cursor.rowcount != 1:
                raise BridgeConflict("request is not pending or no longer exists")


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
        queue: Any | None = None,
    ) -> None:
        if not client_keys or any(
            not isinstance(key_id, str) or not key_id.strip() or len(key_id) > 128
            or not isinstance(secret, bytes) or len(secret) < 32
            for key_id, secret in client_keys.items()
        ):
            raise ValueError("Client keys require non-empty IDs (max 128 chars) and secrets of 32+ bytes")
        self.engine, self.store, self.audit = engine, store, audit
        self.orchestrator = TaskOrchestrator()
        self.client_keys, self.clock = dict(client_keys), clock
        self.queue = queue

    @classmethod
    def from_environment(cls, engine: TaskEngine, store: BridgeStore, audit: JsonlAuditLog, *, queue: Any | None = None):
        raw = os.environ.get("NEEL_BRIDGE_CLIENT_KEYS", "")
        if not raw:
            raise RuntimeError("NEEL_BRIDGE_CLIENT_KEYS is not configured")
        try:
            values = json.loads(raw)
            keys = {str(k): bytes.fromhex(v) for k, v in values.items()}
        except (ValueError, TypeError, AttributeError) as exc:
            raise RuntimeError("NEEL_BRIDGE_CLIENT_KEYS must be a JSON object of hex secrets") from exc
        return cls(engine, store, audit, keys, queue=queue)

    def _authenticate(self, environ: dict[str, Any], path: str, body: bytes) -> tuple[str, str, str]:
        key_id = environ.get("HTTP_X_NEEL_KEY_ID", "")
        timestamp = environ.get("HTTP_X_NEEL_TIMESTAMP", "")
        nonce = environ.get("HTTP_X_NEEL_NONCE", "")
        signature = environ.get("HTTP_X_NEEL_SIGNATURE", "")
        secret = self.client_keys.get(key_id)
        if (
            secret is None
            or not isinstance(timestamp, str) or not timestamp.isdigit()
            or not isinstance(nonce, str) or not NONCE_RE.fullmatch(nonce)
            or not isinstance(signature, str) or not SIGNATURE_RE.fullmatch(signature)
        ):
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


    @staticmethod
    def _validate_queued_task(data: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        if set(data) != {"request_id", "task"}:
            raise ValueError("queued task request must contain request_id and task")
        task_data = data.get("task")
        if not isinstance(task_data, dict) or set(task_data) - {"title", "operation", "payload"}:
            raise ValueError("task must contain only title, operation and payload")
        title, operation, payload = task_data.get("title"), task_data.get("operation"), task_data.get("payload", {})
        if not isinstance(title, str) or not title.strip() or len(title) > 200:
            raise ValueError("invalid task title")
        if operation not in {"calculate", "analyze_text", "concrete_volume"} or not isinstance(payload, dict):
            raise ValueError("operation is not in the queue allowlist")
        if operation == "concrete_volume":
            from .engineering_calculations import validate_rectangular_concrete_volume
            validate_rectangular_concrete_volume(payload)
        elif operation == "calculate":
            if set(payload) != {"action", "a", "b"} or payload.get("action") not in {"add", "subtract", "multiply", "divide"}:
                raise ValueError("invalid calculation payload")
            for value in (payload.get("a"), payload.get("b")):
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError("calculation values must be numeric")
                if abs(value) > 1e100 or (isinstance(value, float) and not math.isfinite(value)):
                    raise ValueError("calculation values exceed the supported range")
            if payload["action"] == "divide" and payload["b"] == 0:
                raise ValueError("division by zero")
        elif operation == "analyze_text":
            if set(payload) != {"text"} or not isinstance(payload.get("text"), str) or len(payload["text"]) > 20000:
                raise ValueError("invalid text-analysis payload")
        return operation, payload

    @staticmethod
    def _queue_owner_id(client_id: str) -> str:
        return hashlib.sha256(("neel-bridge-owner\\0" + client_id).encode("utf-8")).hexdigest()

    def __call__(self, environ, start_response):
        setup_testing_defaults(environ)
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "/")
        if method == "GET" and path == "/health":
            payload = {"status": "ok", "service": "neel-bridge", "protocol_version": "1"}
            return self._respond(start_response, "200 OK", payload)
        if method != "POST" or path not in {"/v1/tasks", "/v1/plans", "/v1/tasks/status"}:
            return self._respond(start_response, "404 Not Found", {"error": "not_found"})
        content_type = environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            return self._respond(start_response, "415 Unsupported Media Type", {"error": "json_required"})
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
                data = _parse_strict_json(body)
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_json"})
            if not isinstance(data, dict):
                return self._respond(start_response, "400 Bad Request", {"error": "json_object_required"})
            request_id = data.get("request_id")
            if not isinstance(request_id, str) or not REQUEST_ID_RE.fullmatch(request_id):
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_request_id"})
            body_hash = hashlib.sha256(body).hexdigest()
            claim = self.store.claim(request_id, body_hash, nonce, int(self.clock()), key_id)
            if claim["replay"]:
                return self._respond(start_response, "200 OK", claim["response"])
            try:
                if path == "/v1/tasks/status":
                    if self.queue is None or set(data) != {"request_id", "task_id"}:
                        raise ValueError("task status is unavailable or request fields are invalid")
                    task_id = data.get("task_id")
                    if not isinstance(task_id, str) or not re.fullmatch(r"[a-f0-9]{64}", task_id):
                        raise ValueError("invalid task id")
                    task = self.queue.get_for_owner(task_id, self._queue_owner_id(key_id))
                    if task is None:
                        response = {"request_id": request_id, "error": "task_not_found"}
                        self.store.complete(request_id, response, key_id, claim["owner_token"])
                        return self._respond(start_response, "404 Not Found", response)
                    task_status = "cancelled" if task["state"] == "failed" and task["error_code"] == "cancelled" else task["state"]
                    response = {
                        "request_id": request_id, "task_id": task_id, "status": task_status,
                        "result": task["result"], "error": task["error_code"],
                        "attempts": task["attempts"],
                    }
                    self.store.complete(request_id, response, key_id, claim["owner_token"])
                    self.audit.record("bridge_task_status_read", task_id=task_id, client_id=key_id, status=task_status)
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
                    self.store.complete(request_id, response, key_id, claim["owner_token"])
                    self.audit.record(
                        "bridge_plan_created", request_id=request_id,
                        client_id=key_id, plan_id=plan.plan_id,
                        step_count=len(plan.steps),
                    )
                    return self._respond(start_response, "200 OK", response)
                if self.queue is not None:
                    operation, payload = self._validate_queued_task(data)
                    queue_task_id = hashlib.sha256((key_id + "\\0" + request_id).encode("utf-8")).hexdigest()
                    queued = self.queue.enqueue(
                        queue_task_id, {"operation": operation, "payload": payload},
                        now=int(self.clock()), owner_id=self._queue_owner_id(key_id),
                    )
                    response = {
                        "request_id": request_id, "task_id": queue_task_id,
                        "status": queued["state"], "created": queued["created"],
                    }
                    self.store.complete(request_id, response, key_id, claim["owner_token"])
                    self.audit.record("bridge_task_enqueued", request_id=request_id, client_id=key_id, task_id=queue_task_id)
                    return self._respond(start_response, "202 Accepted", response)

                result = self._execute_task(self.engine, data)
                response = {"request_id": request_id, **result}
                self.store.complete(request_id, response, key_id, claim["owner_token"])
                self.audit.record("bridge_request_completed", request_id=request_id, client_id=key_id, task_id=result["task_id"])
                return self._respond(start_response, "200 OK", response)
            except Exception as exc:
                # Never expose exception text: it may contain paths, payloads or secrets.
                error_id = uuid4().hex
                is_client_error = isinstance(exc, (ValueError, TypeError))
                error_code = "invalid_request" if is_client_error else "task_execution_failed"
                response = {
                    "request_id": request_id,
                    "status": "failed",
                    "error": error_code,
                    "error_id": error_id,
                }
                self.store.complete(request_id, response, key_id, claim["owner_token"])
                self.audit.record(
                    "bridge_request_failed", request_id=request_id,
                    client_id=key_id, error_id=error_id,
                    error_type=type(exc).__name__,
                )
                status = "400 Bad Request" if is_client_error else "500 Internal Server Error"
                return self._respond(start_response, status, response)
        except BridgeAuthError as exc:
            return self._respond(start_response, "401 Unauthorized", {"error": str(exc)})
        except BridgeConflict as exc:
            return self._respond(start_response, "409 Conflict", {"error": str(exc)})
        except BridgeRateLimited as exc:
            return self._respond(start_response, "429 Too Many Requests", {"error": str(exc)})
        except Exception:
            self.audit.record("bridge_internal_error", path=path)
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
