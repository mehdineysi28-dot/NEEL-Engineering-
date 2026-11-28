"""Owner-scoped quarantine storage for untrusted engineering uploads."""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import stat
import unicodedata
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from .workspace import WorkspaceGuard


MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_OWNER_FILES = 50
MAX_OWNER_STORAGE_BYTES = 100 * 1024 * 1024
_FILE_ID = re.compile(r"^[0-9a-f]{32}$")
_TYPES = {
    "pdf": ("application/pdf", b"%PDF-"),
    "png": ("image/png", b"\x89PNG\r\n\x1a\n"),
    "jpg": ("image/jpeg", b"\xff\xd8\xff"),
    "webp": ("image/webp", b"RIFF"),
}


class FileStoreError(ValueError):
    pass


def _detect_type(data: bytes) -> tuple[str, str]:
    if data.startswith(_TYPES["pdf"][1]):
        return "application/pdf", ".pdf"
    if data.startswith(_TYPES["png"][1]):
        return "image/png", ".png"
    if data.startswith(_TYPES["jpg"][1]):
        return "image/jpeg", ".jpg"
    if len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    raise FileStoreError("file content is not a supported PDF or image")


def _safe_display_name(value: str) -> str:
    if not isinstance(value, str):
        raise FileStoreError("filename is invalid")
    value = unicodedata.normalize("NFKC", value).replace("\\", "/").split("/")[-1]
    value = "".join(ch for ch in value if ch.isprintable() and ch not in "\r\n\x00")
    value = value.strip(" .")
    if not value:
        value = "uploaded-file"
    return value[:180]


class SecureFileStore:
    """Stores uploads outside the web root with opaque names and owner checks."""

    def __init__(self, root: str | Path):
        requested = Path(root).expanduser()
        if requested.exists() and requested.is_symlink():
            raise PermissionError("file store root must not be a symlink")
        requested.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root = requested.resolve()
        self.guard = WorkspaceGuard(self.root)
        self.root = self.guard.root
        self.objects = self.guard.ensure_directory("objects", mode=0o700)
        self.db_path = self.root / "files.sqlite3"
        fd = self.guard.open_file("files.sqlite3", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        with closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("""CREATE TABLE IF NOT EXISTS files(
                id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, storage_name TEXT NOT NULL UNIQUE,
                original_name TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER NOT NULL,
                sha256 TEXT NOT NULL, status TEXT NOT NULL, created_at INTEGER NOT NULL,
                project_id TEXT
            )""")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(files)")}
            if "project_id" not in columns:
                db.execute("ALTER TABLE files ADD COLUMN project_id TEXT")
            db.execute("CREATE INDEX IF NOT EXISTS files_owner ON files(owner_id, created_at)")
            db.execute("CREATE INDEX IF NOT EXISTS files_owner_project ON files(owner_id, project_id, created_at)")

    def _connect(self):
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=10000")
        return db

    def save(self, owner_id: str, filename: str, content: bytes, *, now: int, project_id: str | None = None) -> dict:
        if not owner_id or not isinstance(content, bytes) or not 1 <= len(content) <= MAX_FILE_BYTES:
            raise FileStoreError("file is empty or exceeds the 20 MiB limit")
        mime, extension = _detect_type(content)
        display_name = _safe_display_name(filename)
        file_id = uuid4().hex
        storage_name = file_id + extension
        path = self.objects / storage_name
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = self.guard.open_file(Path("objects") / storage_name, flags, 0o600)
        try:
            with os.fdopen(fd, "wb", closefd=True) as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
        except Exception:
            try:
                self.guard.unlink_file(Path("objects") / storage_name, missing_ok=True)
            finally:
                raise
        digest = hashlib.sha256(content).hexdigest()
        try:
            with closing(self._connect()) as db:
                db.execute("BEGIN IMMEDIATE")
                usage = db.execute(
                    "SELECT COUNT(*), COALESCE(SUM(size),0) FROM files WHERE owner_id=?",
                    (owner_id,),
                ).fetchone()
                if usage[0] >= MAX_OWNER_FILES or int(usage[1]) + len(content) > MAX_OWNER_STORAGE_BYTES:
                    db.rollback()
                    self.guard.unlink_file(Path("objects") / storage_name, missing_ok=True)
                    raise FileStoreError("owner file storage quota exceeded")
                db.execute(
                    """INSERT INTO files(
                        id,owner_id,storage_name,original_name,mime,size,sha256,status,created_at,project_id
                    ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (file_id, owner_id, storage_name, display_name, mime,
                     len(content), digest, "quarantined", int(now), project_id),
                )
                db.commit()
        except Exception:
            self.guard.unlink_file(Path("objects") / storage_name, missing_ok=True)
            raise
        return {"id": file_id, "name": display_name, "mime": mime,
                "size": len(content), "sha256": digest, "status": "quarantined",
                "project_id": project_id}

    def list_for_owner(self, owner_id: str, project_id: str | None = None) -> list[dict]:
        with closing(self._connect()) as db:
            if project_id is None:
                rows = db.execute(
                    """SELECT id,original_name,mime,size,sha256,status,created_at,project_id
                       FROM files WHERE owner_id=? ORDER BY created_at DESC""",
                    (owner_id,),
                ).fetchall()
            else:
                rows = db.execute(
                    """SELECT id,original_name,mime,size,sha256,status,created_at,project_id
                       FROM files WHERE owner_id=? AND project_id=? ORDER BY created_at DESC""",
                    (owner_id, project_id),
                ).fetchall()
        return [{"id":r["id"],"name":r["original_name"],"mime":r["mime"],
                 "size":r["size"],"sha256":r["sha256"],"status":r["status"],
                 "created_at":r["created_at"],"project_id":r["project_id"]} for r in rows]

    def read_for_owner(self, owner_id: str, file_id: str) -> tuple[dict, bytes]:
        if not _FILE_ID.fullmatch(file_id or ""):
            raise FileStoreError("file id is invalid")
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM files WHERE id=? AND owner_id=?", (file_id, owner_id)
            ).fetchone()
        if row is None:
            raise FileNotFoundError("file not found")
        path = self.objects / row["storage_name"]
        if path.parent != self.objects or path.name != row["storage_name"]:
            raise PermissionError("stored path is invalid")
        fd = self.guard.open_file(Path("objects") / row["storage_name"], os.O_RDONLY)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size != row["size"] or info.st_size > MAX_FILE_BYTES:
                raise PermissionError("stored file failed integrity checks")
            chunks, remaining = [], MAX_FILE_BYTES + 1
            while remaining:
                chunk = os.read(fd, min(65536, remaining))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            content = b"".join(chunks)
        finally:
            os.close(fd)
        if len(content) != row["size"] or hashlib.sha256(content).hexdigest() != row["sha256"]:
            raise PermissionError("stored file integrity check failed")
        meta = {"id":row["id"],"name":row["original_name"],"mime":row["mime"],
                "size":row["size"],"sha256":row["sha256"],"status":row["status"],
                "project_id":row["project_id"]}
        return meta, content

    def delete_for_owner(self, owner_id: str, file_id: str) -> bool:
        if not _FILE_ID.fullmatch(file_id or ""):
            raise FileStoreError("file id is invalid")
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT storage_name FROM files WHERE id=? AND owner_id=?", (file_id, owner_id)
            ).fetchone()
            if row is None:
                return False
            db.execute("DELETE FROM files WHERE id=? AND owner_id=?", (file_id, owner_id))
            db.commit()
        path = self.objects / row["storage_name"]
        if path.parent != self.objects:
            raise PermissionError("stored path is invalid")
        self.guard.unlink_file(Path("objects") / row["storage_name"], missing_ok=True)
        return True
