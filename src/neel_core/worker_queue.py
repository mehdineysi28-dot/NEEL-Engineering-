"""Durable SQLite task queue with lease ownership and fencing tokens.

The queue provides at-least-once delivery. Handlers must be idempotent for
external side effects; fencing tokens must be checked by downstream resources
that support conditional writes.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
from contextlib import closing
from pathlib import Path
from typing import Any

from .workspace import WorkspaceGuard


_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")


class QueueConflict(RuntimeError):
    """A task is absent, owned by another worker, expired, or already final."""




class QueueStore:
    """Private SQLite store containing only Worker queue state, never Bridge auth data."""

    def __init__(
        self,
        path: str | Path,
        *,
        workspace_guard: WorkspaceGuard | None = None,
    ) -> None:
        requested = Path(path).expanduser()
        self.workspace_guard = workspace_guard
        if workspace_guard is not None:
            if requested.is_absolute():
                try:
                    requested = requested.relative_to(workspace_guard.root)
                except ValueError as exc:
                    raise PermissionError("queue database must be inside guarded state") from exc
            self._relative_db_path = requested
            workspace_guard.ensure_parent(requested)
            fd = workspace_guard.open_file(requested, os.O_CREAT | os.O_RDWR, 0o600)
            self.path = str(workspace_guard.root / requested)
        else:
            self._relative_db_path = None
            requested.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if requested.is_symlink():
                raise PermissionError("queue database path must not be a symlink")
            fd = os.open(
                requested,
                os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0),
                0o600,
            )
            self.path = str(requested)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise PermissionError("queue database must be a regular file")
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        with closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA synchronous=FULL")
        return db

class PersistentTaskQueue:
    """A durable queue backed by a dedicated queue-only SQLite database.

    The queue accepts only QueueStore; BridgeStore authentication state is kept
    in a separate database and can never be passed here accidentally.
    """

    def __init__(self, store: QueueStore, *, default_lease_seconds: int = 60) -> None:
        if not isinstance(store, QueueStore):
            raise TypeError("PersistentTaskQueue requires a dedicated QueueStore")
        if default_lease_seconds < 5:
            raise ValueError("default_lease_seconds must be at least 5")
        self.store = store
        self.default_lease_seconds = default_lease_seconds
        with closing(self.store._connect()) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS worker_tasks (
                    task_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('queued','running','completed','failed')),
                    worker_id TEXT,
                    lease_until INTEGER,
                    fencing_token INTEGER NOT NULL DEFAULT 0,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL,
                    result_json TEXT,
                    error_code TEXT,
                    owner_id TEXT NOT NULL DEFAULT '',
                    project_id TEXT,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(worker_tasks)")}
            if "owner_id" not in columns:
                db.execute("ALTER TABLE worker_tasks ADD COLUMN owner_id TEXT NOT NULL DEFAULT ''")
            if "project_id" not in columns:
                db.execute("ALTER TABLE worker_tasks ADD COLUMN project_id TEXT")
            db.execute("CREATE INDEX IF NOT EXISTS idx_worker_tasks_owner ON worker_tasks(owner_id, created_at)")
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_worker_tasks_owner_state "
                "ON worker_tasks(owner_id, state)"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_worker_tasks_claim "
                "ON worker_tasks(state, lease_until, created_at)"
            )

    @staticmethod
    def _validate_id(value: str, field: str) -> None:
        if not isinstance(value, str) or not _ID_RE.fullmatch(value):
            raise ValueError(f"{field} must be 8-128 safe characters")

    def enqueue(
        self,
        task_id: str,
        payload: dict[str, Any],
        *,
        now: int,
        max_attempts: int = 3,
        owner_id: str = "",
        project_id: str | None = None,
    ) -> dict[str, Any]:
        self._validate_id(task_id, "task_id")
        if not isinstance(payload, dict):
            raise ValueError("payload must be an object")
        if not isinstance(owner_id, str) or len(owner_id) > 128:
            raise ValueError("owner_id must be a string of at most 128 characters")
        if project_id is not None and (
            not isinstance(project_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}", project_id)
        ):
            raise ValueError("project_id has an invalid format")
        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 20:
            raise ValueError("max_attempts must be between 1 and 20")
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT payload_json, state, attempts, owner_id, project_id FROM worker_tasks WHERE task_id=?",
                (task_id,),
            ).fetchone()
            if row:
                if row["owner_id"] != owner_id or row["project_id"] != project_id:
                    db.rollback()
                    raise QueueConflict("task_id belongs to another owner or project")
                if row["payload_json"] != encoded:
                    db.rollback()
                    raise QueueConflict("task_id already exists with a different payload")
                db.commit()
                return {"created": False, "state": row["state"], "attempts": row["attempts"]}
            db.execute(
                """INSERT INTO worker_tasks
                   (task_id,payload_json,state,max_attempts,owner_id,project_id,created_at,updated_at)
                   VALUES(?,?,'queued',?,?,?,?,?)""",
                (task_id, encoded, max_attempts, owner_id, project_id, now, now),
            )
            db.commit()
            return {"created": True, "state": "queued", "attempts": 0}

    def enqueue_with_owner_limits(
        self,
        task_id: str,
        payload: dict[str, Any],
        *,
        now: int,
        owner_id: str,
        window_seconds: int,
        max_recent: int,
        max_active: int,
        max_attempts: int = 1,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Atomically enforce per-owner admission limits and enqueue one task."""
        self._validate_id(task_id, "task_id")
        if not isinstance(payload, dict):
            raise ValueError("payload must be an object")
        if not isinstance(owner_id, str) or not owner_id or len(owner_id) > 128:
            raise ValueError("owner_id must be a non-empty string of at most 128 characters")
        if project_id is not None and (
            not isinstance(project_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}", project_id)
        ):
            raise ValueError("project_id has an invalid format")
        for value, field, minimum in (
            (window_seconds, "window_seconds", 1),
            (max_recent, "max_recent", 1),
            (max_active, "max_active", 1),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
                raise ValueError(f"{field} must be a positive integer")
        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 20:
            raise ValueError("max_attempts must be between 1 and 20")
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT payload_json,state,attempts,owner_id,project_id FROM worker_tasks WHERE task_id=?",
                (task_id,),
            ).fetchone()
            if existing is not None:
                if existing["owner_id"] != owner_id or existing["project_id"] != project_id:
                    db.rollback()
                    raise QueueConflict("task_id belongs to another owner or project")
                if existing["payload_json"] != encoded:
                    db.rollback()
                    raise QueueConflict("task_id already exists with a different payload")
                db.commit()
                return {"created": False, "state": existing["state"], "attempts": existing["attempts"]}
            recent_count = db.execute(
                "SELECT COUNT(*) FROM worker_tasks WHERE owner_id=? AND created_at>=?",
                (owner_id, now - window_seconds),
            ).fetchone()[0]
            if int(recent_count) >= max_recent:
                db.rollback()
                return {"created": False, "reason": "rate_limited"}
            active_count = db.execute(
                "SELECT COUNT(*) FROM worker_tasks WHERE owner_id=? AND state IN ('queued','running')",
                (owner_id,),
            ).fetchone()[0]
            if int(active_count) >= max_active:
                db.rollback()
                return {"created": False, "reason": "capacity_reached"}
            db.execute(
                """INSERT INTO worker_tasks
                   (task_id,payload_json,state,max_attempts,owner_id,project_id,created_at,updated_at)
                   VALUES(?,?,'queued',?,?,?,?,?)""",
                (task_id, encoded, max_attempts, owner_id, project_id, now, now),
            )
            db.commit()
        return {"created": True, "state": "queued", "attempts": 0}

    def claim(self, worker_id: str, *, now: int, lease_seconds: int | None = None) -> dict[str, Any] | None:
        self._validate_id(worker_id, "worker_id")
        duration = self.default_lease_seconds if lease_seconds is None else lease_seconds
        if isinstance(duration, bool) or not isinstance(duration, int) or not 5 <= duration <= 3600:
            raise ValueError("lease_seconds must be between 5 and 3600")
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """UPDATE worker_tasks
                   SET state='failed',worker_id=NULL,lease_until=NULL,
                       error_code='lease_expired_max_attempts',updated_at=?
                   WHERE state='running' AND lease_until <= ? AND attempts >= max_attempts""",
                (now, now),
            )
            row = db.execute(
                """SELECT task_id,payload_json,fencing_token,attempts,max_attempts,owner_id,project_id
                   FROM worker_tasks
                   WHERE state='queued' OR
                     (state='running' AND lease_until <= ? AND attempts < max_attempts)
                   ORDER BY created_at, task_id LIMIT 1""",
                (now,),
            ).fetchone()
            if row is None:
                db.commit()
                return None
            token = int(row["fencing_token"]) + 1
            attempts = int(row["attempts"]) + 1
            until = now + duration
            cursor = db.execute(
                """UPDATE worker_tasks
                   SET state='running',worker_id=?,lease_until=?,fencing_token=?,
                       attempts=?,updated_at=?
                   WHERE task_id=? AND fencing_token=? AND
                     (state='queued' OR (state='running' AND lease_until <= ?))""",
                (worker_id, until, token, attempts, now, row["task_id"],
                 row["fencing_token"], now),
            )
            if cursor.rowcount != 1:
                db.rollback()
                return None
            db.commit()
            return {
                "task_id": row["task_id"],
                "payload": json.loads(row["payload_json"]),
                "worker_id": worker_id,
                "lease_until": until,
                "fencing_token": token,
                "attempt": attempts,
                "max_attempts": int(row["max_attempts"]),
                "owner_id": row["owner_id"],
                "project_id": row["project_id"],
            }

    def heartbeat(
        self, task_id: str, worker_id: str, fencing_token: int, *,
        now: int, lease_seconds: int | None = None,
    ) -> int:
        duration = self.default_lease_seconds if lease_seconds is None else lease_seconds
        if isinstance(duration, bool) or not isinstance(duration, int) or not 5 <= duration <= 3600:
            raise ValueError("lease_seconds must be between 5 and 3600")
        until = now + duration
        with closing(self.store._connect()) as db:
            cursor = db.execute(
                """UPDATE worker_tasks SET lease_until=?,updated_at=?
                   WHERE task_id=? AND state='running' AND worker_id=?
                     AND fencing_token=? AND lease_until > ?""",
                (until, now, task_id, worker_id, fencing_token, now),
            )
            if cursor.rowcount != 1:
                raise QueueConflict("worker lease is stale or no longer owned")
        return until

    def complete(
        self, task_id: str, worker_id: str, fencing_token: int,
        result: dict[str, Any], *, now: int,
    ) -> None:
        encoded = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        with closing(self.store._connect()) as db:
            cursor = db.execute(
                """UPDATE worker_tasks
                   SET state='completed',result_json=?,worker_id=NULL,lease_until=NULL,updated_at=?
                   WHERE task_id=? AND state='running' AND worker_id=?
                     AND fencing_token=? AND lease_until > ?""",
                (encoded, now, task_id, worker_id, fencing_token, now),
            )
            if cursor.rowcount != 1:
                raise QueueConflict("worker lease is stale or no longer owned")

    def fail(
        self, task_id: str, worker_id: str, fencing_token: int, error_code: str,
        *, now: int, retryable: bool = True,
    ) -> str:
        if not isinstance(error_code, str) or not re.fullmatch(r"[a-z0-9_.-]{1,64}", error_code):
            raise ValueError("error_code must be a short stable code")
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT attempts,max_attempts FROM worker_tasks
                   WHERE task_id=? AND state='running' AND worker_id=?
                     AND fencing_token=? AND lease_until > ?""",
                (task_id, worker_id, fencing_token, now),
            ).fetchone()
            if row is None:
                db.rollback()
                raise QueueConflict("worker lease is stale or no longer owned")
            retry = retryable and int(row["attempts"]) < int(row["max_attempts"])
            state = "queued" if retry else "failed"
            db.execute(
                """UPDATE worker_tasks SET state=?,error_code=?,worker_id=NULL,
                   lease_until=NULL,updated_at=? WHERE task_id=?""",
                (state, error_code, now, task_id),
            )
            db.commit()
            return state

    def get(self, task_id: str) -> dict[str, Any] | None:
        with closing(self.store._connect()) as db:
            row = db.execute("SELECT * FROM worker_tasks WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            return None
        return {
            "task_id": row["task_id"],
            "payload": json.loads(row["payload_json"]),
            "state": row["state"],
            "worker_id": row["worker_id"],
            "lease_until": row["lease_until"],
            "fencing_token": row["fencing_token"],
            "attempts": row["attempts"],
            "max_attempts": row["max_attempts"],
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "error_code": row["error_code"],
            "owner_id": row["owner_id"],
            "project_id": row["project_id"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_for_owner(self, owner_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        """List a bounded set of tasks belonging to one authenticated owner."""
        if not isinstance(owner_id, str) or not owner_id or len(owner_id) > 128:
            raise ValueError("invalid owner_id")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        with closing(self.store._connect()) as db:
            rows = db.execute(
                "SELECT task_id FROM worker_tasks WHERE owner_id=? ORDER BY created_at DESC, task_id LIMIT ?",
                (owner_id, limit),
            ).fetchall()
        return [task for row in rows if (task := self.get(row["task_id"])) is not None]

    def get_for_owner(self, task_id: str, owner_id: str) -> dict[str, Any] | None:
        """Return a task only when it belongs to the authenticated owner."""
        task = self.get(task_id)
        if task is None or task["owner_id"] != owner_id:
            return None
        return task

    def cancel_for_owner(self, task_id: str, owner_id: str, *, now: int) -> bool:
        """Cancel queued/running work; stale workers can no longer commit a result."""
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT state FROM worker_tasks WHERE task_id=? AND owner_id=?",
                (task_id, owner_id),
            ).fetchone()
            if row is None or row["state"] not in {"queued", "running"}:
                db.rollback()
                return False
            cursor = db.execute(
                """UPDATE worker_tasks SET state='failed', error_code='cancelled',
                   worker_id=NULL, lease_until=NULL, updated_at=?
                   WHERE task_id=? AND owner_id=? AND state IN ('queued','running')""",
                (now, task_id, owner_id),
            )
            if cursor.rowcount != 1:
                db.rollback()
                return False
            db.commit()
            return True
