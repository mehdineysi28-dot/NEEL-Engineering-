"""Owner- and project-isolated SQLite memory for NEEL.

This module stores provenance-bearing records only. It does not retrieve data
across projects, execute document content, or treat model inferences as facts.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
import time
from contextlib import closing
from pathlib import Path

from .workspace import WorkspaceGuard
from typing import Any, Callable
from uuid import uuid4


_STATUSES = frozenset({"proposed", "confirmed", "disputed", "superseded", "withdrawn"})
_KINDS = frozenset({
    "project_fact", "design_decision", "observation", "assumption",
    "calculation", "document_reference", "task_state",
})
_SOURCES = frozenset({
    "user_confirmed", "document_extracted", "measured", "calculated", "model_inferred",
})
_KEY_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,160}$")
_MAX_JSON_BYTES = 64 * 1024


class ProjectMemoryError(ValueError):
    """Invalid or unauthorized project-memory operation."""


class ProjectMemoryStore:
    """SQLite store with composite owner/project authorization on every query."""

    def __init__(self, path: str | Path, *, clock: Callable[[], float] = time.time):
        requested = Path(path).expanduser()
        self.workspace_guard = WorkspaceGuard(requested.parent)
        self.path = self.workspace_guard.root / requested.name
        fd = self.workspace_guard.open_file(
            requested.name, os.O_CREAT | os.O_RDWR, 0o600
        )
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise PermissionError("memory database must be a regular file")
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        self.clock = clock
        with closing(self.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS projects(
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    PRIMARY KEY(owner_id, project_id),
                    UNIQUE(project_id)
                );
                CREATE TABLE IF NOT EXISTS memory_records(
                    record_id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    record_key TEXT NOT NULL,
                    value_json TEXT NOT NULL,
                    unit TEXT,
                    source_type TEXT NOT NULL,
                    source_ref TEXT,
                    confidence REAL,
                    status TEXT NOT NULL,
                    schema_version INTEGER NOT NULL DEFAULT 1,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    FOREIGN KEY(owner_id, project_id)
                        REFERENCES projects(owner_id, project_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS memory_scope_key
                    ON memory_records(owner_id, project_id, record_key, status);
                CREATE INDEX IF NOT EXISTS memory_scope_kind
                    ON memory_records(owner_id, project_id, kind, updated_at);
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=FULL;
            """)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @staticmethod
    def _identity(value: object, field: str) -> str:
        if not isinstance(value, str) or not value.strip() or len(value) > 160:
            raise ProjectMemoryError(f"{field} must be a non-empty string of at most 160 characters")
        return value.strip()

    def create_project(self, owner_id: str, project_id: str) -> dict:
        owner_id = self._identity(owner_id, "owner_id")
        project_id = self._identity(project_id, "project_id")
        now = int(self.clock())
        with closing(self.connect()) as db:
            try:
                db.execute(
                    "INSERT INTO projects(owner_id,project_id,created_at) VALUES(?,?,?)",
                    (owner_id, project_id, now),
                )
                db.commit()
            except sqlite3.IntegrityError:
                db.rollback()
                raise ProjectMemoryError("project id already exists or is not available to this owner") from None
        return {"owner_id": owner_id, "project_id": project_id, "created_at": now}

    def list_projects(self, owner_id: str, *, limit: int = 100) -> list[dict]:
        owner_id = self._identity(owner_id, "owner_id")
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ProjectMemoryError("limit must be between 1 and 500")
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT owner_id,project_id,created_at FROM projects WHERE owner_id=? ORDER BY created_at DESC, project_id LIMIT ?",
                (owner_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def project_exists(self, owner_id: str, project_id: str) -> bool:
        owner_id = self._identity(owner_id, "owner_id")
        project_id = self._identity(project_id, "project_id")
        with closing(self.connect()) as db:
            return self._project_exists(db, owner_id, project_id)

    @staticmethod
    def _project_exists(db: sqlite3.Connection, owner_id: str, project_id: str) -> bool:
        return db.execute(
            "SELECT 1 FROM projects WHERE owner_id=? AND project_id=?",
            (owner_id, project_id),
        ).fetchone() is not None

    def add_record(
        self, owner_id: str, project_id: str, *, kind: str, key: str,
        value: Any, source_type: str, source_ref: str | None = None,
        unit: str | None = None, confidence: float | None = None,
        status: str | None = None,
    ) -> dict:
        owner_id = self._identity(owner_id, "owner_id")
        project_id = self._identity(project_id, "project_id")
        key = self._identity(key, "key")
        if not _KEY_RE.fullmatch(key):
            raise ProjectMemoryError("key contains unsupported characters")
        if not isinstance(kind, str) or kind not in _KINDS:
            raise ProjectMemoryError("unsupported memory kind")
        if not isinstance(source_type, str) or source_type not in _SOURCES:
            raise ProjectMemoryError("unsupported source type")
        if source_ref is not None:
            source_ref = self._identity(source_ref, "source_ref")
        if unit is not None:
            unit = self._identity(unit, "unit")
        if confidence is not None and (type(confidence) not in (int, float) or not 0 <= confidence <= 1):
            raise ProjectMemoryError("confidence must be between 0 and 1")
        if status is None:
            status = "confirmed" if source_type == "user_confirmed" else "proposed"
        if not isinstance(status, str) or status not in _STATUSES:
            raise ProjectMemoryError("unsupported record status")
        if status == "confirmed" and source_type != "user_confirmed":
            raise ProjectMemoryError("only explicitly user-confirmed records can be confirmed")
        try:
            value_json = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError):
            raise ProjectMemoryError("value must be valid JSON data") from None
        if len(value_json.encode("utf-8")) > _MAX_JSON_BYTES:
            raise ProjectMemoryError("record value exceeds the 64 KiB limit")
        now, record_id = int(self.clock()), uuid4().hex
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            if not self._project_exists(db, owner_id, project_id):
                db.rollback()
                raise ProjectMemoryError("project not found")
            db.execute("""
                INSERT INTO memory_records(
                    record_id,owner_id,project_id,kind,record_key,value_json,unit,
                    source_type,source_ref,confidence,status,schema_version,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,1,?,?)
            """, (
                record_id, owner_id, project_id, kind, key, value_json, unit,
                source_type, source_ref, confidence, status, now, now,
            ))
            db.commit()
        return self.get_record(owner_id, project_id, record_id)

    def get_record(self, owner_id: str, project_id: str, record_id: str) -> dict:
        owner_id = self._identity(owner_id, "owner_id")
        project_id = self._identity(project_id, "project_id")
        record_id = self._identity(record_id, "record_id")
        with closing(self.connect()) as db:
            row = db.execute("""
                SELECT * FROM memory_records
                WHERE owner_id=? AND project_id=? AND record_id=?
            """, (owner_id, project_id, record_id)).fetchone()
        if row is None:
            raise ProjectMemoryError("record not found")
        return self._decode(row)

    @staticmethod
    def _decode(row: sqlite3.Row) -> dict:
        return {
            "record_id": row["record_id"], "owner_id": row["owner_id"],
            "project_id": row["project_id"], "kind": row["kind"],
            "key": row["record_key"], "value": json.loads(row["value_json"]),
            "unit": row["unit"], "source_type": row["source_type"],
            "source_ref": row["source_ref"], "confidence": row["confidence"],
            "status": row["status"], "schema_version": row["schema_version"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
        }

    def list_records(
        self, owner_id: str, project_id: str, *,
        kind: str | None = None, statuses: tuple[str, ...] = ("confirmed", "proposed", "disputed"),
        limit: int = 100,
    ) -> list[dict]:
        owner_id = self._identity(owner_id, "owner_id")
        project_id = self._identity(project_id, "project_id")
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ProjectMemoryError("limit must be between 1 and 500")
        if not isinstance(statuses, tuple) or any(not isinstance(s, str) or s not in _STATUSES for s in statuses):
            raise ProjectMemoryError("invalid statuses")
        if kind is not None and (not isinstance(kind, str) or kind not in _KINDS):
            raise ProjectMemoryError("unsupported memory kind")
        placeholders = ",".join("?" for _ in statuses)
        if not statuses:
            return []
        sql = "SELECT * FROM memory_records WHERE owner_id=? AND project_id=? AND status IN (" + placeholders + ")"
        args: list[Any] = [owner_id, project_id, *statuses]
        if kind is not None:
            sql += " AND kind=?"
            args.append(kind)
        sql += " ORDER BY updated_at DESC, record_id LIMIT ?"
        args.append(limit)
        with closing(self.connect()) as db:
            rows = db.execute(sql, args).fetchall()
        return [self._decode(row) for row in rows]

    def set_status(self, owner_id: str, project_id: str, record_id: str, status: str) -> dict:
        owner_id = self._identity(owner_id, "owner_id")
        project_id = self._identity(project_id, "project_id")
        if status not in _STATUSES:
            raise ProjectMemoryError("unsupported record status")
        now = int(self.clock())
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT source_type FROM memory_records
                WHERE owner_id=? AND project_id=? AND record_id=?
            """, (owner_id, project_id, record_id)).fetchone()
            if row is None:
                db.rollback()
                raise ProjectMemoryError("record not found")
            if row["source_type"] != "user_confirmed" and status == "confirmed":
                db.rollback()
                raise ProjectMemoryError("only explicitly user-confirmed records can be confirmed")
            db.execute("""
                UPDATE memory_records SET status=?,updated_at=?
                WHERE owner_id=? AND project_id=? AND record_id=?
            """, (status, now, owner_id, project_id, record_id))
            db.commit()
        return self.get_record(owner_id, project_id, record_id)

    def search(self, owner_id: str, project_id: str, query: str, *, limit: int = 50) -> list[dict]:
        owner_id = self._identity(owner_id, "owner_id")
        project_id = self._identity(project_id, "project_id")
        if not isinstance(query, str) or not query.strip() or len(query) > 160:
            raise ProjectMemoryError("query must contain 1 to 160 characters")
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ProjectMemoryError("limit must be between 1 and 200")
        pattern = "%" + query.strip().replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
        with closing(self.connect()) as db:
            rows = db.execute("""
                SELECT * FROM memory_records
                WHERE owner_id=? AND project_id=?
                  AND status IN ('confirmed','proposed','disputed')
                  AND (record_key LIKE ? ESCAPE '!' OR value_json LIKE ? ESCAPE '!')
                ORDER BY CASE status WHEN 'confirmed' THEN 0 WHEN 'disputed' THEN 1 ELSE 2 END,
                         updated_at DESC
                LIMIT ?
            """, (owner_id, project_id, pattern, pattern, limit)).fetchall()
        return [self._decode(row) for row in rows]

    def delete_project(self, owner_id: str, project_id: str) -> bool:
        owner_id = self._identity(owner_id, "owner_id")
        project_id = self._identity(project_id, "project_id")
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute(
                "DELETE FROM projects WHERE owner_id=? AND project_id=?",
                (owner_id, project_id),
            )
            db.commit()
        return cursor.rowcount == 1
