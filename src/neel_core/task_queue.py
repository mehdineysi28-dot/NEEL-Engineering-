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

from .models import ApprovalDecision, Task
from .security import RiskLevel, classify_risk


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
            db.execute("""CREATE TABLE IF NOT EXISTS task_queue_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL,
                event TEXT NOT NULL,
                worker_id TEXT,
                attempts INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                details_json TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_task_queue_events_task ON task_queue_events(task_id, event_id)")
            db.execute("""CREATE TABLE IF NOT EXISTS task_approvals (
                task_id TEXT PRIMARY KEY,
                decision_json TEXT NOT NULL,
                issued_at INTEGER NOT NULL,
                issued_by TEXT NOT NULL
            )""")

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

    @staticmethod
    def _record_event(db: sqlite3.Connection, task_id: str, event: str,
                      worker_id: str | None, attempts: int, now: int,
                      details: dict | None = None) -> None:
        encoded = json.dumps(details or {}, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False)
        db.execute(
            """INSERT INTO task_queue_events
            (task_id, event, worker_id, attempts, created_at, details_json)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (task_id, event, worker_id, attempts, now, encoded),
        )

    def events(self, task_id: str) -> list[dict]:
        """Return the append-only transactional transition history for a task."""
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT event_id, task_id, event, worker_id, attempts, created_at, details_json "
                "FROM task_queue_events WHERE task_id=? ORDER BY event_id",
                (task_id,),
            ).fetchall()
            return [{
                "event_id": row["event_id"], "task_id": row["task_id"],
                "event": row["event"], "worker_id": row["worker_id"],
                "attempts": row["attempts"], "created_at": row["created_at"],
                "details": json.loads(row["details_json"]),
            } for row in rows]

    def enqueue(self, task: Task) -> QueuedTask:
        encoded = self._serialize(task)
        now = int(self.clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute(
                    """INSERT INTO queued_tasks
                    (task_id, task_json, status, created_at, updated_at)
                    VALUES (?, ?, 'pending', ?, ?)""",
                    (task.task_id, encoded, now, now),
                )
            except sqlite3.IntegrityError as exc:
                db.rollback()
                raise ValueError("task_id already exists in queue") from exc
            self._record_event(db, task.task_id, "enqueued", None, 0, now)
            row = db.execute("SELECT * FROM queued_tasks WHERE task_id=?", (task.task_id,)).fetchone()
            db.commit()
            return self._item(row)

    def store_approval(self, task_id: str, decision: ApprovalDecision, owner_id: str) -> None:
        """Persist a signed approval only while its exact task is still pending."""
        if not isinstance(decision, ApprovalDecision) or decision.task_id != task_id:
            raise ValueError("Approval must match the requested task")
        if not isinstance(owner_id, str) or not owner_id or decision.owner_id != owner_id:
            raise ValueError("Approval owner does not match authenticated owner")
        encoded = json.dumps({
            "task_id": decision.task_id, "owner_id": decision.owner_id,
            "expires_at": decision.expires_at, "nonce": decision.nonce,
            "signature": decision.signature,
            "task_fingerprint": decision.task_fingerprint,
        }, sort_keys=True, separators=(",", ":"), allow_nan=False)
        now = int(self.clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT status FROM queued_tasks WHERE task_id=?", (task_id,)
            ).fetchone()
            if row is None or row["status"] != "pending":
                db.rollback()
                raise ValueError("Task must exist and remain pending before approval")
            db.execute(
                """INSERT INTO task_approvals(task_id, decision_json, issued_at, issued_by)
                VALUES(?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                decision_json=excluded.decision_json,
                issued_at=excluded.issued_at, issued_by=excluded.issued_by""",
                (task_id, encoded, now, owner_id),
            )
            task_row = db.execute(
                "SELECT attempts FROM queued_tasks WHERE task_id=?", (task_id,)
            ).fetchone()
            self._record_event(db, task_id, "owner_approval_stored", None,
                               task_row["attempts"], now,
                               {"owner_id": owner_id, "expires_at": decision.expires_at})
            db.commit()

    def take_approval(self, task_id: str, worker_id: str) -> ApprovalDecision | None:
        """Consume approval only inside the active lease held by the requesting worker."""
        if not isinstance(worker_id, str) or not worker_id.strip() or len(worker_id) > 128:
            raise ValueError("worker_id must be a non-empty string up to 128 characters")
        now = int(self.clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            lease = db.execute(
                """SELECT attempts FROM queued_tasks
                WHERE task_id=? AND status='running' AND worker_id=? AND lease_until > ?""",
                (task_id, worker_id, now),
            ).fetchone()
            if lease is None:
                db.rollback()
                return None
            row = db.execute(
                "SELECT decision_json, issued_by FROM task_approvals WHERE task_id=?",
                (task_id,),
            ).fetchone()
            if row is None:
                db.commit()
                return None
            cursor = db.execute(
                "DELETE FROM task_approvals WHERE task_id=?",
                (task_id,),
            )
            if cursor.rowcount != 1:
                db.rollback()
                return None
            self._record_event(db, task_id, "owner_approval_claimed", worker_id,
                               lease["attempts"], now, {"issued_by": row["issued_by"]})
            data = json.loads(row["decision_json"])
            db.commit()
            return ApprovalDecision(
                task_id=data["task_id"], owner_id=data["owner_id"],
                expires_at=data["expires_at"], nonce=data["nonce"],
                signature=data["signature"],
                task_fingerprint=data["task_fingerprint"],
            )

    def get(self, task_id: str) -> QueuedTask | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM queued_tasks WHERE task_id=?", (task_id,)).fetchone()
            return self._item(row) if row else None

    def _recover_expired_locked(self, db: sqlite3.Connection, now: int, max_attempts: int) -> int:
        rows = db.execute(
            "SELECT task_id, attempts FROM queued_tasks WHERE status='running' AND lease_until <= ?",
            (now,),
        ).fetchall()
        for row in rows:
            exhausted = row["attempts"] >= max_attempts
            state = "failed" if exhausted else "pending"
            message = "worker lease expired after maximum attempts" if exhausted else None
            db.execute(
                """UPDATE queued_tasks SET status=?, worker_id=NULL, lease_until=NULL,
                error=COALESCE(?, error), available_at=?, updated_at=?
                WHERE task_id=? AND status='running' AND lease_until <= ?""",
                (state, message, now, now, row["task_id"], now),
            )
            self._record_event(
                db, row["task_id"], "lease_expired", None, row["attempts"], now,
                {"resulting_status": state, "max_attempts": max_attempts},
            )
            if exhausted:
                self._record_event(
                    db, row["task_id"], "failed", None, row["attempts"], now,
                    {"reason": "lease_expired_max_attempts"},
                )
        return len(rows)

    def recover_expired(self, *, max_attempts: int = 3) -> int:
        """Recover abandoned tasks, failing them once the attempt budget is exhausted."""
        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 10:
            raise ValueError("max_attempts must be an integer from 1 to 10")
        now = int(self.clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            count = self._recover_expired_locked(db, now, max_attempts)
            db.commit()
            return count

    def claim(self, worker_id: str, *, lease_seconds: int = 60, max_attempts: int = 3) -> QueuedTask | None:
        if not isinstance(worker_id, str) or not worker_id.strip() or len(worker_id) > 128:
            raise ValueError("worker_id must be a non-empty string up to 128 characters")
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or not 1 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be an integer from 1 to 3600")
        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 10:
            raise ValueError("max_attempts must be an integer from 1 to 10")
        now = int(self.clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            self._recover_expired_locked(db, now, max_attempts)
            candidates = db.execute(
                "SELECT task_id, task_json FROM queued_tasks WHERE status='pending' AND available_at <= ? ORDER BY available_at, created_at, task_id",
                (now,),
            ).fetchall()
            row = None
            for candidate in candidates:
                data = json.loads(candidate["task_json"])
                candidate_task = Task(
                    task_id=data["task_id"], title=data["title"],
                    operation=data["operation"], payload=data["payload"],
                    requested_by=data["requested_by"],
                )
                if classify_risk(candidate_task) == RiskLevel.SAFE:
                    row = candidate
                    break
                approved = db.execute(
                    "SELECT decision_json FROM task_approvals WHERE task_id=?",
                    (candidate["task_id"],),
                ).fetchone()
                if approved is not None:
                    decision_data = json.loads(approved["decision_json"])
                    if isinstance(decision_data.get("expires_at"), int) and decision_data["expires_at"] >= now:
                        row = candidate
                        break
                    db.execute("DELETE FROM task_approvals WHERE task_id=?", (candidate["task_id"],))
                    self._record_event(
                        db, candidate["task_id"], "owner_approval_expired", None, 0, now,
                        {"reason": "approval_expired_before_worker_claim"},
                    )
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
            self._record_event(db, row["task_id"], "claimed", worker_id, claimed["attempts"], now,
                               {"lease_until": now + lease_seconds})
            db.commit()
            return self._item(claimed)

    def renew_lease(self, task_id: str, worker_id: str, *, lease_seconds: int = 60) -> QueuedTask:
        """Extend an active lease only for its current owner, before it expires."""
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or not 1 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be an integer from 1 to 3600")
        now = int(self.clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute(
                """UPDATE queued_tasks SET lease_until=?, updated_at=?
                WHERE task_id=? AND status='running' AND worker_id=? AND lease_until > ?""",
                (now + lease_seconds, now, task_id, worker_id, now),
            )
            if cursor.rowcount != 1:
                db.rollback()
                raise ValueError("Task is not actively leased to this worker")
            row = db.execute("SELECT * FROM queued_tasks WHERE task_id=?", (task_id,)).fetchone()
            self._record_event(db, task_id, "lease_renewed", worker_id, row["attempts"], now,
                               {"lease_until": row["lease_until"]})
            db.commit()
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
            self._record_event(db, task_id, "retry_scheduled" if not exhausted else "failed",
                               None, updated["attempts"], now,
                               {"error": error, "available_at": updated["available_at"],
                                "max_attempts": max_attempts})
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
            db.execute("BEGIN IMMEDIATE")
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
            self._record_event(db, task_id, row["status"], worker_id, row["attempts"], now,
                               {"error": error} if error is not None else {"result_recorded": True})
            db.execute("DELETE FROM task_approvals WHERE task_id=?", (task_id,))
            db.commit()
            return self._item(row)
