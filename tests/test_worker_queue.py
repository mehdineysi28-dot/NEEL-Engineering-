import sqlite3
import stat
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from neel_core import WorkspaceGuard
from neel_core.bridge import BridgeStore
from neel_core.worker_queue import PersistentTaskQueue, QueueConflict, QueueStore


class PersistentTaskQueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.guard = WorkspaceGuard(Path(self.temp.name) / "state")
        self.store = QueueStore("queue.sqlite3", workspace_guard=self.guard)
        self.queue = PersistentTaskQueue(self.store, default_lease_seconds=30)

    def tearDown(self):
        self.temp.cleanup()

    def test_enqueue_is_idempotent_for_same_payload(self):
        first = self.queue.enqueue("task-idem-0001", {"op": "sum", "value": 2}, now=100)
        second = self.queue.enqueue("task-idem-0001", {"op": "sum", "value": 2}, now=101)
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(second["state"], "queued")

    def test_enqueue_rejects_reused_id_with_different_payload(self):
        self.queue.enqueue("task-idem-0002", {"value": 1}, now=100)
        with self.assertRaises(QueueConflict):
            self.queue.enqueue("task-idem-0002", {"value": 2}, now=101)

    def test_only_one_worker_can_claim_task(self):
        self.queue.enqueue("task-race-0001", {"value": 7}, now=100)
        def claim(worker):
            return self.queue.claim(worker, now=101)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(claim, [f"worker-{i:03d}" for i in range(8)]))
        claims = [item for item in results if item is not None]
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0]["fencing_token"], 1)

    def test_claim_carries_owner_and_project_scope_into_worker_context(self):
        self.queue.enqueue(
            "task-scope-0001", {"operation": "development_plan", "payload": {"request": "Review"}},
            now=100, owner_id="owner-scope", project_id="project-scope",
        )
        claim = self.queue.claim("worker-scope", now=101, lease_seconds=10)
        self.assertEqual(claim["owner_id"], "owner-scope")
        self.assertEqual(claim["project_id"], "project-scope")

    def test_expired_lease_reclaim_increments_fencing_token(self):
        self.queue.enqueue("task-lease-0001", {"value": 3}, now=100)
        first = self.queue.claim("worker-old", now=101, lease_seconds=10)
        second = self.queue.claim("worker-new", now=111, lease_seconds=10)
        self.assertEqual(first["fencing_token"], 1)
        self.assertEqual(second["fencing_token"], 2)
        self.assertEqual(second["worker_id"], "worker-new")

    def test_stale_worker_cannot_heartbeat_or_complete(self):
        self.queue.enqueue("task-fence-0001", {"value": 3}, now=100)
        old = self.queue.claim("worker-old", now=101, lease_seconds=10)
        new = self.queue.claim("worker-new", now=111, lease_seconds=10)
        with self.assertRaises(QueueConflict):
            self.queue.heartbeat(old["task_id"], old["worker_id"], old["fencing_token"], now=112)
        with self.assertRaises(QueueConflict):
            self.queue.complete(old["task_id"], old["worker_id"], old["fencing_token"], {"ok": True}, now=112)
        self.queue.complete(new["task_id"], new["worker_id"], new["fencing_token"], {"ok": True}, now=112)
        self.assertEqual(self.queue.get("task-fence-0001")["state"], "completed")

    def test_heartbeat_extends_only_current_unexpired_lease(self):
        self.queue.enqueue("task-heart-0001", {"value": 1}, now=100)
        claim = self.queue.claim("worker-live", now=101, lease_seconds=10)
        until = self.queue.heartbeat(claim["task_id"], "worker-live", claim["fencing_token"], now=105, lease_seconds=20)
        self.assertEqual(until, 125)
        with self.assertRaises(QueueConflict):
            self.queue.heartbeat(claim["task_id"], "worker-live", claim["fencing_token"], now=125)

    def test_retryable_failure_requeues_until_attempt_limit(self):
        self.queue.enqueue("task-retry-0001", {"value": 1}, now=100, max_attempts=2)
        first = self.queue.claim("worker-001", now=101, lease_seconds=10)
        state = self.queue.fail(first["task_id"], "worker-001", first["fencing_token"], "temporary_error", now=102)
        self.assertEqual(state, "queued")
        second = self.queue.claim("worker-002", now=103, lease_seconds=10)
        self.assertEqual(second["attempt"], 2)
        state = self.queue.fail(second["task_id"], "worker-002", second["fencing_token"], "temporary_error", now=104)
        self.assertEqual(state, "failed")

    def test_expired_lease_at_attempt_limit_becomes_failed(self):
        self.queue.enqueue("task-expire-0001", {"value": 1}, now=100, max_attempts=1)
        self.queue.claim("worker-001", now=101, lease_seconds=5)
        self.assertIsNone(self.queue.claim("worker-002", now=106, lease_seconds=5))
        self.assertEqual(self.queue.get("task-expire-0001")["state"], "failed")
        self.assertEqual(self.queue.get("task-expire-0001")["error_code"], "lease_expired_max_attempts")

    def test_queue_database_file_is_private(self):
        mode = stat.S_IMODE(Path(self.store.path).stat().st_mode)
        self.assertEqual(mode, 0o600)

    def test_queue_store_rejects_path_outside_workspace(self):
        outside = Path(self.temp.name) / "outside.sqlite3"
        with self.assertRaises(PermissionError):
            QueueStore(outside, workspace_guard=self.guard)

    def test_queue_store_rejects_symlink(self):
        from neel_core import WorkspaceViolation
        target = Path(self.temp.name) / "target.sqlite3"
        target.write_bytes(b"not a database")
        (self.guard.root / "linked.sqlite3").symlink_to(target)
        with self.assertRaises(WorkspaceViolation):
            QueueStore("linked.sqlite3", workspace_guard=self.guard)

    def test_queue_rejects_bridge_auth_store(self):
        bridge_store = BridgeStore("bridge.sqlite3", workspace_guard=self.guard)
        with self.assertRaises(TypeError):
            PersistentTaskQueue(bridge_store)

    def test_owner_state_index_exists_for_capacity_queries(self):
        with sqlite3.connect(self.store.path) as db:
            indexes = {row[1] for row in db.execute("PRAGMA index_list(worker_tasks)")}
        self.assertIn("idx_worker_tasks_owner_state", indexes)

    def test_queue_database_does_not_create_bridge_auth_tables(self):
        with sqlite3.connect(self.store.path) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("worker_tasks", tables)
        self.assertNotIn("used_nonces", tables)
        self.assertNotIn("requests", tables)
        self.assertNotIn("client_attempts", tables)

    def test_queue_survives_store_reopen(self):
        self.queue.enqueue("task-durable-0001", {"operation": "inspect"}, now=100)
        reopened_store = QueueStore("queue.sqlite3", workspace_guard=self.guard)
        reopened = PersistentTaskQueue(reopened_store)
        claim = reopened.claim("worker-restart", now=101)
        self.assertEqual(claim["task_id"], "task-durable-0001")
        self.assertEqual(claim["payload"]["operation"], "inspect")

    def test_invalid_lease_and_attempt_limits_are_rejected(self):
        with self.assertRaises(ValueError):
            self.queue.claim("worker-invalid", now=100, lease_seconds=2)
        with self.assertRaises(ValueError):
            self.queue.enqueue("task-invalid-0001", {}, now=100, max_attempts=0)

    def test_owner_admission_limits_count_all_rows_and_enqueue_atomically(self):
        for index in range(105):
            self.queue.enqueue(
                f"rate-task-{index:04d}", {"operation": "echo", "payload": {}},
                now=1000 + index, owner_id="floot-sandbox-gateway",
            )
        denied = self.queue.enqueue_with_owner_limits(
            "rate-task-new01", {"operation": "echo", "payload": {}},
            now=1105, owner_id="floot-sandbox-gateway",
            window_seconds=60, max_recent=10, max_active=200,
        )
        self.assertEqual(denied, {"created": False, "reason": "rate_limited"})
        allowed = self.queue.enqueue_with_owner_limits(
            "rate-task-new02", {"operation": "echo", "payload": {}},
            now=1105, owner_id="another-owner",
            window_seconds=60, max_recent=10, max_active=2,
        )
        self.assertTrue(allowed["created"])

    def test_concurrent_owner_admissions_cannot_exceed_active_capacity(self):
        def admit(index):
            return self.queue.enqueue_with_owner_limits(
                f"parallel-task-{index:04d}", {"operation": "echo", "payload": {}},
                now=100, owner_id="floot-sandbox-gateway",
                window_seconds=60, max_recent=10, max_active=1,
            )
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(admit, range(8)))
        self.assertEqual(sum(1 for result in results if result.get("created")), 1)
        self.assertEqual(sum(1 for result in results if result.get("reason") == "capacity_reached"), 7)

    def test_owner_admission_enforces_active_capacity(self):
        for index in range(2):
            self.queue.enqueue(
                f"active-task-{index:04d}", {"operation": "echo", "payload": {}},
                now=100, owner_id="floot-sandbox-gateway",
            )
        denied = self.queue.enqueue_with_owner_limits(
            "active-task-new01", {"operation": "echo", "payload": {}},
            now=101, owner_id="floot-sandbox-gateway",
            window_seconds=60, max_recent=10, max_active=2,
        )
        self.assertEqual(denied, {"created": False, "reason": "capacity_reached"})

    def test_owner_scope_and_cancellation(self):
        self.queue.enqueue(
            "owner-task-001", {"operation": "echo", "payload": {}},
            now=100, owner_id="owner-a", project_id="project-a",
        )
        self.assertIsNone(self.queue.get_for_owner("owner-task-001", "owner-b"))
        owned = self.queue.get_for_owner("owner-task-001", "owner-a")
        self.assertEqual(owned["project_id"], "project-a")
        self.assertTrue(self.queue.cancel_for_owner("owner-task-001", "owner-a", now=101))
        cancelled = self.queue.get_for_owner("owner-task-001", "owner-a")
        self.assertEqual(cancelled["state"], "failed")
        self.assertEqual(cancelled["error_code"], "cancelled")
        self.assertFalse(self.queue.cancel_for_owner("owner-task-001", "owner-a", now=102))

    def test_duplicate_task_id_cannot_cross_owner_boundary(self):
        self.queue.enqueue(
            "owner-task-002", {"operation": "echo", "payload": {}},
            now=100, owner_id="owner-a",
        )
        with self.assertRaises(QueueConflict):
            self.queue.enqueue(
                "owner-task-002", {"operation": "echo", "payload": {}},
                now=101, owner_id="owner-b",
            )


if __name__ == "__main__":
    unittest.main()
