import tempfile
import unittest
from pathlib import Path

from neel_core import JsonlAuditLog, Task, TaskEngine, TaskQueue, TaskStatus
from neel_core.worker import TaskWorker


class TaskWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.now = [1000]
        self.queue = TaskQueue(self.root / "tasks.sqlite3", clock=lambda: self.now[0])
        self.audit = JsonlAuditLog(self.root / "audit.jsonl")
        self.engine = TaskEngine(self.audit, owner_id="owner")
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

    def test_worker_rejects_unregistered_operation_without_execution(self):
        task = Task("Unknown", "shell", {"command": "unsafe"})
        self.queue.enqueue(task)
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

    def test_worker_empty_queue_returns_false(self):
        self.assertFalse(self.worker.run_once())

    def test_sensitive_operation_is_blocked_by_engine_approval_gate(self):
        task = Task("Deploy", "deploy", {"environment": "production"})
        self.queue.enqueue(task)
        self.worker.handlers["deploy"] = lambda item: {"deployed": True}
        self.worker.run_once()
        stored = self.queue.get(task.task_id)
        self.assertEqual(stored.status, "failed")
        self.assertIn("owner signature", stored.error.lower())


if __name__ == "__main__":
    unittest.main()
