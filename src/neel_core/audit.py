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
    ) -> None:
        self._lock = Lock()
        self._workspace_guard = workspace_guard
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

    def record(self, event: str, **fields: Any) -> None:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event,
            **fields,
        }
        line = json.dumps(entry, ensure_ascii=False, sort_keys=True, default=str) + "\n"
        with self._lock:
            if self._workspace_guard is None:
                with self.path.open("a", encoding="utf-8") as stream:
                    stream.write(line)
                    stream.flush()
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
