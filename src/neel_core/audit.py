"""Append-only JSON Lines audit log."""

import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any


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
        line = json.dumps(entry, ensure_ascii=False, sort_keys=True, default=str)
        with self._lock:
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")
                stream.flush()
