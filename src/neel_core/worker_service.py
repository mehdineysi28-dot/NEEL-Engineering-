"""Standalone bounded Worker service for the safe calculation/text task surface."""
from __future__ import annotations

import math
import os
import signal
import threading
from pathlib import Path

from .worker_runtime import WorkerContext
from .process_supervisor import ProcessSupervisor
from .sandbox import BubblewrapSandbox, SandboxPolicy


def calculate(payload: dict, context: WorkerContext) -> dict:
    if set(payload) != {"action", "a", "b"}:
        raise ValueError("invalid calculation payload")
    action, a, b = payload["action"], payload["a"], payload["b"]
    if action not in {"add", "subtract", "multiply", "divide"}:
        raise ValueError("unsupported calculation action")
    for value in (a, b):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("numeric values required")
        if abs(value) > 1e100 or not math.isfinite(float(value)):
            raise ValueError("numeric values outside supported range")
    if action == "divide" and b == 0:
        raise ValueError("division by zero")
    result = {
        "add": lambda: a + b,
        "subtract": lambda: a - b,
        "multiply": lambda: a * b,
        "divide": lambda: a / b,
    }[action]()
    if not math.isfinite(float(result)):
        raise ValueError("non-finite result")
    return {"result": result, "unit": None, "validation": "basic_arithmetic_only"}


def analyze_text(payload: dict, context: WorkerContext) -> dict:
    if set(payload) != {"text"} or not isinstance(payload["text"], str) or len(payload["text"]) > 20000:
        raise ValueError("invalid text payload")
    value = payload["text"]
    return {"characters": len(value), "words": len(value.split())}


def concrete_volume(payload: dict, context: WorkerContext) -> dict:
    from .engineering_calculations import calculate_rectangular_concrete_volume
    return calculate_rectangular_concrete_volume(payload)


def main() -> None:
    state_dir = Path(os.environ.get("NEEL_STATE_DIR", "/var/lib/neel/queue")).expanduser()
    database_path = Path(os.environ.get("NEEL_QUEUE_DB", "worker.sqlite3")).expanduser()
    if os.environ.get("NEEL_REQUIRE_BUBBLEWRAP") == "1":
        # Opt-in deployment gate only. No untrusted-code operation is registered
        # until a separately reviewed adapter and containment suite exist.
        sandbox = BubblewrapSandbox(
            state_dir,
            SandboxPolicy(allowed_executables=("/usr/bin/true",), timeout_seconds=5),
        )
        sandbox.verify_runtime()

    # The supervisor is PID 1; workers run in child processes and are restarted
    # under a bounded policy if they crash.
    supervisor = ProcessSupervisor(
        workspace_root=state_dir,
        database_relative_path=str(database_path),
        worker_id_prefix=os.environ.get("NEEL_WORKER_ID", "neel-worker"),
        handlers={"calculate": calculate, "analyze_text": analyze_text, "concrete_volume": concrete_volume},
        worker_count=int(os.environ.get("NEEL_WORKER_COUNT", "1")),
        lease_seconds=60,
        poll_interval=0.25,
        max_restarts=3,
        restart_window_seconds=60,
        restart_backoff_seconds=1,
        shutdown_timeout_seconds=10,
        start_method="spawn",
    )
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    supervisor.run_forever(stop, monitor_interval=0.25)


if __name__ == "__main__":
    main()
