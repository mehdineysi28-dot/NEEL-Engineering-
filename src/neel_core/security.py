"""Risk classification and cryptographically signed owner approvals."""

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import stat
import time
from contextlib import closing
from pathlib import Path
from threading import Lock

from .workspace import WorkspaceGuard

from .models import ApprovalDecision, RiskLevel, Task


class ApprovalRequiredError(PermissionError):
    """Raised when an operation lacks a valid owner approval."""


class ApprovalNonceStore:
    """Durable, cross-process single-use nonce store backed by private SQLite."""

    def __init__(self, path: str | Path, *, workspace_guard: WorkspaceGuard | None = None):
        requested = Path(path).expanduser()
        self.workspace_guard = workspace_guard
        if workspace_guard is not None:
            if requested.is_absolute():
                try:
                    requested = requested.relative_to(workspace_guard.root)
                except ValueError as exc:
                    raise PermissionError("approval nonce database must be inside guarded state") from exc
            workspace_guard.ensure_parent(requested)
            fd = workspace_guard.open_file(requested, os.O_CREAT | os.O_RDWR, 0o600)
            self.path = workspace_guard.root / requested
        else:
            requested.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if requested.is_symlink():
                raise PermissionError("approval nonce database must not be a symlink")
            fd = os.open(requested, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
            self.path = requested
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise PermissionError("approval nonce database must be a regular file")
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("""CREATE TABLE IF NOT EXISTS consumed_approval_nonces(
                nonce TEXT PRIMARY KEY, expires_at INTEGER NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS approval_nonce_expiry ON consumed_approval_nonces(expires_at)")

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def consume(self, nonce: str, expires_at: int, now: int) -> bool:
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM consumed_approval_nonces WHERE expires_at < ?", (now,))
            try:
                db.execute(
                    "INSERT INTO consumed_approval_nonces(nonce, expires_at) VALUES(?, ?)",
                    (nonce, expires_at),
                )
            except sqlite3.IntegrityError:
                db.rollback()
                return False
            db.commit()
            return True


class ApprovalAuthority:
    """Issues short-lived HMAC approvals and rejects replay within this process.

    The secret must be generated and supplied by a trusted secret manager or
    environment configuration. Do not commit it to source control.
    """

    def __init__(self, secret: bytes, *, ttl_seconds: int = 120, nonce_store: ApprovalNonceStore | None = None) -> None:
        if len(secret) < 32:
            raise ValueError("Approval secret must contain at least 32 random bytes")
        if ttl_seconds < 1 or ttl_seconds > 900:
            raise ValueError("ttl_seconds must be between 1 and 900")
        self._secret = secret
        self.ttl_seconds = ttl_seconds
        self.nonce_store = nonce_store
        self._used_nonces: dict[str, int] = {}
        self._nonce_lock = Lock()

    @staticmethod
    def _task_fingerprint(task: Task) -> str:
        canonical = json.dumps(
            {
                "task_id": task.task_id,
                "title": task.title,
                "operation": task.operation,
                "payload": task.payload,
                "requested_by": task.requested_by,
            },
            ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    @staticmethod
    def _message(task_id: str, owner_id: str, expires_at: int, nonce: str, task_fingerprint: str) -> bytes:
        payload = {"task_id": task_id, "owner_id": owner_id,
                   "expires_at": expires_at, "nonce": nonce,
                   "task_fingerprint": task_fingerprint}
        return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()

    def issue(self, task: Task, owner_id: str, *, now: int | None = None) -> ApprovalDecision:
        if not owner_id:
            raise ValueError("owner_id is required")
        issued = int(time.time()) if now is None else now
        expires_at = issued + self.ttl_seconds
        nonce = secrets.token_urlsafe(24)
        fingerprint = self._task_fingerprint(task)
        message = self._message(task.task_id, owner_id, expires_at, nonce, fingerprint)
        signature = hmac.new(self._secret, message, hashlib.sha256).hexdigest()
        return ApprovalDecision(task.task_id, owner_id, expires_at, nonce, signature, fingerprint)

    def verify_and_consume(
        self, task: Task, decision: ApprovalDecision | None, owner_id: str,
        *, now: int | None = None,
    ) -> bool:
        if decision is None or decision.task_id != task.task_id or decision.owner_id != owner_id:
            return False
        try:
            fingerprint = self._task_fingerprint(task)
        except (TypeError, ValueError):
            return False
        if not hmac.compare_digest(fingerprint, decision.task_fingerprint):
            return False
        current = int(time.time()) if now is None else now
        if decision.expires_at < current or decision.expires_at > current + self.ttl_seconds:
            return False
        if not decision.nonce:
            return False
        message = self._message(
            decision.task_id, decision.owner_id, decision.expires_at,
            decision.nonce, decision.task_fingerprint,
        )
        expected = hmac.new(self._secret, message, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, decision.signature):
            return False
        # Production injects SQLite storage so replay protection survives restarts
        # and is shared by every worker. The in-memory fallback is for isolated tests.
        if self.nonce_store is not None:
            return self.nonce_store.consume(decision.nonce, decision.expires_at, current)
        with self._nonce_lock:
            expired = [nonce for nonce, expiry in self._used_nonces.items() if expiry < current]
            for nonce in expired:
                self._used_nonces.pop(nonce, None)
            if decision.nonce in self._used_nonces:
                return False
            self._used_nonces[decision.nonce] = decision.expires_at
        return True


# Explicit allowlists are safer than guessing from arbitrary natural-language text.
_SAFE_OPERATIONS = {
    "read_file", "list_files", "analyze_text", "calculate", "run_unit_tests",
}
_CONTROLLED_OPERATIONS = {
    "write_workspace_file", "create_branch", "create_commit",
}
_SENSITIVE_OPERATIONS = {
    "network_request", "install_dependency", "deploy", "change_permissions",
}
_DESTRUCTIVE_OPERATIONS = {
    "delete_file", "delete_directory", "drop_database", "force_push",
}


def classify_risk(task: Task) -> RiskLevel:
    operation = task.operation.strip().lower()
    if operation in _DESTRUCTIVE_OPERATIONS:
        return RiskLevel.DESTRUCTIVE
    if operation in _SENSITIVE_OPERATIONS:
        return RiskLevel.SENSITIVE
    if operation in _CONTROLLED_OPERATIONS:
        return RiskLevel.CONTROLLED
    if operation in _SAFE_OPERATIONS:
        return RiskLevel.SAFE
    return RiskLevel.SENSITIVE


def require_owner_approval(
    task: Task,
    risk: RiskLevel,
    decision: ApprovalDecision | None,
    owner_id: str,
    authority: ApprovalAuthority | None,
) -> None:
    if risk in (RiskLevel.SAFE, RiskLevel.CONTROLLED):
        return
    if authority is None or not authority.verify_and_consume(task, decision, owner_id):
        raise ApprovalRequiredError(
            f"A valid, unexpired, single-use owner signature is required for {risk.value} operation"
        )
