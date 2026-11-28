import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock

from neel_core.process_supervisor import ProcessSupervisor
from neel_core.workspace import WorkspaceGuard
from neel_core.worker_queue import PersistentTaskQueue, QueueStore


def _supervisor_echo(payload, context):
    return {"ok": True}


def _supervisor_wait_for_shutdown(payload, context):
    Path(payload["started_path"]).write_text("started", encoding="utf-8")
    context.cancel_event.wait(timeout=10)
    return {"cancelled": context.cancel_event.is_set()}


class ProcessSupervisorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "workspace"
        self.root.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def make_supervisor(self, **kwargs):
        defaults = dict(
            workspace_root=self.root,
            database_relative_path="state/worker.sqlite3",
            worker_id_prefix="supervisor-test",
            handlers={"echo": _supervisor_echo},
            worker_count=1,
            poll_interval=0.05,
            restart_backoff_seconds=1,
            shutdown_timeout_seconds=2,
        )
        defaults.update(kwargs)
        return ProcessSupervisor(**defaults)

    def test_start_and_graceful_stop_real_spawn_process(self):
        supervisor = self.make_supervisor()
        supervisor.start()
        try:
            pids = supervisor.worker_pids
            self.assertEqual(len(pids), 1)
            self.assertIsNotNone(pids[0])
            time.sleep(0.25)
            self.assertTrue(supervisor._processes[0].is_alive())
        finally:
            supervisor.stop()
        self.assertEqual(supervisor.worker_pids, {})
        self.assertFalse(supervisor._started)

    def test_active_task_is_requeued_before_supervisor_shutdown_deadline(self):
        guard = WorkspaceGuard(self.root)
        store = QueueStore("state/worker.sqlite3", workspace_guard=guard)
        queue = PersistentTaskQueue(store)
        started_path = self.root / "handler-started.txt"
        task_id = "supervisor-shutdown-01"
        queue.enqueue(
            task_id,
            {"operation": "wait", "payload": {"started_path": str(started_path)}},
            now=int(time.time()),
        )
        supervisor = self.make_supervisor(
            handlers={"wait": _supervisor_wait_for_shutdown},
            lease_seconds=60,
            shutdown_timeout_seconds=2,
        )
        supervisor.start()
        try:
            deadline = time.monotonic() + 5
            while not started_path.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(started_path.exists(), "Worker handler did not start")
            started = time.monotonic()
            supervisor.stop()
            elapsed = time.monotonic() - started
        finally:
            supervisor.stop()

        task = queue.get(task_id)
        self.assertLess(elapsed, 2)
        self.assertEqual(task["state"], "queued")
        self.assertEqual(task["error_code"], "worker_shutdown")
        self.assertIsNone(task["worker_id"])
        self.assertIsNone(task["result"])

    def test_monitor_schedules_then_performs_restart_after_backoff(self):
        supervisor = self.make_supervisor(restart_backoff_seconds=5)
        supervisor._started = True
        dead = Mock()
        dead.is_alive.return_value = False
        supervisor._processes[0] = dead
        supervisor._spawn = Mock()
        first = supervisor.monitor_once(now=100)
        self.assertEqual(first["restarted"], [])
        self.assertEqual(supervisor._next_restart_at[0], 105)
        supervisor._spawn.assert_not_called()
        before = supervisor.monitor_once(now=104)
        self.assertEqual(before["restarted"], [])
        supervisor._spawn.assert_not_called()
        due = supervisor.monitor_once(now=105)
        self.assertEqual(due["restarted"], [0])
        supervisor._spawn.assert_called_once_with(0)
        self.assertEqual(supervisor._next_restart_at[0], 0)

    def test_restart_budget_exhaustion_disables_slot(self):
        supervisor = self.make_supervisor(max_restarts=1, restart_backoff_seconds=0)
        supervisor._started = True
        dead = Mock()
        dead.is_alive.return_value = False
        supervisor._processes[0] = dead
        supervisor._spawn = Mock()
        first = supervisor.monitor_once(now=100)
        self.assertEqual(first["restarted"], [0])
        dead2 = Mock()
        dead2.is_alive.return_value = False
        supervisor._processes[0] = dead2
        second = supervisor.monitor_once(now=101)
        self.assertEqual(second["exhausted"], [0])
        supervisor._spawn.assert_called_once_with(0)
        self.assertEqual(supervisor.exhausted_slots, (0,))

    def test_invalid_supervisor_limits_are_rejected(self):
        with self.assertRaises(ValueError):
            self.make_supervisor(worker_count=0)
        with self.assertRaises(ValueError):
            self.make_supervisor(max_restarts=-1)
        with self.assertRaises(ValueError):
            self.make_supervisor(database_relative_path="../outside.sqlite3")
        with self.assertRaises(ValueError):
            self.make_supervisor(handlers={"not-picklable": lambda p, c: {}})


if __name__ == "__main__":
    unittest.main()
