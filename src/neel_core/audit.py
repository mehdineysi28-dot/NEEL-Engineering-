"""Append-only JSON Lines audit log with symlink-safe, process-serialized writes."""

import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX platforms
    fcntl = None


class JsonlAuditLog:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()

    def record(self, event_name: str, **fields: Any) -> None:
        if not isinstance(event_name, str) or not event_name.strip():
            raise ValueError("audit event must be a non-empty string")
        reserved = {"timestamp", "event"}.intersection(fields)
        if reserved:
            raise ValueError("audit fields cannot override reserved keys: " + ", ".join(sorted(reserved)))
        entry = {
            **fields,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event_name,
        }
        line = (json.dumps(entry, ensure_ascii=False, sort_keys=True, default=str) + "\n").encode("utf-8")
        nofollow = getattr(os, "O_NOFOLLOW", None)
        if nofollow is None:
            raise PermissionError("Audit log requires O_NOFOLLOW support")
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | nofollow | getattr(os, "O_CLOEXEC", 0)
        with self._lock:
            fd = os.open(self.path, flags, 0o600)
            locked = False
            try:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    raise PermissionError("Audit log target must be a regular file")
                if fcntl is not None:
                    fcntl.flock(fd, fcntl.LOCK_EX)
                    locked = True
                view = memoryview(line)
                while view:
                    written = os.write(fd, view)
                    if written <= 0:
                        raise OSError("Unable to append complete audit record")
                    view = view[written:]
                os.fsync(fd)
            finally:
                if locked:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)
