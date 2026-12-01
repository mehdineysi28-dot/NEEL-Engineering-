import tempfile
import unittest
from pathlib import Path

from neel_core import ApprovalAuthority, JsonlAuditLog, Task, TaskEngine, TaskQueue, TaskStatus
from neel_core.worker import TaskWorker


class TaskWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.now = [1000]
        self.queue = TaskQueue(self.root / "tasks.sqlite3", clock=lambda: self.now[0])
        self.audit = JsonlAuditLog(self.root / "audit.jsonl")
        self.authority = ApprovalAuthority(b"x" * 32, replay_db_path=self.root / "approval-replay.sqlite3")
        self.engine = TaskEngine(self.audit, owner_id="owner", approval_authority=self.authority)
        self.worker = TaskWorker(self.queue, self.engine, self.audit, "worker-test")

    def tearDown(self):
        self.temp.cleanup()

    def test_worker_executes_allowlisted_calculation_and_persists_result(self):
        task = Task("Add", "calculate", {"action": "add", "a": 2, "b": 3})
        self.queue.enqueue(task)
        self.assertTrue(self.worker.run_once())
        stored = self.queue.get(task.task_id)
        self.assertEqual(stored.status, "succeeded")
        self.assertEqual(stored.result_json, '{"result":5}')
        events = self.audit.path.read_text(encoding="utf-8")
        self.assertIn("worker_task_claimed", events)
        self.assertIn("worker_task_completed", events)

    def test_worker_rejects_unregistered_operation_after_owner_approval(self):
        task = Task("Unknown", "shell", {"command": "unsafe"})
        self.queue.enqueue(task)
        self.assertFalse(self.worker.run_once())
        decision = self.authority.issue(task, "owner")
        self.queue.store_approval(task.task_id, decision, "owner")
        self.worker.run_once()
        stored = self.queue.get(task.task_id)
        self.assertEqual(stored.status, "failed")
        self.assertIn("not registered", stored.error)

    def test_worker_records_engine_failure(self):
        task = Task("Bad division", "calculate", {"action": "divide", "a": 1, "b": 0})
        self.queue.enqueue(task)
        self.worker.run_once()
        stored = self.queue.get(task.task_id)
        self.assertEqual(stored.status, "failed")
        self.assertIn("division by zero", stored.error)

    def test_worker_retries_only_explicit_transient_failures(self):
        from neel_core.engine import RetryableTaskError
        calls = []
        def flaky(task):
            calls.append(task.task_id)
            if len(calls) == 1:
                raise RetryableTaskError("temporary upstream timeout")
            return {"ok": True}
        self.worker.handlers["analyze_text"] = flaky
        self.worker.max_attempts = 3
        self.worker.retry_base_seconds = 1
        self.worker.retry_max_seconds = 4
        task = Task("Retry me", "analyze_text", {"text": "hello"})
        self.queue.enqueue(task)
        self.worker.run_once()
        pending = self.queue.get(task.task_id)
        self.assertEqual(pending.status, "pending")
        self.assertEqual(pending.attempts, 1)
        self.assertIn("temporary upstream timeout", pending.error)
        self.assertFalse(self.worker.run_once())
        self.now[0] += 1
        self.worker.run_once()
        done = self.queue.get(task.task_id)
        self.assertEqual(done.status, "succeeded")
        self.assertEqual(done.attempts, 2)
        self.assertEqual(len(calls), 2)

    def test_worker_renews_lease_during_long_running_handler(self):
        import time
        task = Task("Long", "analyze_text", {"text": "hello"})
        self.queue.enqueue(task)
        def slow(_task):
            time.sleep(0.45)
            return {"ok": True}
        self.worker.handlers["analyze_text"] = slow
        self.worker.lease_seconds = 1
        self.worker.run_once()
        stored = self.queue.get(task.task_id)
        self.assertEqual(stored.status, "succeeded")
        events = self.audit.path.read_text(encoding="utf-8")
        self.assertIn("worker_lease_renewed", events)

    def test_worker_loop_survives_unexpected_run_once_error(self):
        from unittest.mock import patch
        import signal
        handlers = {}
        def fake_signal(sig, handler):
            previous = handlers.get(sig, signal.SIG_DFL)
            handlers[sig] = handler
            return previous
        def stop_after_error(_delay):
            handlers[signal.SIGTERM](None, None)
        with patch.object(self.worker, "run_once", side_effect=RuntimeError("temporary worker fault")), \
             patch("neel_core.worker.signal.signal", side_effect=fake_signal), \
             patch("neel_core.worker.time.sleep", side_effect=stop_after_error):
            self.worker.run_forever(idle_seconds=0.1)
        events = self.audit.path.read_text(encoding="utf-8")
        self.assertIn("worker_loop_error", events)

    def test_worker_empty_queue_returns_false(self):
        self.assertFalse(self.worker.run_once())

    def test_controlled_task_waits_for_owner_approval_then_executes_once(self):
        task = Task("Deploy", "deploy", {"environment": "staging"})
        calls = []
        self.worker.handlers["deploy"] = lambda item: calls.append(item.task_id) or {"deployed": True}
        self.queue.enqueue(task)
        self.assertFalse(self.worker.run_once())
        self.assertEqual(self.queue.get(task.task_id).status, "pending")
        decision = self.authority.issue(task, "owner")
        self.queue.store_approval(task.task_id, decision, "owner")
        self.assertTrue(self.worker.run_once())
        stored = self.queue.get(task.task_id)
        self.assertEqual(stored.status, "succeeded")
        self.assertEqual(calls, [task.task_id])
        self.assertIsNone(self.queue.take_approval(task.task_id, self.worker.worker_id))

    def test_sensitive_operation_waits_for_approval_instead_of_failing(self):
        task = Task("Deploy", "deploy", {"environment": "production"})
        self.queue.enqueue(task)
        self.worker.handlers["deploy"] = lambda item: {"deployed": True}
        self.assertFalse(self.worker.run_once())
        stored = self.queue.get(task.task_id)
        self.assertEqual(stored.status, "pending")


if __name__ == "__main__":
    unittest.main()
