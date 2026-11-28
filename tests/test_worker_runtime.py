import multiprocessing
import tempfile
import time
import threading
import unittest
from pathlib import Path

from neel_core import WorkspaceGuard
from neel_core.worker_queue import PersistentTaskQueue, QueueStore
from neel_core.worker_runtime import WorkerRuntime


def _process_claim(database_root: str, worker_id: str, output) -> None:
    guard = WorkspaceGuard(Path(database_root))
    store = QueueStore("queue.sqlite3", workspace_guard=guard)
    queue = PersistentTaskQueue(store)
    output.put(queue.claim(worker_id, now=101, lease_seconds=30))


def _echo(payload, context):
    return {"echo": payload["value"], "attempt": context.attempt}


class WorkerRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "state"
        self.guard = WorkspaceGuard(self.root)
        self.store = QueueStore("queue.sqlite3", workspace_guard=self.guard)
        self.queue = PersistentTaskQueue(self.store)

    def tearDown(self):
        self.temp.cleanup()

    def enqueue(self, task_id, operation="echo", payload=None, now=100):
        return self.queue.enqueue(
            task_id, {"operation": operation, "payload": payload or {"value": "hello"}},
            now=now,
        )

    def test_runtime_executes_only_registered_handler_and_completes(self):
        self.enqueue("runtime-task-001")
        runtime = WorkerRuntime(self.queue, "worker-runtime-01", {"echo": _echo})
        result = runtime.run_once(now=101)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["result"]["echo"], "hello")
        self.assertEqual(self.queue.get("runtime-task-001")["state"], "completed")

    def test_sandbox_unavailable_fails_non_retryably(self):
        from neel_core.sandbox import SandboxUnavailable
        self.enqueue("runtime-sandbox-01", operation="sandbox_python")
        def unavailable(payload, context):
            raise SandboxUnavailable("bubblewrap unavailable")
        runtime = WorkerRuntime(self.queue, "worker-sandbox-01", {"sandbox_python": unavailable})
        result = runtime.run_once(now=101)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"], "sandbox_unavailable")
        task = self.queue.get("runtime-sandbox-01")
        self.assertEqual(task["state"], "failed")
        self.assertEqual(task["error_code"], "sandbox_unavailable")

    def test_unregistered_operation_fails_without_dynamic_import(self):
        self.enqueue("runtime-task-002", operation="shell")
        runtime = WorkerRuntime(self.queue, "worker-runtime-02", {"echo": _echo})
        result = runtime.run_once(now=101)
        self.assertEqual(result["error"], "unsupported_operation")
        self.assertEqual(self.queue.get("runtime-task-002")["state"], "failed")

    def test_handler_failure_is_sanitized_and_retryable(self):
        def broken(payload, context):
            raise RuntimeError("secret path and token")
        self.enqueue("runtime-task-003")
        runtime = WorkerRuntime(self.queue, "worker-runtime-03", {"echo": broken})
        result = runtime.run_once(now=101)
        self.assertEqual(result["error"], "handler_failed")
        self.assertNotIn("secret", str(result))
        self.assertEqual(self.queue.get("runtime-task-003")["state"], "queued")

    def test_invalid_task_envelope_is_failed_without_handler(self):
        self.queue.enqueue(
            "runtime-task-004", {"operation": "echo", "payload": [], "extra": True}, now=100
        )
        runtime = WorkerRuntime(self.queue, "worker-runtime-04", {"echo": _echo})
        result = runtime.run_once(now=101)
        self.assertEqual(result["error"], "handler_failed")
        self.assertEqual(self.queue.get("runtime-task-004")["state"], "queued")

    def test_non_object_handler_result_is_rejected(self):
        self.enqueue("runtime-task-005")
        runtime = WorkerRuntime(self.queue, "worker-runtime-05", {"echo": lambda p, c: ["not", "object"]})
        result = runtime.run_once(now=101)
        self.assertEqual(result["error"], "handler_failed")
        self.assertEqual(self.queue.get("runtime-task-005")["state"], "queued")

    def test_empty_queue_returns_none(self):
        runtime = WorkerRuntime(self.queue, "worker-runtime-06", {"echo": _echo})
        self.assertIsNone(runtime.run_once(now=101))

    def test_worker_configuration_is_validated(self):
        with self.assertRaises(ValueError):
            WorkerRuntime(self.queue, "worker-runtime-07", {})
        with self.assertRaises(ValueError):
            WorkerRuntime(self.queue, "worker-runtime-08", {"bad-name!": _echo})
        with self.assertRaises(ValueError):
            WorkerRuntime(self.queue, "worker-runtime-09", {"echo": _echo}, lease_seconds=2)


    def test_runtime_renews_lease_during_long_handler(self):
        self.queue.enqueue(
            "runtime-heartbeat-01", {"operation": "echo", "payload": {"value": "long"}},
            now=int(time.time()),
        )
        calls = []
        original = self.queue.heartbeat
        def recording_heartbeat(*args, **kwargs):
            calls.append(True)
            return original(*args, **kwargs)
        self.queue.heartbeat = recording_heartbeat
        runtime = WorkerRuntime(
            self.queue, "worker-heartbeat-01", {"echo": lambda p, c: (time.sleep(0.2) or {"ok": True})},
            lease_seconds=5, heartbeat_interval_seconds=0.05,
        )
        result = runtime.run_once()
        self.assertEqual(result["status"], "completed")
        self.assertTrue(calls)

    def test_owner_cancellation_signals_handler_and_blocks_completion(self):
        task_id = "runtime-cancel-01"
        self.queue.enqueue(
            task_id, {"operation": "wait", "payload": {}},
            now=int(time.time()), owner_id="owner-cancel",
        )
        started = threading.Event()
        outcome = {}
        def cooperative_handler(payload, context):
            started.set()
            self.assertTrue(context.cancel_event.wait(timeout=3))
            return {"should_not_commit": True}
        runtime = WorkerRuntime(
            self.queue, "worker-cancel-01", {"wait": cooperative_handler},
            lease_seconds=5, heartbeat_interval_seconds=0.05,
        )
        thread = threading.Thread(target=lambda: outcome.update(runtime.run_once()))
        thread.start()
        self.assertTrue(started.wait(timeout=3))
        self.assertTrue(self.queue.cancel_for_owner(task_id, "owner-cancel", now=int(time.time())))
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(outcome["status"], "cancelled")
        task = self.queue.get(task_id)
        self.assertEqual(task["state"], "failed")
        self.assertEqual(task["error_code"], "cancelled")

    def test_stopped_worker_does_not_claim_new_tasks(self):
        self.enqueue("runtime-shutdown-preclaim-01")
        stop_event = threading.Event()
        stop_event.set()
        runtime = WorkerRuntime(self.queue, "worker-shutdown-preclaim", {"echo": _echo})
        self.assertIsNone(runtime.run_once(stop_event=stop_event))
        self.assertEqual(self.queue.get("runtime-shutdown-preclaim-01")["state"], "queued")

    def test_graceful_shutdown_cancels_handler_and_requeues_task(self):
        task_id = "runtime-shutdown-01"
        self.queue.enqueue(task_id, {"operation": "wait", "payload": {}}, now=int(time.time()))
        started, stop_event, outcome = threading.Event(), threading.Event(), {}
        def cooperative_handler(payload, context):
            started.set()
            self.assertTrue(context.cancel_event.wait(timeout=3))
            return {"must_not_commit": True}
        runtime = WorkerRuntime(self.queue, "worker-shutdown-01", {"wait": cooperative_handler},
                                lease_seconds=5, heartbeat_interval_seconds=4)
        thread = threading.Thread(target=lambda: outcome.update(runtime.run_once(stop_event=stop_event)))
        thread.start()
        self.assertTrue(started.wait(timeout=3))
        stop_event.set()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(outcome["status"], "queued")
        self.assertEqual(outcome["reason"], "worker_shutdown")
        task = self.queue.get(task_id)
        self.assertEqual(task["state"], "queued")
        self.assertIsNone(task["worker_id"])
        self.assertEqual(task["error_code"], "worker_shutdown")
        self.assertIsNone(task["result"])

    def test_shutdown_exception_requeues_as_worker_shutdown(self):
        task_id = "runtime-shutdown-exception-01"
        self.queue.enqueue(task_id, {"operation": "wait", "payload": {}}, now=int(time.time()))
        started, stop_event, outcome = threading.Event(), threading.Event(), {}
        def cancelling_handler(payload, context):
            started.set()
            self.assertTrue(context.cancel_event.wait(timeout=3))
            raise RuntimeError("handler cooperatively stopped")
        runtime = WorkerRuntime(self.queue, "worker-shutdown-exception", {"wait": cancelling_handler},
                                lease_seconds=5, heartbeat_interval_seconds=4)
        thread = threading.Thread(target=lambda: outcome.update(runtime.run_once(stop_event=stop_event)))
        thread.start()
        self.assertTrue(started.wait(timeout=3))
        stop_event.set()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(outcome["status"], "queued")
        self.assertEqual(outcome["reason"], "worker_shutdown")
        task = self.queue.get(task_id)
        self.assertEqual(task["error_code"], "worker_shutdown")
        self.assertIsNone(task["result"])

    def test_multiple_processes_contend_for_one_task_atomically(self):
        self.enqueue("runtime-process-01")
        ctx = multiprocessing.get_context("spawn")
        output = ctx.Queue()
        workers = [
            ctx.Process(target=_process_claim, args=(str(self.root), f"worker-proc-{i:02d}", output))
            for i in range(6)
        ]
        for process in workers:
            process.start()
        claims = [output.get(timeout=15) for _ in workers]
        for process in workers:
            process.join(timeout=15)
            self.assertEqual(process.exitcode, 0)
        acquired = [claim for claim in claims if claim is not None]
        self.assertEqual(len(acquired), 1)
        self.assertEqual(acquired[0]["fencing_token"], 1)


if __name__ == "__main__":
    unittest.main()
