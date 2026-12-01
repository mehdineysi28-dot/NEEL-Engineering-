"""Environment-driven NEEL Bridge application factory."""

import os
from pathlib import Path

from .audit import JsonlAuditLog
from .bridge import BridgeStore, NEELBridge
from .engine import TaskEngine
from .security import ApprovalAuthority
from .task_queue import TaskQueue
from .worker import TaskWorker


def build_bridge_from_environment() -> NEELBridge:
    """Build a configured bridge; secrets are read only from environment."""
    owner_id = os.environ.get("NEEL_OWNER_ID", "").strip()
    approval_hex = os.environ.get("NEEL_APPROVAL_SECRET_HEX", "").strip()
    state_dir = Path(os.environ.get("NEEL_STATE_DIR", "./neel-state")).expanduser()
    if not owner_id:
        raise RuntimeError("NEEL_OWNER_ID is required")
    try:
        approval_secret = bytes.fromhex(approval_hex)
    except ValueError as exc:
        raise RuntimeError("NEEL_APPROVAL_SECRET_HEX must be valid hexadecimal") from exc
    if len(approval_secret) < 32:
        raise RuntimeError("NEEL_APPROVAL_SECRET_HEX must decode to at least 32 bytes")

    audit = JsonlAuditLog(state_dir / "audit.jsonl")
    store = BridgeStore(os.environ.get("NEEL_BRIDGE_DB", str(state_dir / "bridge.sqlite3")))
    engine = TaskEngine(
        audit,
        owner_id=owner_id,
        approval_authority=ApprovalAuthority(
            approval_secret, replay_db_path=state_dir / "approval_replay.sqlite3"
        ),
    )
    task_queue = TaskQueue(state_dir / "tasks.sqlite3")
    app = NEELBridge.from_environment(engine, store, audit)
    app.task_queue = task_queue
    app.task_worker = TaskWorker(
        task_queue, engine, audit,
        worker_id=os.environ.get("NEEL_WORKER_ID", f"neel-worker-{os.getpid()}"),
    )
    return app
