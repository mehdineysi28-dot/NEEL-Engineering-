"""Append-only JSON Lines audit log with optional descriptor-safe workspace storage."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from .workspace import WorkspaceGuard


class JsonlAuditLog:
    def __init__(
        self,
        path: str | Path,
        *,
        workspace_guard: "WorkspaceGuard | None" = None,
        max_bytes: int = 10 * 1024 * 1024,
        backup_count: int = 5,
    ) -> None:
        if type(max_bytes) is not int or max_bytes < 0:
            raise ValueError("max_bytes must be a non-negative integer")
        if type(backup_count) is not int or not 1 <= backup_count <= 20:
            raise ValueError("backup_count must be between 1 and 20")
        self._lock = Lock()
        self._workspace_guard = workspace_guard
        self.max_bytes = max_bytes
        self.backup_count = backup_count
        if workspace_guard is None:
            self.path = Path(path)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._relative_path = None
        else:
            candidate = Path(path)
            if candidate.is_absolute():
                try:
                    candidate = candidate.relative_to(workspace_guard.root)
                except ValueError as exc:
                    raise PermissionError("Audit log must be inside the guarded workspace") from exc
            # Validate and create parents through directory descriptors. The returned
            # Path is informational only; writes below use open_file().
            self._relative_path = candidate
            workspace_guard.ensure_parent(candidate)
            self.path = workspace_guard.root / candidate

    def _current_size(self) -> int:
        if self._workspace_guard is None:
            if not self.path.exists():
                return 0
            if self.path.is_symlink():
                raise PermissionError("Audit log path must not be a symlink")
            return self.path.stat().st_size
        if not self.path.exists():
            return 0
        fd = self._workspace_guard.open_file(self._relative_path, os.O_RDONLY)
        try:
            return os.fstat(fd).st_size
        finally:
            os.close(fd)

    def _rotate(self) -> None:
        if self._workspace_guard is None:
            oldest = Path(f"{self.path}.{self.backup_count}")
            if oldest.is_symlink():
                raise PermissionError("Rotated audit log must not be a symlink")
            oldest.unlink(missing_ok=True)
            for index in range(self.backup_count - 1, 0, -1):
                source = Path(f"{self.path}.{index}")
                destination = Path(f"{self.path}.{index + 1}")
                if source.is_symlink():
                    raise PermissionError("Rotated audit log must not be a symlink")
                if source.exists():
                    os.replace(source, destination)
            if self.path.exists():
                os.replace(self.path, Path(f"{self.path}.1"))
            return

        oldest = Path(f"{self._relative_path}.{self.backup_count}")
        self._workspace_guard.unlink_file(oldest, missing_ok=True)
        for index in range(self.backup_count - 1, 0, -1):
            source = Path(f"{self._relative_path}.{index}")
            destination = Path(f"{self._relative_path}.{index + 1}")
            try:
                self._workspace_guard.rename_file(source, destination)
            except FileNotFoundError:
                continue
        try:
            self._workspace_guard.rename_file(
                self._relative_path, Path(f"{self._relative_path}.1")
            )
        except FileNotFoundError:
            pass

    def _rotate_if_needed(self, next_line_bytes: int) -> None:
        if self.max_bytes == 0:
            return
        current_size = self._current_size()
        if current_size and current_size + next_line_bytes > self.max_bytes:
            self._rotate()

    def record(self, event: str, **fields: Any) -> None:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event,
            **fields,
        }
        line = json.dumps(entry, ensure_ascii=False, sort_keys=True, default=str) + "\n"
        with self._lock:
            self._rotate_if_needed(len(line.encode("utf-8")))
            if self._workspace_guard is None:
                with self.path.open("a", encoding="utf-8") as stream:
                    stream.write(line)
                    stream.flush()
                os.chmod(self.path, 0o600)
                return

            fd = self._workspace_guard.open_file(
                self._relative_path,
                os.O_WRONLY | os.O_APPEND | os.O_CREAT,
                0o600,
            )
            try:
                with os.fdopen(fd, "a", encoding="utf-8", closefd=True) as stream:
                    stream.write(line)
                    stream.flush()
            except Exception:
                # fdopen owns the descriptor after it succeeds. If fdopen itself
                # fails, close the raw descriptor before propagating.
                try:
                    os.close(fd)
                except OSError:
                    pass
                raise
