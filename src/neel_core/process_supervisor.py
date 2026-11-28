"""Bounded process supervision for trusted, allowlisted Worker handlers.

The supervisor starts only the package's fixed WorkerRuntime entrypoint. Handler
callables must be importable/pickleable under multiprocessing's spawn method.
This is process lifecycle management, not an OS security sandbox.
"""
from __future__ import annotations

import multiprocessing
import pickle
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .bridge import BridgeStore
from .worker_queue import PersistentTaskQueue
from .worker_runtime import Handler, WorkerRuntime
from .workspace import WorkspaceGuard


def _worker_process_main(
    workspace_root: str,
    database_relative_path: str,
    worker_id: str,
    handlers: dict[str, Handler],
    lease_seconds: int,
    poll_interval: float,
    stop_event: Any,
) -> None:
    guard = WorkspaceGuard(Path(workspace_root))
    store = BridgeStore(database_relative_path, workspace_guard=guard)
    queue = PersistentTaskQueue(store, default_lease_seconds=lease_seconds)
    runtime = WorkerRuntime(
        queue, worker_id, handlers,
        lease_seconds=lease_seconds, poll_interval=poll_interval,
    )
    runtime.run_forever(stop_event)


class ProcessSupervisor:
    """Maintain a fixed pool of Worker processes with bounded restart policy."""

    def __init__(
        self,
        workspace_root: str | Path,
        database_relative_path: str,
        worker_id_prefix: str,
        handlers: dict[str, Handler],
        *,
        worker_count: int = 1,
        lease_seconds: int = 60,
        poll_interval: float = 0.5,
        max_restarts: int = 3,
        restart_window_seconds: int = 60,
        restart_backoff_seconds: float = 0.5,
        shutdown_timeout_seconds: float = 10,
        start_method: str = "spawn",
    ) -> None:
        from .worker_queue import PersistentTaskQueue
        PersistentTaskQueue._validate_id(worker_id_prefix, "worker_id_prefix")
        if not isinstance(database_relative_path, str) or not database_relative_path:
            raise ValueError("database_relative_path must be a non-empty workspace-relative path")
        db_path = Path(database_relative_path)
        if db_path.is_absolute() or ".." in db_path.parts:
            raise ValueError("database_relative_path must stay inside the workspace")
        if isinstance(worker_count, bool) or not isinstance(worker_count, int) or not 1 <= worker_count <= 32:
            raise ValueError("worker_count must be between 1 and 32")
        if isinstance(max_restarts, bool) or not isinstance(max_restarts, int) or not 0 <= max_restarts <= 100:
            raise ValueError("max_restarts must be between 0 and 100")
        if isinstance(restart_window_seconds, bool) or not isinstance(restart_window_seconds, int) or restart_window_seconds < 1:
            raise ValueError("restart_window_seconds must be a positive integer")
        if isinstance(restart_backoff_seconds, bool) or not isinstance(restart_backoff_seconds, (int, float)) or not 0 <= restart_backoff_seconds <= 300:
            raise ValueError("restart_backoff_seconds must be between 0 and 300 seconds")
        if isinstance(shutdown_timeout_seconds, bool) or not isinstance(shutdown_timeout_seconds, (int, float)) or not 0.05 <= shutdown_timeout_seconds <= 300:
            raise ValueError("shutdown_timeout_seconds must be between 0.05 and 300 seconds")
        if start_method not in multiprocessing.get_all_start_methods():
            raise ValueError("unsupported multiprocessing start method")
        if not isinstance(handlers, dict) or not handlers:
            raise ValueError("at least one registered handler is required")
        try:
            pickle.dumps(handlers)
        except Exception as exc:
            raise ValueError("handlers must be importable/pickleable for spawn workers") from exc

        self.workspace_root = str(Path(workspace_root).expanduser().resolve())
        self.database_relative_path = database_relative_path
        self.worker_id_prefix = worker_id_prefix
        self.handlers = dict(handlers)
        self.worker_count = worker_count
        self.lease_seconds = lease_seconds
        self.poll_interval = poll_interval
        self.max_restarts = max_restarts
        self.restart_window_seconds = restart_window_seconds
        self.restart_backoff_seconds = float(restart_backoff_seconds)
        self.shutdown_timeout_seconds = float(shutdown_timeout_seconds)
        self.context = multiprocessing.get_context(start_method)
        self.stop_event = self.context.Event()
        self._processes: dict[int, Any] = {}
        self._restart_times: dict[int, list[float]] = {i: [] for i in range(worker_count)}
        self._next_restart_at: dict[int, float] = {i: 0.0 for i in range(worker_count)}
        self._lock = threading.RLock()
        self._started = False
        self._exhausted_slots: set[int] = set()

    def _worker_id(self, slot: int) -> str:
        suffix = f"-{slot:02d}"
        candidate = self.worker_id_prefix[:128-len(suffix)] + suffix
        return candidate

    def _spawn(self, slot: int) -> None:
        process = self.context.Process(
            target=_worker_process_main,
            name=f"neel-worker-{slot:02d}",
            args=(
                self.workspace_root, self.database_relative_path,
                self._worker_id(slot), self.handlers, self.lease_seconds,
                self.poll_interval, self.stop_event,
            ),
        )
        process.start()
        self._processes[slot] = process

    def start(self) -> None:
        with self._lock:
            if self._started:
                raise RuntimeError("supervisor is already started")
            self.stop_event.clear()
            self._started = True
            try:
                for slot in range(self.worker_count):
                    self._spawn(slot)
            except Exception:
                self.stop_event.set()
                self._shutdown_processes()
                self._started = False
                raise

    def monitor_once(self, *, now: float | None = None) -> dict[str, Any]:
        current = time.monotonic() if now is None else now
        restarted: list[int] = []
        exhausted: list[int] = []
        with self._lock:
            if not self._started or self.stop_event.is_set():
                return {"restarted": restarted, "exhausted": exhausted}
            for slot in range(self.worker_count):
                process = self._processes.get(slot)
                if process is not None and process.is_alive():
                    continue
                if process is not None:
                    process.join(timeout=0)
                    self._processes.pop(slot, None)
                if slot in self._exhausted_slots:
                    continue
                scheduled = self._next_restart_at[slot]
                if scheduled:
                    if current < scheduled:
                        continue
                    self._next_restart_at[slot] = 0.0
                    self._spawn(slot)
                    restarted.append(slot)
                    continue
                recent = [t for t in self._restart_times[slot] if current - t <= self.restart_window_seconds]
                self._restart_times[slot] = recent
                if len(recent) >= self.max_restarts:
                    self._exhausted_slots.add(slot)
                    exhausted.append(slot)
                    continue
                self._restart_times[slot].append(current)
                if self.restart_backoff_seconds:
                    self._next_restart_at[slot] = current + self.restart_backoff_seconds
                    continue
                self._spawn(slot)
                restarted.append(slot)
        return {"restarted": restarted, "exhausted": exhausted}

    def run_forever(self, stop_event: threading.Event, *, monitor_interval: float = 0.25) -> None:
        if isinstance(monitor_interval, bool) or not isinstance(monitor_interval, (int, float)) or not 0.05 <= monitor_interval <= 10:
            raise ValueError("monitor_interval must be between 0.05 and 10 seconds")
        if not self._started:
            self.start()
        while not stop_event.wait(monitor_interval):
            self.monitor_once()
        self.stop()

    def _shutdown_processes(self) -> None:
        for process in list(self._processes.values()):
            process.join(timeout=self.shutdown_timeout_seconds)
        for process in list(self._processes.values()):
            if process.is_alive():
                process.terminate()
        for process in list(self._processes.values()):
            process.join(timeout=2)
            if process.is_alive() and hasattr(process, "kill"):
                process.kill()
                process.join(timeout=2)
        self._processes.clear()

    def stop(self) -> None:
        with self._lock:
            if not self._started:
                return
            self.stop_event.set()
            self._shutdown_processes()
            self._started = False

    @property
    def worker_pids(self) -> dict[int, int | None]:
        return {slot: process.pid for slot, process in self._processes.items()}

    @property
    def exhausted_slots(self) -> tuple[int, ...]:
        return tuple(sorted(self._exhausted_slots))
