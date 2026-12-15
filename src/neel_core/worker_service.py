"""Standalone bounded Worker service for the safe calculation/text task surface."""
from __future__ import annotations

import math
import os
import signal
import threading
import sys
from pathlib import Path

from .worker_runtime import WorkerContext
from .process_supervisor import ProcessSupervisor
from .sandbox import SandboxPolicy, SandboxUnavailable
from .docker_sandbox import create_sandbox
from .development_agent import PersistedDevelopmentPlanHandler
from .workspace import WorkspaceGuard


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


def _sandbox_policy(*, timeout_seconds: int = 15) -> SandboxPolicy:
    return SandboxPolicy(
        allowed_executables=(sys.executable,),
        timeout_seconds=timeout_seconds,
        memory_limit_bytes=256 * 1024 * 1024,
        cpu_seconds=10,
        max_output_bytes=65536,
        max_processes=8,
        max_open_files=32,
    )


def sandbox_python(payload: dict, context: WorkerContext) -> dict:
    """Execute owner-submitted Python only inside a fail-closed Bubblewrap namespace."""
    if set(payload) != {"code"}:
        raise ValueError("invalid sandbox Python payload")
    code = payload["code"]
    if not isinstance(code, str) or not code.strip() or len(code.encode("utf-8")) > 32768 or "\x00" in code:
        raise ValueError("invalid sandbox Python payload")

    state_dir = Path(os.environ.get("NEEL_STATE_DIR", "/var/lib/neel/queue")).expanduser()
    workspace = Path(os.environ.get("NEEL_SANDBOX_WORKSPACE", str(state_dir / "sandbox"))).expanduser()
    policy = _sandbox_policy()
    backend = os.environ.get("NEEL_SANDBOX_BACKEND", "bubblewrap").strip().lower()
    sandbox = create_sandbox(workspace, policy, backend=backend)
    result = sandbox.run_with_input_files(
        sys.executable,
        ["-I", "-S", "-B", "/workspace/main.py"],
        {"main.py": code.encode("utf-8")},
        cancel_event=context.cancel_event,
    )
    if result.cancelled or context.cancel_event.is_set():
        return {
            "execution": backend,
            "exit_code": -1,
            "stdout": result.stdout.decode("utf-8", "replace"),
            "stderr": result.stderr.decode("utf-8", "replace"),
            "timed_out": False,
            "cancelled": True,
            "output_truncated": result.output_truncated,
            "engineering_review_required": True,
        }
    # Bubblewrap may return exit code 1 instead of raising when the host
    # kernel denies unprivileged user namespaces. Treat this as unavailable
    # isolation, never as an ordinary Python program failure.
    stderr_lower = result.stderr.lower()
    namespace_denied = (
        b"no permissions to create a new namespace" in stderr_lower
        or b"creating new namespace failed" in stderr_lower
    )
    if namespace_denied:
        raise SandboxUnavailable("bubblewrap cannot create the required isolated namespace")
    return {
        "execution": "bubblewrap",
        "exit_code": result.returncode,
        "stdout": result.stdout.decode("utf-8", "replace"),
        "stderr": result.stderr.decode("utf-8", "replace"),
        "timed_out": result.timed_out,
        "output_truncated": result.output_truncated,
        "engineering_review_required": True,
    }


def main() -> None:
    state_dir = Path(os.environ.get("NEEL_STATE_DIR", "/var/lib/neel/queue")).expanduser()
    database_path = Path(os.environ.get("NEEL_QUEUE_DB", "worker.sqlite3")).expanduser()
    sandbox_enabled = os.environ.get("NEEL_ENABLE_SANDBOX_PYTHON", "0").strip() == "1"
    require_sandbox = os.environ.get("NEEL_REQUIRE_SANDBOX", os.environ.get("NEEL_REQUIRE_BUBBLEWRAP", "0")).strip() == "1"
    if sandbox_enabled or require_sandbox:
        workspace = Path(
            os.environ.get("NEEL_SANDBOX_WORKSPACE", str(state_dir / "sandbox"))
        ).expanduser()
        backend = os.environ.get("NEEL_SANDBOX_BACKEND", "bubblewrap")
        preflight = create_sandbox(
            workspace,
            _sandbox_policy(timeout_seconds=8),
            backend=backend,
        )
        preflight.verify_runtime(sys.executable)

    # The supervisor is PID 1; workers run in child processes and are restarted
    # under a bounded policy if they crash.
    supervisor = ProcessSupervisor(
        workspace_root=state_dir,
        database_relative_path=str(database_path),
        worker_id_prefix=os.environ.get("NEEL_WORKER_ID", "neel-worker"),
        handlers={
            "calculate": calculate,
            "analyze_text": analyze_text,
            "concrete_volume": concrete_volume,
            "development_plan": PersistedDevelopmentPlanHandler(
                str((WorkspaceGuard(state_dir).root / "development.sqlite3").resolve()),
                str((WorkspaceGuard(state_dir).root / "development-artifacts").resolve()),
            ),
            **({"sandbox_python": sandbox_python}
               if os.environ.get("NEEL_ENABLE_SANDBOX_PYTHON", "0").strip() == "1"
               else {}),
        },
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
