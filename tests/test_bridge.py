import io
import json
import multiprocessing
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from neel_core import BridgeStore, JsonlAuditLog, NEELBridge, TaskEngine, sign_request
from neel_core.bridge import BridgeConflict, BridgeRateLimited
from neel_core.worker_queue import PersistentTaskQueue, QueueStore
from neel_core.worker_runtime import WorkerRuntime
from neel_core.worker_service import concrete_volume




def _recover_bridge_claim_in_process(state_path, nonce, barrier, result_queue):
    from neel_core import BridgeStore, WorkspaceGuard
    from neel_core.bridge import BridgeConflict
    try:
        barrier.wait(timeout=10)
        store = BridgeStore(
            "bridge.sqlite3",
            workspace_guard=WorkspaceGuard(state_path),
            pending_timeout_seconds=300,
        )
        result = store.claim(
            "multi-process-recovery", "a" * 64, nonce, 1301, "process-client"
        )
        result_queue.put({"kind": "recovered", "owner_token": result["owner_token"]})
    except BridgeConflict:
        result_queue.put({"kind": "conflict"})
    except BaseException as exc:
        result_queue.put({"kind": "error", "error": type(exc).__name__, "message": str(exc)})


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.secret = b"b" * 32
        self.now = 1_800_000_000
        self.audit = JsonlAuditLog(self.root / "audit.jsonl")
        self.engine = TaskEngine(self.audit, owner_id="owner")
        self.store = BridgeStore(self.root / "bridge.sqlite3")
        self.queue_store = QueueStore(self.root / "queue.sqlite3")
        self.app = NEELBridge(
            self.engine, self.store, self.audit, {"test-client": self.secret},
            clock=lambda: self.now,
        )

    def tearDown(self):
        self.temp.cleanup()

    def call(self, method="POST", path="/v1/tasks", body=None, nonce="nonce_abcdefghijklmnop", signature_override=None, client_id="test-client", secret=None, content_type="application/json"):
        body = body if body is not None else json.dumps({
            "request_id": "request-0001",
            "task": {"title": "Add", "operation": "calculate",
                     "payload": {"action": "add", "a": 2, "b": 3}},
        }).encode()
        timestamp = str(self.now)
        secret = secret or self.secret
        signature = sign_request(secret, method, path, timestamp, nonce, body, client_id)
        if signature_override is not None:
            signature = signature_override
        environ = {
            "REQUEST_METHOD": method, "PATH_INFO": path,
            "CONTENT_LENGTH": str(len(body)), "CONTENT_TYPE": content_type,
            "wsgi.input": io.BytesIO(body),
            "HTTP_X_NEEL_KEY_ID": client_id,
            "HTTP_X_NEEL_TIMESTAMP": timestamp,
            "HTTP_X_NEEL_NONCE": nonce,
            "HTTP_X_NEEL_SIGNATURE": signature,
        }
        captured = {}
        def start_response(status, headers):
            captured["status"] = status
            captured["headers"] = headers
        payload = b"".join(self.app(environ, start_response))
        return captured["status"], json.loads(payload)


    def test_authenticated_bridge_enqueues_and_reads_worker_result(self):
        queue = PersistentTaskQueue(self.queue_store)
        self.app = NEELBridge(
            self.engine, self.store, self.audit, {"test-client": self.secret},
            clock=lambda: self.now, queue=queue,
        )
        body = json.dumps({
            "request_id": "bridge-queue-0001",
            "task": {"title": "Add numbers", "operation": "calculate",
                     "payload": {"action": "add", "a": 8, "b": 9}},
        }).encode()
        status, accepted = self.call(body=body, nonce="nonce_bridge_queue_000001")
        self.assertEqual(status, "202 Accepted")
        self.assertEqual(accepted["status"], "queued")
        runtime = WorkerRuntime(
            queue, "bridge-worker-01",
            {"calculate": lambda payload, context: {"result": payload["a"] + payload["b"]}},
        )
        result = runtime.run_once(now=self.now + 1)
        self.assertEqual(result["status"], "completed")
        status_body = json.dumps({
            "request_id": "bridge-status-0001",
            "task_id": accepted["task_id"],
        }).encode()
        status, completed = self.call(
            path="/v1/tasks/status", body=status_body,
            nonce="nonce_bridge_status_000001",
        )
        self.assertEqual(status, "200 OK")
        self.assertEqual(completed["status"], "completed")
        self.assertEqual(completed["result"], {"result": 17})

    def test_authenticated_bridge_concrete_volume_runs_through_queue(self):
        queue = PersistentTaskQueue(self.queue_store)
        self.app = NEELBridge(
            self.engine, self.store, self.audit, {"test-client": self.secret},
            clock=lambda: self.now, queue=queue,
        )
        body = json.dumps({
            "request_id": "bridge-concrete-001",
            "task": {
                "title": "Concrete volume",
                "operation": "concrete_volume",
                "payload": {"length_m": 5, "width_m": 4, "thickness_m": 0.2},
            },
        }).encode()
        status, accepted = self.call(
            body=body, nonce="nonce_bridge_concrete_0001",
        )
        self.assertEqual(status, "202 Accepted")
        runtime = WorkerRuntime(
            queue, "bridge-concrete-worker",
            {"concrete_volume": concrete_volume},
        )
        result = runtime.run_once(now=self.now + 1)
        self.assertEqual(result["status"], "completed")
        status_body = json.dumps({
            "request_id": "bridge-concrete-status-001",
            "task_id": accepted["task_id"],
        }).encode()
        status, completed = self.call(
            path="/v1/tasks/status", body=status_body,
            nonce="nonce_bridge_concrete_status_001",
        )
        self.assertEqual(status, "200 OK")
        self.assertEqual(completed["status"], "completed")
        self.assertEqual(completed["result"]["volume_m3"], 4.0)
        self.assertTrue(completed["result"]["engineering_review_required"])

    def test_queued_bridge_replay_returns_same_task_id(self):
        queue = PersistentTaskQueue(self.queue_store)
        self.app = NEELBridge(
            self.engine, self.store, self.audit, {"test-client": self.secret},
            clock=lambda: self.now, queue=queue,
        )
        body = json.dumps({
            "request_id": "bridge-queue-0002",
            "task": {"title": "Count words", "operation": "analyze_text",
                     "payload": {"text": "one two"}},
        }).encode()
        first_status, first = self.call(body=body, nonce="nonce_bridge_replay_000001")
        second_status, second = self.call(body=body, nonce="nonce_bridge_replay_000002")
        self.assertEqual(first_status, "202 Accepted")
        self.assertEqual(second_status, "200 OK")
        self.assertEqual(first["task_id"], second["task_id"])
        self.assertEqual(len(queue.list_for_owner(self.app._queue_owner_id("test-client"))), 1)

    def test_specialist_plan_endpoint(self):
        body = json.dumps({
            "request_id": "plan-request-001",
            "request": "بررسی نقشه فونداسیون و متره میلگرد",
        }, ensure_ascii=False).encode()
        status, response = self.call(path="/v1/plans", body=body, nonce="nonce_plan_test_000001")
        self.assertEqual(status, "200 OK")
        self.assertEqual(response["status"], "planned")
        self.assertFalse(response["execution_ready"])
        self.assertEqual(
            [step["specialist"] for step in response["steps"]],
            ["draftsman", "structure", "estimator"],
        )
        self.assertEqual(response["steps"][0]["depends_on"], [])
        self.assertEqual(response["steps"][1]["depends_on"], [response["steps"][0]["step_id"]])

    def test_ambiguous_specialist_plan_requests_clarification(self):
        body = json.dumps({
            "request_id": "plan-request-002",
            "request": "لطفاً کمکم کن",
        }, ensure_ascii=False).encode()
        status, response = self.call(path="/v1/plans", body=body, nonce="nonce_plan_test_000002")
        self.assertEqual(status, "200 OK")
        self.assertTrue(response["needs_clarification"])
        self.assertEqual(response["steps"], [])
        self.assertFalse(response["execution_ready"])

    def test_health_endpoint(self):
        status, data = self.call(method="GET", path="/health", body=b"")
        self.assertEqual(status, "200 OK")
        self.assertEqual(data["status"], "ok")

    def test_bridge_rejects_non_json_content_type(self):
        status, response = self.call(content_type="text/plain")
        self.assertEqual(status, "415 Unsupported Media Type")
        self.assertEqual(response["error"], "json_required")

    def test_signed_calculation_request(self):
        status, data = self.call()
        self.assertEqual(status, "200 OK")
        self.assertEqual(data["output"]["result"], 5)
        self.assertEqual(data["status"], "succeeded")

    def test_idempotent_retry_returns_cached_result(self):
        status1, first = self.call()
        status2, second = self.call(nonce="nonce_abcdefghijklmnop2")
        self.assertEqual(status1, "200 OK")
        self.assertEqual(status2, "200 OK")
        self.assertEqual(first, second)
        rows = self.audit.path.read_text().splitlines()
        task_received = [x for x in rows if '"event": "task_received"' in x]
        self.assertEqual(len(task_received), 1)

    def test_reused_nonce_is_rejected(self):
        self.call()
        body = json.dumps({
            "request_id": "request-0002",
            "task": {"title": "Count", "operation": "analyze_text", "payload": {"text": "hi"}},
        }).encode()
        status, data = self.call(body=body, nonce="nonce_abcdefghijklmnop")
        self.assertEqual(status, "401 Unauthorized")
        self.assertIn("nonce", data["error"])

    def test_invalid_signature_is_rejected(self):
        status, _ = self.call(signature_override="0" * 64)
        self.assertEqual(status, "401 Unauthorized")

    def test_malformed_signature_is_rejected_before_hmac_comparison(self):
        for malformed in ("short", "g" * 64, "é" * 64, "0" * 65):
            with self.subTest(signature=malformed[:8]):
                status, response = self.call(
                    signature_override=malformed,
                    nonce="nonce_bad_signature_" + str(len(malformed)).zfill(4),
                )
                self.assertEqual(status, "401 Unauthorized")
                self.assertEqual(response["error"], "missing or invalid authentication headers")

    def test_request_id_body_conflict_is_rejected(self):
        self.call()
        body = json.dumps({
            "request_id": "request-0001",
            "task": {"title": "Different", "operation": "analyze_text", "payload": {"text": "different"}},
        }).encode()
        status, _ = self.call(body=body, nonce="nonce_abcdefghijklmnop3")
        self.assertEqual(status, "409 Conflict")

    def test_same_request_id_is_scoped_to_authenticated_client(self):
        self.app.client_keys["second-client"] = b"c" * 32
        body = json.dumps({
            "request_id": "request-shared",
            "task": {"title": "Count", "operation": "analyze_text", "payload": {"text": "one two"}},
        }).encode()
        status_a, response_a = self.call(body=body, nonce="nonce_client_a_00001")
        status_b, response_b = self.call(
            body=body, nonce="nonce_client_b_00001",
            client_id="second-client", secret=b"c" * 32,
        )
        self.assertEqual(status_a, "200 OK")
        self.assertEqual(status_b, "200 OK")
        self.assertNotEqual(response_a["task_id"], response_b["task_id"])


    def test_concurrent_reuse_of_nonce_allows_only_one_request(self):
        bodies = []
        for request_id, text_value in (
            ("request-race-0001", "first"),
            ("request-race-0002", "second"),
        ):
            bodies.append(json.dumps({
                "request_id": request_id,
                "task": {"title": "Count", "operation": "analyze_text",
                         "payload": {"text": text_value}},
            }).encode())
        shared_nonce = "nonce_concurrent_reuse_0001"
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(self.call, body=body, nonce=shared_nonce)
                for body in bodies
            ]
            results = [future.result() for future in futures]
        statuses = sorted(status for status, _ in results)
        self.assertEqual(statuses, ["200 OK", "401 Unauthorized"])


    def test_same_nonce_is_scoped_to_authenticated_client(self):
        self.app.client_keys["second-client"] = b"c" * 32
        body_a = json.dumps({
            "request_id": "request-nonce-a",
            "task": {"title": "Count", "operation": "analyze_text", "payload": {"text": "first"}},
        }).encode()
        body_b = json.dumps({
            "request_id": "request-nonce-b",
            "task": {"title": "Count", "operation": "analyze_text", "payload": {"text": "second"}},
        }).encode()
        shared_nonce = "nonce_shared_across_clients_01"
        status_a, response_a = self.call(
            body=body_a, nonce=shared_nonce,
            client_id="test-client", secret=self.secret,
        )
        status_b, response_b = self.call(
            body=body_b, nonce=shared_nonce,
            client_id="second-client", secret=b"c" * 32,
        )
        self.assertEqual(status_a, "200 OK")
        self.assertEqual(status_b, "200 OK")
        self.assertNotEqual(response_a["task_id"], response_b["task_id"])

    def test_non_finite_calculation_input_is_rejected(self):
        body = json.dumps({
            "request_id": "request-nan-001",
            "task": {"title": "Bad number", "operation": "calculate",
                     "payload": {"action": "add", "a": float("nan"), "b": 1}},
        }).encode()
        status, response = self.call(body=body, nonce="nonce_nan_test_00001")
        self.assertEqual(status, "400 Bad Request")
        self.assertEqual(response["error"], "invalid_json")

    def test_unexpected_calculation_field_is_rejected(self):
        body = json.dumps({
            "request_id": "request-extra-01",
            "task": {"title": "Extra", "operation": "calculate",
                     "payload": {"action": "add", "a": 1, "b": 2, "run": "ignored"}},
        }).encode()
        status, response = self.call(body=body, nonce="nonce_extra_test_0001")
        self.assertEqual(status, "400 Bad Request")
        self.assertEqual(response["error"], "invalid_request")

    def test_internal_exception_details_are_not_exposed_or_audited(self):
        secret_detail = "private-path-and-token-marker"

        def explode(*args, **kwargs):
            raise RuntimeError(secret_detail)

        self.engine.execute = explode
        body = json.dumps({
            "request_id": "request-safe-error",
            "task": {"title": "Count", "operation": "analyze_text",
                     "payload": {"text": "safe"}},
        }).encode()
        status, response = self.call(body=body, nonce="nonce_safe_error_000001")
        self.assertEqual(status, "500 Internal Server Error")
        self.assertEqual(response["error"], "task_execution_failed")
        self.assertTrue(response["error_id"])
        self.assertNotIn(secret_detail, json.dumps(response))
        self.assertNotIn(secret_detail, self.audit.path.read_text())



    def test_pending_request_can_be_recovered_after_lease_expiry(self):
        request_id = "request-recovery-01"
        body_hash = "a" * 64
        first = self.store.claim(
            request_id, body_hash, "nonce_recovery_first_001",
            self.now, "test-client",
        )
        self.assertFalse(first["replay"])
        with self.assertRaises(BridgeConflict):
            self.store.claim(
                request_id, body_hash, "nonce_recovery_active_001",
                self.now + 299, "test-client",
            )
        recovered = self.store.claim(
            request_id, body_hash, "nonce_recovery_after_001",
            self.now + 301, "test-client",
        )
        self.assertFalse(recovered["replay"])
        self.assertTrue(recovered["recovered"])
        with self.assertRaises(BridgeConflict):
            self.store.complete(
                request_id, {"status": "stale"}, "test-client", first["owner_token"]
            )
        self.store.complete(
            request_id, {"status": "succeeded"}, "test-client", recovered["owner_token"]
        )
        replay = self.store.claim(
            request_id, body_hash, "nonce_recovery_replay_001",
            self.now + 302, "test-client",
        )
        self.assertTrue(replay["replay"])
        self.assertEqual(replay["response"]["status"], "succeeded")


    def test_completed_idempotency_records_expire_after_retention_window(self):
        import hashlib
        request_id = "request-old-cache"
        storage_id = hashlib.sha256(
            ("test-client\0" + request_id).encode("utf-8")
        ).hexdigest()
        with self.store._connect() as db:
            db.execute(
                "INSERT INTO requests(request_id,body_hash,state,response_json,created_at,owner_token,client_id) "
                "VALUES(?,?,?,?,?,?,?)",
                (storage_id, "a" * 64, "completed", '{"status":"old"}',
                 self.now - 31 * 24 * 60 * 60, None, "test-client"),
            )
        claim = self.store.claim(
            request_id, "b" * 64, "nonce_expired_cache_0001", self.now, "test-client"
        )
        self.assertFalse(claim["replay"])
        self.assertTrue(claim["owner_token"])

    def test_bridge_rate_limit_is_per_client_and_bounded(self):
        for index in range(60):
            request_id = f"rate-limit-{index:04d}"
            claim = self.store.claim(
                request_id, str(index) * 64, f"nonce_rate_limit_{index:04d}",
                self.now, "test-client",
            )
            self.store.complete(
                request_id, {"status": "done"}, "test-client", claim["owner_token"]
            )
        with self.assertRaises(BridgeRateLimited):
            self.store.claim(
                "rate-limit-0060", "z" * 64, "nonce_rate_limit_0060",
                self.now, "test-client",
            )

    def test_lease_recovery_is_fenced_across_processes(self):
        from neel_core import WorkspaceGuard
        state = WorkspaceGuard(self.root / "multi-process-bridge-state")
        store = BridgeStore(
            "bridge.sqlite3", workspace_guard=state, pending_timeout_seconds=300
        )
        original = store.claim(
            "multi-process-recovery", "a" * 64, "nonce_original_process_0001",
            1000, "process-client",
        )
        ctx = multiprocessing.get_context("fork")
        worker_count = 2
        barrier = ctx.Barrier(worker_count)
        results = ctx.Queue()
        workers = [
            ctx.Process(
                target=_recover_bridge_claim_in_process,
                args=(str(state.root), f"nonce_recover_process_{index:04d}", barrier, results),
            )
            for index in range(worker_count)
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=15)
        self.assertTrue(all(not worker.is_alive() for worker in workers))
        self.assertTrue(all(worker.exitcode == 0 for worker in workers))
        outcomes = [results.get(timeout=5) for _ in workers]
        self.assertFalse(any(item["kind"] == "error" for item in outcomes), outcomes)
        recovered = [item for item in outcomes if item["kind"] == "recovered"]
        self.assertEqual(len(recovered), 1)
        with self.assertRaises(BridgeConflict):
            store.complete(
                "multi-process-recovery", {"status": "stale"},
                "process-client", original["owner_token"],
            )
        store.complete(
            "multi-process-recovery", {"status": "succeeded"},
            "process-client", recovered[0]["owner_token"],
        )

    def test_pending_capacity_is_atomic_under_concurrency(self):
        def claim(index):
            try:
                result = self.store.claim(
                    f"race-pending-{index:04d}", str(index) * 64,
                    f"nonce_race_pending_{index:04d}", self.now, "race-client",
                )
                return result
            except BridgeRateLimited:
                return None
        with ThreadPoolExecutor(max_workers=24) as pool:
            outcomes = list(pool.map(claim, range(40)))
        self.assertEqual(sum(item is not None for item in outcomes), 10)

    def test_pending_capacity_is_scoped_per_client(self):
        for index in range(10):
            self.store.claim(
                f"pending-{index:04d}", str(index) * 64, f"nonce_pending_{index:04d}",
                self.now, "test-client",
            )
        with self.assertRaises(BridgeRateLimited):
            self.store.claim(
                "pending-0010", "x" * 64, "nonce_pending_0010",
                self.now, "test-client",
            )
        self.app.client_keys["second-client"] = b"c" * 32
        other = self.store.claim(
            "pending-other-01", "y" * 64, "nonce_pending_other_01",
            self.now, "second-client",
        )
        self.assertFalse(other["replay"])

    def test_store_refuses_to_complete_missing_or_non_pending_request(self):
        with self.assertRaises(BridgeConflict) as caught:
            self.store.complete("request-that-was-never-claimed", {"status": "ok"}, "test-client", "not-a-token")
        self.assertIn("request is not pending", str(caught.exception))


    def test_bridge_rejects_empty_client_key_id(self):
        with self.assertRaises(ValueError):
            NEELBridge(self.engine, self.store, self.audit, {"": self.secret})


    def test_duplicate_json_keys_are_rejected(self):
        body = b'{"request_id":"request-duplicate-01","request_id":"request-duplicate-02","task":{"title":"Count","operation":"analyze_text","payload":{"text":"safe"}}}'
        status, response = self.call(body=body, nonce="nonce_duplicate_keys_0001")
        self.assertEqual(status, "400 Bad Request")
        self.assertEqual(response["error"], "invalid_json")

    def test_non_standard_json_constants_are_rejected(self):
        body = b'{"request_id":"request-nan-json-01","task":{"title":"Count","operation":"calculate","payload":{"action":"add","a":NaN,"b":1}}}'
        status, response = self.call(body=body, nonce="nonce_nonstandard_json_01")
        self.assertEqual(status, "400 Bad Request")
        self.assertEqual(response["error"], "invalid_json")



class BridgeStoreWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "private-state"
        from neel_core.workspace import WorkspaceGuard
        self.guard = WorkspaceGuard(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def test_database_is_created_inside_guarded_workspace_with_private_mode(self):
        store = BridgeStore("nested/bridge.sqlite3", workspace_guard=self.guard)
        database = self.root / "nested" / "bridge.sqlite3"
        self.assertTrue(database.is_file())
        self.assertFalse(database.is_symlink())
        self.assertEqual(database.stat().st_mode & 0o777, 0o600)
        self.assertEqual(store.path, str(database))
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)

    def test_database_path_outside_workspace_is_rejected(self):
        outside = Path(self.temp.name) / "outside.sqlite3"
        with self.assertRaises(PermissionError):
            BridgeStore(outside, workspace_guard=self.guard)
        self.assertFalse(outside.exists())

    def test_database_symlink_is_rejected(self):
        outside = Path(self.temp.name) / "outside.sqlite3"
        outside.write_bytes(b"not a database")
        (self.root / "linked.sqlite3").symlink_to(outside)
        with self.assertRaises(PermissionError):
            BridgeStore("linked.sqlite3", workspace_guard=self.guard)
        self.assertEqual(outside.read_bytes(), b"not a database")

    def test_legacy_request_database_migrates_fencing_columns(self):
        import hashlib
        import sqlite3
        legacy = self.root / "legacy.sqlite3"
        self.root.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(legacy) as db:
            db.execute("""CREATE TABLE requests(
                request_id TEXT PRIMARY KEY, body_hash TEXT NOT NULL,
                state TEXT NOT NULL, response_json TEXT, created_at INTEGER NOT NULL
            )""")
            db.execute("INSERT INTO requests VALUES(?,?,?,?,?)",
                       (hashlib.sha256(b"test-client\0legacy-id").hexdigest(), "a" * 64, "pending", None, 1000))
        migrated = BridgeStore(legacy, pending_timeout_seconds=30)
        with migrated._connect() as db:
            columns = {row["name"] for row in db.execute("PRAGMA table_info(requests)")}
        self.assertIn("owner_token", columns)
        self.assertIn("client_id", columns)
        # A legacy pending claim can be recovered and receives a new fencing token.
        claim = migrated.claim("legacy-id", "a" * 64, "nonce_legacy_recovery_01", 1031, "test-client")
        self.assertTrue(claim["recovered"])
        self.assertTrue(claim["owner_token"])

    def test_database_can_claim_and_complete_after_reopen(self):
        store = BridgeStore("bridge.sqlite3", workspace_guard=self.guard)
        claim = store.claim("request-durable-01", "a" * 64, "nonce_durable_000001", 1000, "client")
        self.assertFalse(claim["replay"])
        store.complete("request-durable-01", {"status": "done"}, "client", claim["owner_token"])
        reopened = BridgeStore("bridge.sqlite3", workspace_guard=self.guard)
        replay = reopened.claim("request-durable-01", "a" * 64, "nonce_durable_000002", 1001, "client")
        self.assertTrue(replay["replay"])
        self.assertEqual(replay["response"]["status"], "done")


if __name__ == "__main__":
    unittest.main()
