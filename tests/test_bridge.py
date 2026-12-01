import io
import json
import tempfile
import unittest
from pathlib import Path

from neel_core import ApprovalAuthority, BridgeStore, JsonlAuditLog, NEELBridge, TaskEngine, TaskQueue, sign_request


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.secret = b"b" * 32
        self.now = 1_800_000_000
        self.audit = JsonlAuditLog(self.root / "audit.jsonl")
        self.authority = ApprovalAuthority(b"a" * 32)
        self.engine = TaskEngine(self.audit, owner_id="owner", approval_authority=self.authority)
        self.store = BridgeStore(self.root / "bridge.sqlite3")
        self.app = NEELBridge(
            self.engine, self.store, self.audit,
            {"test-client": self.secret, "owner": b"o" * 32},
            clock=lambda: self.now,
        )

    def tearDown(self):
        self.temp.cleanup()

    def call(self, method="POST", path="/v1/tasks", body=None, nonce="nonce_abcdefghijklmnop", signature_override=None, client_id="test-client", secret=None):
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
            "CONTENT_LENGTH": str(len(body)), "CONTENT_TYPE": "application/json",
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

    def test_non_finite_calculation_input_is_rejected(self):
        body = json.dumps({
            "request_id": "request-nan-001",
            "task": {"title": "Bad number", "operation": "calculate",
                     "payload": {"action": "add", "a": float("nan"), "b": 1}},
        }).encode()
        status, response = self.call(body=body, nonce="nonce_nan_test_00001")
        self.assertEqual(status, "400 Bad Request")
        self.assertIn("finite", response["error"])

    def test_unexpected_calculation_field_is_rejected(self):
        body = json.dumps({
            "request_id": "request-extra-01",
            "task": {"title": "Extra", "operation": "calculate",
                     "payload": {"action": "add", "a": 1, "b": 2, "run": "ignored"}},
        }).encode()
        status, response = self.call(body=body, nonce="nonce_extra_test_0001")
        self.assertEqual(status, "400 Bad Request")
        self.assertIn("only", response["error"])

    def test_authenticated_client_rate_limit_is_enforced(self):
        limited_store = BridgeStore(self.root / "limited-bridge.sqlite3", rate_limit_per_minute=1)
        self.app.store = limited_store
        first_status, _ = self.call(
            body=json.dumps({
                "request_id": "limited-request-1",
                "task": {"title": "Count", "operation": "analyze_text", "payload": {"text": "one"}},
            }).encode(),
            nonce="nonce_limited_test_0001",
        )
        second_status, response = self.call(
            body=json.dumps({
                "request_id": "limited-request-2",
                "task": {"title": "Count", "operation": "analyze_text", "payload": {"text": "two"}},
            }).encode(),
            nonce="nonce_limited_test_0002",
        )
        self.assertEqual(first_status, "200 OK")
        self.assertEqual(second_status, "429 Too Many Requests")
        self.assertIn("rate limit", response["error"])

    def test_bridge_rejects_invalid_rate_limit_configuration(self):
        with self.assertRaises(ValueError):
            BridgeStore(self.root / "invalid-rate.sqlite3", rate_limit_per_minute=0)
        with self.assertRaises(ValueError):
            BridgeStore(self.root / "invalid-rate-float.sqlite3", rate_limit_per_minute=1.5)

    def test_bridge_rejects_empty_client_key_id(self):
        with self.assertRaises(ValueError):
            NEELBridge(self.engine, self.store, self.audit, {"": self.secret})

    def test_authenticated_queue_status_is_visible_only_to_requesting_client(self):
        from neel_core import TaskQueue
        self.app.task_queue = TaskQueue(self.root / "tasks-status.sqlite3")
        body = json.dumps({
            "request_id": "queued-status-001",
            "task": {"title": "Count", "operation": "analyze_text", "payload": {"text": "hello world"}},
        }).encode()
        _status, queued = self.call(path="/v1/queue", body=body, nonce="nonce_status_queue_0001")
        task_id = queued["task_id"]
        path = "/v1/queue/" + task_id
        status, result = self.call(method="GET", path=path, body=b"", nonce="nonce_status_get_00001")
        self.assertEqual(status, "200 OK")
        self.assertEqual(result["task_id"], task_id)
        self.assertEqual(result["status"], "pending")
        self.app.client_keys["other-client"] = b"c" * 32
        status, hidden = self.call(method="GET", path=path, body=b"",
                                   nonce="nonce_status_get_00002",
                                   client_id="other-client", secret=b"c" * 32)
        self.assertEqual(status, "404 Not Found")
        self.assertEqual(hidden["error"], "task_not_found")

    def test_only_authenticated_owner_can_approve_queued_task(self):
        self.app.task_queue = TaskQueue(self.root / "approval-tasks.sqlite3")
        body = json.dumps({
            "request_id": "approval-enqueue-01",
            "task": {"title": "Deploy", "operation": "deploy",
                     "payload": {"environment": "staging"}},
        }).encode()
        _status, queued = self.call(path="/v1/queue", body=body,
                                    nonce="nonce_approval_enqueue_01")
        task_id = queued["task_id"]
        approval_path = f"/v1/queue/{task_id}/approve"
        approval_body = json.dumps({
            "request_id": "approval-request-01", "approve": True,
        }).encode()
        denied, _ = self.call(path=approval_path, body=approval_body,
                              nonce="nonce_approval_denied_001")
        self.assertEqual(denied, "403 Forbidden")
        approved, response = self.call(
            path=approval_path, body=approval_body,
            nonce="nonce_approval_owner_001", client_id="owner",
            secret=b"o" * 32,
        )
        self.assertEqual(approved, "200 OK")
        self.assertEqual(response["status"], "approved")
        self.assertEqual(response["task_id"], task_id)
        stored = self.app.task_queue.get(task_id)
        self.assertEqual(stored.status, "pending")
        self.assertEqual(len(self.app.task_queue.events(task_id)), 2)
        claimed = self.app.task_queue.claim("worker")
        self.assertIsNotNone(claimed)
        decision = self.app.task_queue.take_approval(task_id, "worker")
        self.assertIsNotNone(decision)
        self.assertTrue(self.authority.verify_and_consume(claimed.task, decision, "owner"))

    def test_end_to_end_owner_approval_worker_execution_and_status(self):
        from neel_core import TaskQueue
        from neel_core.worker import TaskWorker
        queue = TaskQueue(self.root / "end-to-end-tasks.sqlite3")
        self.app.task_queue = queue
        task_body = json.dumps({
            "request_id": "e2e-enqueue-0001",
            "task": {"title": "Deploy staging", "operation": "deploy",
                     "payload": {"environment": "staging"}},
        }).encode()
        queued_status, queued = self.call(
            path="/v1/queue", body=task_body, nonce="nonce_e2e_enqueue_001",
        )
        self.assertEqual(queued_status, "202 Accepted")
        task_id = queued["task_id"]

        approve_body = json.dumps({
            "request_id": "e2e-approve-001", "approve": True,
        }).encode()
        approved_status, approved = self.call(
            path=f"/v1/queue/{task_id}/approve", body=approve_body,
            nonce="nonce_e2e_approve_001", client_id="owner", secret=b"o" * 32,
        )
        self.assertEqual(approved_status, "200 OK")
        self.assertEqual(approved["status"], "approved")

        executed = []
        worker = TaskWorker(
            queue, self.engine, self.audit, "e2e-worker",
            handlers={"deploy": lambda task: executed.append(task.payload["environment"]) or {"done": True}},
        )
        self.assertTrue(worker.run_once())
        self.assertEqual(executed, ["staging"])

        result_status, result = self.call(
            method="GET", path=f"/v1/queue/{task_id}", body=b"",
            nonce="nonce_e2e_status_001",
        )
        self.assertEqual(result_status, "200 OK")
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["result"], {"done": True})
        self.assertIsNone(queue.take_approval(task_id, "e2e-worker"))

    def test_internal_queue_error_is_sanitized_and_idempotency_claim_is_completed(self):
        class BrokenQueue:
            def enqueue(self, _task):
                raise RuntimeError("PRIVATE_DATABASE_PATH_AND_SECRET")

        self.app.task_queue = BrokenQueue()
        body = json.dumps({
            "request_id": "internal-error-001",
            "task": {"title": "Count", "operation": "analyze_text",
                     "payload": {"text": "hello"}},
        }).encode()
        status, response = self.call(
            path="/v1/queue", body=body, nonce="nonce_internal_err_0001",
        )
        self.assertEqual(status, "500 Internal Server Error")
        self.assertEqual(response["error"], "internal_error")
        audit_text = self.audit.path.read_text(encoding="utf-8")
        self.assertIn("RuntimeError", audit_text)
        self.assertNotIn("PRIVATE_DATABASE_PATH_AND_SECRET", audit_text)

        replay_status, replay = self.call(
            path="/v1/queue", body=body, nonce="nonce_internal_err_0002",
        )
        self.assertEqual(replay_status, "200 OK")
        self.assertEqual(replay["error"], "internal_error")

    def test_signed_queue_request_is_durably_enqueued_without_inline_execution(self):
        from neel_core import TaskQueue
        self.app.task_queue = TaskQueue(self.root / "tasks.sqlite3")
        body = json.dumps({
            "request_id": "queued-request-001",
            "task": {"title": "Add", "operation": "calculate",
                     "payload": {"action": "add", "a": 2, "b": 3}},
        }).encode()
        status, response = self.call(path="/v1/queue", body=body,
                                     nonce="nonce_queue_test_000001")
        self.assertEqual(status, "202 Accepted")
        self.assertEqual(response["status"], "pending")
        stored = self.app.task_queue.get(response["task_id"])
        self.assertIsNotNone(stored)
        self.assertEqual(stored.status, "pending")
        self.assertFalse(any('"event": "task_received"' in line
                             for line in self.audit.path.read_text().splitlines()))


if __name__ == "__main__":
    unittest.main()
