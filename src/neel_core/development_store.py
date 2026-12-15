"""Durable owner-scoped persistence for NEEL development task lifecycles."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .development_core import (
    ArtifactKind, DevelopmentArtifact, DevelopmentCoreError,
    DevelopmentStage, DevelopmentTask,
)

_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_REASON_CODE = re.compile(r"^[a-z0-9_]{1,80}$")


class DevelopmentStoreError(RuntimeError):
    """Base error for durable development task storage."""


class DevelopmentTaskNotFound(DevelopmentStoreError):
    """Task is absent or not visible to the requesting owner."""


class DevelopmentTaskConflict(DevelopmentStoreError):
    """Revision, task identity, or idempotency key conflicts with stored state."""


class DevelopmentTaskStore:
    """SQLite lifecycle store with transactions, owner scoping and audit events.

    This component persists state only. It never executes code, applies patches,
    accesses Git, or treats owner approval as permission to perform those actions.
    """

    def __init__(self, database_path: str | Path, *, timeout_seconds: float = 5.0) -> None:
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
            raise ValueError("timeout_seconds must be numeric")
        if not 0.1 <= timeout_seconds <= 60:
            raise ValueError("timeout_seconds must be between 0.1 and 60 seconds")
        raw_path = Path(database_path).expanduser()
        # Check is_symlink() independently of exists(): dangling symlinks also
        # redirect SQLite file creation and must never be accepted.
        if raw_path.is_symlink():
            raise DevelopmentStoreError("database_path_must_not_be_symlink")
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        parent = raw_path.parent.resolve(strict=True)
        candidate = parent / raw_path.name
        if candidate.is_symlink():
            raise DevelopmentStoreError("database_path_must_not_be_symlink")
        if candidate.exists() and not candidate.is_file():
            raise DevelopmentStoreError("database_path_must_be_regular_file")
        self.path = candidate
        self.timeout_seconds = float(timeout_seconds)
        self._initialize()

    @contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(
            str(self.path), timeout=self.timeout_seconds, isolation_level=None
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(f"PRAGMA busy_timeout = {int(self.timeout_seconds * 1000)}")
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def _initialize(self) -> None:
        with self._session() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS development_tasks (
                    task_id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    request TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    owner_decision_by TEXT,
                    owner_decision_note TEXT,
                    revision INTEGER NOT NULL CHECK (revision >= 1),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_dev_tasks_owner_updated
                    ON development_tasks(owner_id, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_dev_tasks_owner_project
                    ON development_tasks(owner_id, project_id, updated_at DESC);
                CREATE TABLE IF NOT EXISTS development_artifacts (
                    task_id TEXT NOT NULL REFERENCES development_tasks(task_id),
                    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
                    kind TEXT NOT NULL,
                    relative_path TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
                    PRIMARY KEY(task_id, ordinal),
                    UNIQUE(task_id, relative_path)
                );
                CREATE TABLE IF NOT EXISTS development_events (
                    task_id TEXT NOT NULL REFERENCES development_tasks(task_id),
                    sequence INTEGER NOT NULL CHECK (sequence >= 1),
                    revision INTEGER NOT NULL CHECK (revision >= 1),
                    event TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(task_id, sequence)
                );
                CREATE TABLE IF NOT EXISTS development_idempotency (
                    owner_id TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    task_id TEXT NOT NULL REFERENCES development_tasks(task_id),
                    PRIMARY KEY(owner_id, idempotency_key)
                );
                CREATE TABLE IF NOT EXISTS development_progress_idempotency (
                    task_id TEXT NOT NULL REFERENCES development_tasks(task_id),
                    idempotency_key TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    revision INTEGER NOT NULL CHECK (revision >= 1),
                    PRIMARY KEY(task_id, idempotency_key)
                );
                """
            )

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _validate_revision(revision: int) -> None:
        if type(revision) is not int or revision < 1:
            raise DevelopmentTaskConflict("expected_revision_must_be_positive_integer")

    @staticmethod
    def _validate_idempotency_key(key: str | None) -> None:
        if key is not None and (
            not isinstance(key, str) or not _IDEMPOTENCY_KEY.fullmatch(key)
        ):
            raise DevelopmentStoreError("invalid_idempotency_key")

    @staticmethod
    def _artifact_values(task: DevelopmentTask) -> list[tuple[Any, ...]]:
        return [
            (task.task_id, index, item.kind.value, item.relative_path, item.sha256, item.size_bytes)
            for index, item in enumerate(task.artifacts)
        ]

    def _load(
        self, connection: sqlite3.Connection, task_id: str, owner_id: str
    ) -> tuple[DevelopmentTask, int]:
        row = connection.execute(
            "SELECT * FROM development_tasks WHERE task_id = ? AND owner_id = ?",
            (task_id, owner_id),
        ).fetchone()
        if row is None:
            raise DevelopmentTaskNotFound("development_task_not_found")
        rows = connection.execute(
            "SELECT kind, relative_path, sha256, size_bytes FROM development_artifacts "
            "WHERE task_id = ? ORDER BY ordinal",
            (task_id,),
        ).fetchall()
        try:
            artifacts = tuple(
                DevelopmentArtifact(
                    ArtifactKind(item["kind"]), item["relative_path"],
                    item["sha256"], item["size_bytes"],
                )
                for item in rows
            )
            task = DevelopmentTask(
                task_id=row["task_id"], owner_id=row["owner_id"],
                project_id=row["project_id"], request=row["request"],
                stage=DevelopmentStage(row["stage"]), artifacts=artifacts,
                owner_decision_by=row["owner_decision_by"],
                owner_decision_note=row["owner_decision_note"],
            )
        except (ValueError, TypeError, DevelopmentCoreError) as exc:
            raise DevelopmentStoreError("persisted_development_task_is_invalid") from exc
        return task, row["revision"]

    def _record_event(
        self, connection: sqlite3.Connection, task_id: str, revision: int,
        event: str, payload: dict[str, Any], now: str,
    ) -> None:
        sequence = connection.execute(
            "SELECT COALESCE(MAX(sequence), 0) + 1 FROM development_events WHERE task_id = ?",
            (task_id,),
        ).fetchone()[0]
        connection.execute(
            "INSERT INTO development_events "
            "(task_id, sequence, revision, event, payload_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (task_id, sequence, revision, event, json.dumps(payload, sort_keys=True), now),
        )

    def create(
        self, task: DevelopmentTask, *, idempotency_key: str | None = None
    ) -> tuple[DevelopmentTask, int]:
        if not isinstance(task, DevelopmentTask):
            raise DevelopmentStoreError("task_must_be_DevelopmentTask")
        self._validate_idempotency_key(idempotency_key)
        now = self._now()
        with self._transaction() as connection:
            if idempotency_key is not None:
                existing = connection.execute(
                    "SELECT task_id FROM development_idempotency "
                    "WHERE owner_id = ? AND idempotency_key = ?",
                    (task.owner_id, idempotency_key),
                ).fetchone()
                if existing is not None:
                    if existing["task_id"] != task.task_id:
                        raise DevelopmentTaskConflict("idempotency_key_already_used")
                    stored, revision = self._load(connection, task.task_id, task.owner_id)
                    if stored != task:
                        raise DevelopmentTaskConflict("idempotent_replay_payload_mismatch")
                    return stored, revision
            try:
                connection.execute(
                    "INSERT INTO development_tasks "
                    "(task_id, owner_id, project_id, request, stage, owner_decision_by, "
                    "owner_decision_note, revision, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                    (
                        task.task_id, task.owner_id, task.project_id, task.request,
                        task.stage.value, task.owner_decision_by, task.owner_decision_note,
                        now, now,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise DevelopmentTaskConflict("development_task_already_exists") from exc
            connection.executemany(
                "INSERT INTO development_artifacts "
                "(task_id, ordinal, kind, relative_path, sha256, size_bytes) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                self._artifact_values(task),
            )
            if idempotency_key is not None:
                connection.execute(
                    "INSERT INTO development_idempotency(owner_id, idempotency_key, task_id) "
                    "VALUES (?, ?, ?)",
                    (task.owner_id, idempotency_key, task.task_id),
                )
            self._record_event(
                connection, task.task_id, 1, "task_created",
                {"stage": task.stage.value, "project_id": task.project_id}, now,
            )
            return task, 1

    def get(self, task_id: str, owner_id: str) -> tuple[DevelopmentTask, int]:
        with self._session() as connection:
            return self._load(connection, task_id, owner_id)

    def list_for_owner(
        self, owner_id: str, *, project_id: str | None = None, limit: int = 50
    ) -> list[tuple[DevelopmentTask, int]]:
        if not isinstance(owner_id, str) or not owner_id:
            raise DevelopmentStoreError("owner_id_required")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise DevelopmentStoreError("limit_must_be_between_1_and_100")
        with self._session() as connection:
            if project_id is None:
                rows = connection.execute(
                    "SELECT task_id FROM development_tasks WHERE owner_id = ? "
                    "ORDER BY updated_at DESC, task_id LIMIT ?",
                    (owner_id, limit),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT task_id FROM development_tasks WHERE owner_id = ? AND project_id = ? "
                    "ORDER BY updated_at DESC, task_id LIMIT ?",
                    (owner_id, project_id, limit),
                ).fetchall()
            return [self._load(connection, row["task_id"], owner_id) for row in rows]

    def _transition(
        self, task_id: str, owner_id: str, expected_revision: int,
        operation: str, transform, payload: dict[str, Any] | None = None,
    ) -> tuple[DevelopmentTask, int]:
        self._validate_revision(expected_revision)
        now = self._now()
        with self._transaction() as connection:
            current, revision = self._load(connection, task_id, owner_id)
            if revision != expected_revision:
                raise DevelopmentTaskConflict("stale_development_task_revision")
            try:
                updated = transform(current)
            except DevelopmentCoreError as exc:
                raise DevelopmentStoreError(str(exc)) from exc
            next_revision = revision + 1
            connection.execute(
                "UPDATE development_tasks SET stage = ?, owner_decision_by = ?, "
                "owner_decision_note = ?, revision = ?, updated_at = ? "
                "WHERE task_id = ? AND owner_id = ? AND revision = ?",
                (
                    updated.stage.value, updated.owner_decision_by,
                    updated.owner_decision_note, next_revision, now,
                    task_id, owner_id, revision,
                ),
            )
            connection.execute("DELETE FROM development_artifacts WHERE task_id = ?", (task_id,))
            connection.executemany(
                "INSERT INTO development_artifacts "
                "(task_id, ordinal, kind, relative_path, sha256, size_bytes) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                self._artifact_values(updated),
            )
            self._record_event(
                connection, task_id, next_revision, operation,
                {
                    "from_stage": current.stage.value,
                    "to_stage": updated.stage.value,
                    **(payload or {}),
                },
                now,
            )
            return updated, next_revision

    def advance(
        self, task_id: str, owner_id: str, expected_revision: int,
        next_stage: DevelopmentStage, artifact: DevelopmentArtifact,
    ) -> tuple[DevelopmentTask, int]:
        return self._transition(
            task_id, owner_id, expected_revision, "stage_advanced",
            lambda task: task.advance(next_stage, artifact),
            {"artifact_path": artifact.relative_path, "stage": next_stage.value},
        )

    def request_owner_decision(
        self, task_id: str, owner_id: str, expected_revision: int
    ) -> tuple[DevelopmentTask, int]:
        return self._transition(
            task_id, owner_id, expected_revision, "owner_review_requested",
            lambda task: task.request_owner_decision(),
        )

    def decide(
        self, task_id: str, owner_id: str, expected_revision: int,
        *, approved: bool, note: str = "",
    ) -> tuple[DevelopmentTask, int]:
        return self._transition(
            task_id, owner_id, expected_revision, "owner_decision_recorded",
            lambda task: task.decide(owner_id, approved=approved, note=note),
            {"approved": approved},
        )

    def fail(
        self, task_id: str, owner_id: str, expected_revision: int, *, reason_code: str
    ) -> tuple[DevelopmentTask, int]:
        if not isinstance(reason_code, str) or not _REASON_CODE.fullmatch(reason_code):
            raise DevelopmentStoreError("invalid_failure_reason_code")
        return self._transition(
            task_id, owner_id, expected_revision, "task_failed",
            lambda task: task.fail(), {"reason_code": reason_code},
        )

    def record_queue_cancellation(
        self, task_id: str, owner_id: str
    ) -> tuple[DevelopmentTask, int]:
        """Idempotently audit a cancellation already committed by the Worker queue.

        Queue and domain state live in separate SQLite databases, so the queue
        cancellation is the authoritative side effect. This method serializes
        the corresponding audit event against the latest domain revision rather
        than failing after the queue has already cancelled the task.
        """
        now = self._now()
        with self._transaction() as connection:
            task, revision = self._load(connection, task_id, owner_id)
            prior = connection.execute(
                "SELECT revision FROM development_events "
                "WHERE task_id = ? AND event = 'worker_queue_cancelled' "
                "ORDER BY sequence DESC LIMIT 1",
                (task_id,),
            ).fetchone()
            if prior is not None:
                return task, revision
            next_revision = revision + 1
            cursor = connection.execute(
                "UPDATE development_tasks SET revision = ?, updated_at = ? "
                "WHERE task_id = ? AND owner_id = ? AND revision = ?",
                (next_revision, now, task_id, owner_id, revision),
            )
            if cursor.rowcount != 1:
                raise DevelopmentTaskConflict("development_task_changed_during_cancellation_audit")
            self._record_event(
                connection, task_id, next_revision, "worker_queue_cancelled",
                {"worker_state": "cancelled"}, now,
            )
            return task, next_revision

    def record_progress(
        self, task_id: str, owner_id: str, expected_revision: int, *,
        event: str, payload: dict[str, Any],
        idempotency_key: str | None = None,
    ) -> tuple[DevelopmentTask, int]:
        """Persist a bounded, allowlisted runtime checkpoint without changing stage."""
        if event not in {"repair_attempt_completed", "mission_checkpoint", "mission_recovery_blocked"}:
            raise DevelopmentStoreError("progress_event_not_allowlisted")
        if not isinstance(payload, dict) or len(payload) > 16:
            raise DevelopmentStoreError("progress_payload_must_be_a_bounded_object")
        try:
            encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError):
            raise DevelopmentStoreError("progress_payload_must_be_json_safe") from None
        if len(encoded.encode("utf-8")) > 8192:
            raise DevelopmentStoreError("progress_payload_too_large")
        if idempotency_key is not None and (
            not isinstance(idempotency_key, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", idempotency_key)
        ):
            raise DevelopmentStoreError("invalid_progress_idempotency_key")
        payload_digest = hashlib.sha256(
            (event + "\\n" + encoded).encode("utf-8")
        ).hexdigest()
        now = self._now()
        with self._transaction() as connection:
            task, revision = self._load(connection, task_id, owner_id)
            self._validate_revision(expected_revision)
            if idempotency_key is not None:
                prior = connection.execute(
                    "SELECT payload_sha256 FROM development_progress_idempotency "
                    "WHERE task_id = ? AND idempotency_key = ?",
                    (task_id, idempotency_key),
                ).fetchone()
                if prior is not None:
                    if prior["payload_sha256"] != payload_digest:
                        raise DevelopmentTaskConflict("progress_idempotency_key_payload_conflict")
                    return task, revision
            if revision != expected_revision:
                raise DevelopmentTaskConflict("development_task_revision_conflict")
            if task.stage in {
                DevelopmentStage.APPROVED, DevelopmentStage.REJECTED, DevelopmentStage.FAILED,
            }:
                raise DevelopmentTaskConflict("final_development_task_cannot_record_progress")
            next_revision = revision + 1
            cursor = connection.execute(
                "UPDATE development_tasks SET revision = ?, updated_at = ? "
                "WHERE task_id = ? AND owner_id = ? AND revision = ?",
                (next_revision, now, task_id, owner_id, revision),
            )
            if cursor.rowcount != 1:
                raise DevelopmentTaskConflict("development_task_changed_during_progress_checkpoint")
            self._record_event(connection, task_id, next_revision, event, payload, now)
            if idempotency_key is not None:
                connection.execute(
                    "INSERT INTO development_progress_idempotency "
                    "(task_id, idempotency_key, payload_sha256, revision) VALUES (?, ?, ?, ?)",
                    (task_id, idempotency_key, payload_digest, next_revision),
                )
            return task, next_revision

    def events(
        self, task_id: str, owner_id: str, *,
        after_sequence: int = 0, limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Return a bounded, owner-scoped page of append-only audit events."""
        if type(after_sequence) is not int or after_sequence < 0:
            raise DevelopmentStoreError("after_sequence_must_be_non_negative_integer")
        if type(limit) is not int or not 1 <= limit <= 500:
            raise DevelopmentStoreError("event_limit_must_be_between_1_and_500")
        with self._session() as connection:
            self._load(connection, task_id, owner_id)
            rows = connection.execute(
                "SELECT sequence, revision, event, payload_json, created_at "
                "FROM development_events WHERE task_id = ? AND sequence > ? "
                "ORDER BY sequence LIMIT ?",
                (task_id, after_sequence, limit),
            ).fetchall()
            return [
                {
                    "sequence": row["sequence"], "revision": row["revision"],
                    "event": row["event"], "payload": json.loads(row["payload_json"]),
                    "created_at": row["created_at"],
                }
                for row in rows
            ]
