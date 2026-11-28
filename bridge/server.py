"""NEEL Bridge v0.1 - authenticated, persistent task intake (stdlib only)."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sqlite3
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

DB_PATH = Path(os.environ.get("NEEL_BRIDGE_DB", "./data/neel_bridge.sqlite3"))
HOST = os.environ.get("NEEL_BRIDGE_HOST", "127.0.0.1")
PORT = int(os.environ.get("NEEL_BRIDGE_PORT", "8765"))
MAX_BODY = int(os.environ.get("NEEL_BRIDGE_MAX_BODY", "65536"))
CLOCK_SKEW_SECONDS = int(os.environ.get("NEEL_BRIDGE_CLOCK_SKEW", "300"))
SOCKET_TIMEOUT_SECONDS = float(os.environ.get("NEEL_BRIDGE_SOCKET_TIMEOUT", "10"))
TASK_TYPES = {"engineering.request", "development.request", "system.status"}
HEX_256 = re.compile(r"^[0-9a-f]{64}$")
SAFE_TOKEN = re.compile(r"^[A-Za-z0-9._~-]{1,128}$")


def canonical_message(method: str, path: str, timestamp: str, nonce: str, body: bytes) -> bytes:
    body_hash = hashlib.sha256(body).hexdigest()
    return "\n".join((method.upper(), path, timestamp, nonce, body_hash)).encode("utf-8")


def sign_request(secret: str, method: str, path: str, timestamp: str, nonce: str, body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), canonical_message(method, path, timestamp, nonce, body), hashlib.sha256).hexdigest()


def verify_signature(secret: str, method: str, path: str, timestamp: str, nonce: str, body: bytes, signature: str, now: int | None = None) -> bool:
    if not secret or not HEX_256.fullmatch(signature or ""):
        return False
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False
    current = int(time.time()) if now is None else now
    if abs(current - ts) > CLOCK_SKEW_SECONDS:
        return False
    expected = sign_request(secret, method, path, timestamp, nonce, body)
    return hmac.compare_digest(expected, signature)


def _reject_constant(value: str):
    raise ValueError(f"non-standard JSON constant: {value}")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def parse_task_document(body: bytes) -> tuple[str, dict]:
    """Parse strict UTF-8 JSON and validate the small, explicit task envelope."""
    try:
        doc = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("invalid_json") from exc
    if not isinstance(doc, dict) or set(doc) != {"task_type", "payload"}:
        raise ValueError("schema_requires_task_type_and_payload")
    task_type, payload = doc["task_type"], doc["payload"]
    if not isinstance(task_type, str) or task_type not in TASK_TYPES or not isinstance(payload, dict):
        raise ValueError("unsupported_task_type_or_payload")
    return task_type, payload


class BridgeStore:
    def __init__(self, path: Path = DB_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS used_nonces (
                    nonce TEXT PRIMARY KEY, seen_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY, task_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL, state TEXT NOT NULL,
                    created_at INTEGER NOT NULL, idempotency_key TEXT UNIQUE,
                    request_hash TEXT NOT NULL, response_json TEXT NOT NULL
                );
            """)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level="IMMEDIATE")
        db.row_factory = sqlite3.Row
        return db

    def consume_nonce(self, nonce: str, now: int | None = None) -> bool:
        stamp = int(time.time()) if now is None else now
        try:
            with self._connect() as db:
                db.execute("DELETE FROM used_nonces WHERE seen_at < ?", (stamp - CLOCK_SKEW_SECONDS * 2,))
                db.execute("INSERT INTO used_nonces(nonce, seen_at) VALUES (?, ?)", (nonce, stamp))
            return True
        except sqlite3.IntegrityError:
            return False

    def enqueue(self, task_type: str, payload: dict, idempotency_key: str, request_hash: str):
        with self._connect() as db:
            prior = db.execute("SELECT request_hash, response_json FROM tasks WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if prior:
                if prior["request_hash"] != request_hash:
                    return "conflict", None
                return "replay", json.loads(prior["response_json"])
            task_id = str(uuid.uuid4())
            response = {
                "task_id": task_id,
                "state": "queued",
                "message": "Task accepted; a NEEL Core worker must process the queue.",
            }
            db.execute(
                "INSERT INTO tasks(task_id, task_type, payload_json, state, created_at, idempotency_key, request_hash, response_json) VALUES (?, ?, ?, 'queued', ?, ?, ?, ?)",
                (task_id, task_type, json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")), int(time.time()), idempotency_key, request_hash, json.dumps(response, ensure_ascii=False)),
            )
            return "created", response


class Handler(BaseHTTPRequestHandler):
    server_version = "NEEL-Bridge/0.1"
    sys_version = ""

    def setup(self):
        super().setup()
        self.request.settimeout(SOCKET_TIMEOUT_SECONDS)

    def log_message(self, fmt, *args):
        # Avoid logging request bodies, signatures, or credentials.
        print("NEEL_BRIDGE", self.address_string(), fmt % args)

    def _send(self, status: int, data: dict):
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)
        self.close_connection = True

    def _authenticate(self, body: bytes) -> bool:
        secret = os.environ.get("NEEL_BRIDGE_SECRET", "")
        timestamp = self.headers.get("X-NEEL-Timestamp", "")
        nonce = self.headers.get("X-NEEL-Nonce", "")
        signature = self.headers.get("X-NEEL-Signature", "")
        # Sign the complete request target, including any query string.
        if not SAFE_TOKEN.fullmatch(nonce) or not verify_signature(secret, self.command, self.path, timestamp, nonce, body, signature):
            self._send(401, {"error": "unauthorized"})
            return False
        if not self.server.store.consume_nonce(nonce):
            self._send(409, {"error": "replayed_nonce"})
            return False
        return True

    def do_GET(self):
        if urlparse(self.path).path == "/health":
            return self._send(200, {"service": "NEEL Bridge", "version": "0.1", "status": "ok"})
        self._send(404, {"error": "not_found"})

    def do_POST(self):
        if urlparse(self.path).path != "/v1/tasks":
            return self._send(404, {"error": "not_found"})
        if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
            return self._send(415, {"error": "content_type_must_be_application_json"})
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            return self._send(413, {"error": "invalid_or_oversized_body"})
        try:
            body = self.rfile.read(length)
        except (TimeoutError, OSError):
            return self._send(408, {"error": "request_body_timeout"})
        if len(body) != length:
            return self._send(400, {"error": "incomplete_body"})
        if not self._authenticate(body):
            return
        try:
            task_type, payload = parse_task_document(body)
        except ValueError as exc:
            return self._send(400, {"error": str(exc)})
        idem = self.headers.get("Idempotency-Key", "")
        if not SAFE_TOKEN.fullmatch(idem):
            return self._send(400, {"error": "valid_idempotency_key_required"})
        request_hash = hashlib.sha256(body).hexdigest()
        try:
            state, response = self.server.store.enqueue(task_type, payload, idem, request_hash)
        except (sqlite3.Error, ValueError):
            return self._send(503, {"error": "task_store_unavailable"})
        if state == "conflict":
            return self._send(409, {"error": "idempotency_key_payload_mismatch"})
        self._send(202 if state == "created" else 200, response)


class BridgeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler=Handler, store=None):
        self.store = store or BridgeStore()
        super().__init__(address, handler)


def main():
    if not os.environ.get("NEEL_BRIDGE_SECRET"):
        raise SystemExit("NEEL_BRIDGE_SECRET is required; refusing to start.")
    server = BridgeServer((HOST, PORT))
    print(f"NEEL Bridge listening on http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
