"""Durable SQLite task queue with atomic worker claims and lease recovery.

This module stores task metadata only. It never executes task payloads.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import json
import sqlite3
import time
from pathlib import Path
from typing import Callable

from .models import Task


@dataclass(frozen=True)
class QueuedTask:
    task: Task
    status: str
    attempts: int
    worker_id: str | None
    lease_until: int | None
    result_json: str | None = None
    error: str | None = None


class TaskQueue:
    """A single-host durable queue; SQLite transactions serialize claims."""

    def __init__(self, path: str | Path, *, clock: Callable[[], float] = time.time) -> None:
        self.path = str(path)
        self.clock = clock
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("""CREATE TABLE IF NOT EXISTS queued_tasks (
                task_id TEXT PRIMARY KEY,
                task_json TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending','running','succeeded','failed')),
                attempts INTEGER NOT NULL DEFAULT 0,
                worker_id TEXT,
                lease_until INTEGER,
                result_json TEXT,
                error TEXT,
                available_at INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )""")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(queued_tasks)")}
            if "available_at" not in columns:
                db.execute("ALTER TABLE queued_tasks ADD COLUMN available_at INTEGER NOT NULL DEFAULT 0")
            db.execute("CREATE INDEX IF NOT EXISTS idx_queued_tasks_claim ON queued_tasks(status, available_at, created_at)")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=10000")
        return db

    @staticmethod
    def _serialize(task: Task) -> str:
        try:
            return json.dumps({
                "task_id": task.task_id,
                "title": task.title,
                "operation": task.operation,
                "payload": task.payload,
                "requested_by": task.requested_by,
            }, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("Task must contain finite JSON-compatible data") from exc

    @staticmethod
    def _item(row: sqlite3.Row) -> QueuedTask:
        data = json.loads(row["task_json"])
        task = Task(
            task_id=data["task_id"], title=data["title"],
            operation=data["operation"], payload=data["payload"],
            requested_by=data["requested_by"],
        )
        return QueuedTask(
            task=task, status=row["status"], attempts=row["attempts"],
            worker_id=row["worker_id"], lease_until=row["lease_until"],
            result_json=row["result_json"], error=row["error"],
        )

    def enqueue(self, task: Task) -> QueuedTask:
        encoded = self._serialize(task)
        now = int(self.clock())
        with closing(self._connect()) as db:
            try:
                db.execute(
                    """INSERT INTO queued_tasks
                    (task_id, task_json, status, created_at, updated_at)
                    VALUES (?, ?, 'pending', ?, ?)""",
                    (task.task_id, encoded, now, now),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("task_id already exists in queue") from exc
            row = db.execute("SELECT * FROM queued_tasks WHERE task_id=?", (task.task_id,)).fetchone()
            return self._item(row)

    def get(self, task_id: str) -> QueuedTask | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM queued_tasks WHERE task_id=?", (task_id,)).fetchone()
            return self._item(row) if row else None

    def recover_expired(self) -> int:
        """Return abandoned running tasks to pending after their lease expires."""
        now = int(self.clock())
        with closing(self._connect()) as db:
            cursor = db.execute(
                """UPDATE queued_tasks
                SET status='pending', worker_id=NULL, lease_until=NULL, updated_at=?
                WHERE status='running' AND lease_until <= ?""",
                (now, now),
            )
            return cursor.rowcount

    def claim(self, worker_id: str, *, lease_seconds: int = 60) -> QueuedTask | None:
        if not isinstance(worker_id, str) or not worker_id.strip() or len(worker_id) > 128:
            raise ValueError("worker_id must be a non-empty string up to 128 characters")
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or not 1 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be an integer from 1 to 3600")
        now = int(self.clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """UPDATE queued_tasks
                SET status='pending', worker_id=NULL, lease_until=NULL, updated_at=?
                WHERE status='running' AND lease_until <= ?""",
                (now, now),
            )
            row = db.execute(
                "SELECT task_id FROM queued_tasks WHERE status='pending' AND available_at <= ? ORDER BY available_at, created_at, task_id LIMIT 1", (now,)
            ).fetchone()
            if row is None:
                db.commit()
                return None
            cursor = db.execute(
                """UPDATE queued_tasks SET status='running', worker_id=?,
                lease_until=?, attempts=attempts+1, updated_at=?
                WHERE task_id=? AND status='pending'""",
                (worker_id, now + lease_seconds, now, row["task_id"]),
            )
            if cursor.rowcount != 1:
                db.rollback()
                return None
            claimed = db.execute("SELECT * FROM queued_tasks WHERE task_id=?", (row["task_id"],)).fetchone()
            db.commit()
            return self._item(claimed)

    def renew_lease(self, task_id: str, worker_id: str, *, lease_seconds: int = 60) -> QueuedTask:
        """Extend an active lease only for its current owner, before it expires."""
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or not 1 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be an integer from 1 to 3600")
        now = int(self.clock())
        with closing(self._connect()) as db:
            cursor = db.execute(
                """UPDATE queued_tasks SET lease_until=?, updated_at=?
                WHERE task_id=? AND status='running' AND worker_id=? AND lease_until > ?""",
                (now + lease_seconds, now, task_id, worker_id, now),
            )
            if cursor.rowcount != 1:
                raise ValueError("Task is not actively leased to this worker")
            row = db.execute("SELECT * FROM queued_tasks WHERE task_id=?", (task_id,)).fetchone()
            return self._item(row)

    def retry(
        self, task_id: str, worker_id: str, *, error: str,
        max_attempts: int = 3, delay_seconds: int = 5,
    ) -> QueuedTask:
        """Retry only an explicitly classified transient failure with bounded delay."""
        if not isinstance(error, str) or not error.strip() or len(error) > 2000:
            raise ValueError("error must be a non-empty string up to 2000 characters")
        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 10:
            raise ValueError("max_attempts must be an integer from 1 to 10")
        if isinstance(delay_seconds, bool) or not isinstance(delay_seconds, int) or not 1 <= delay_seconds <= 3600:
            raise ValueError("delay_seconds must be an integer from 1 to 3600")
        now = int(self.clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT attempts FROM queued_tasks WHERE task_id=? AND status='running' AND worker_id=? AND lease_until > ?",
                (task_id, worker_id, now),
            ).fetchone()
            if row is None:
                db.rollback()
                raise ValueError("Task is not actively leased to this worker")
            exhausted = row["attempts"] >= max_attempts
            cursor = db.execute(
                """UPDATE queued_tasks SET status=?, worker_id=NULL, lease_until=NULL,
                error=?, available_at=?, updated_at=?
                WHERE task_id=? AND status='running' AND worker_id=? AND lease_until > ?""",
                ("failed" if exhausted else "pending", error,
                 now if exhausted else now + delay_seconds, now, task_id, worker_id, now),
            )
            if cursor.rowcount != 1:
                db.rollback()
                raise ValueError("Task lease changed while scheduling retry")
            updated = db.execute("SELECT * FROM queued_tasks WHERE task_id=?", (task_id,)).fetchone()
            db.commit()
            return self._item(updated)

    def finish(
        self, task_id: str, worker_id: str, *, result: object = None,
        error: str | None = None,
    ) -> QueuedTask:
        if (result is None) == (error is None):
            raise ValueError("Provide exactly one of result or error")
        try:
            result_json = json.dumps(result, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False) if error is None else None
        except (TypeError, ValueError) as exc:
            raise ValueError("Result must contain finite JSON-compatible data") from exc
        now = int(self.clock())
        with closing(self._connect()) as db:
            cursor = db.execute(
                """UPDATE queued_tasks SET status=?, result_json=?, error=?,
                worker_id=NULL, lease_until=NULL, updated_at=?
                WHERE task_id=? AND status='running' AND worker_id=? AND lease_until > ?""",
                ("succeeded" if error is None else "failed", result_json, error,
                 now, task_id, worker_id, now),
            )
            if cursor.rowcount != 1:
                raise ValueError("Task is not leased to this worker or its lease has expired")
            row = db.execute("SELECT * FROM queued_tasks WHERE task_id=?", (task_id,)).fetchone()
            return self._item(row)
