import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from neel_core.task_api import NEELTaskAPI
from neel_core.worker_queue import PersistentTaskQueue, QueueStore
from neel_core.worker_runtime import WorkerRuntime
from neel_core.worker_service import concrete_volume
from neel_core.development_agent import build_read_only_development_plan


class FakeStore:
    @staticmethod
    def digest(value):
        return "owner-rate-key"

    @staticmethod
    def claim_chat_attempt(owner_hash):
        return True

    def session(self, token):
        return {"token_hash": "owner-session"} if token == "valid-session" else None


class FakeChatAPI:
    public_origin = "https://neel.example.test"
    username = "owner-one"
    store = FakeStore()
    project_memory = None

    @staticmethod
    def _cookie(environ):
        return "valid-session" if environ.get("HTTP_COOKIE") == "session=valid-session" else ""

    @staticmethod
    def _csrf_matches(session, supplied):
        return supplied == "valid-csrf"

    @staticmethod
    def _json_body(environ):
        length = int(environ.get("CONTENT_LENGTH") or "0")
        return json.loads(environ["wsgi.input"].read(length))


class TaskAPITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        queue_store = QueueStore(self.root / "queue.sqlite3")
        self.queue = PersistentTaskQueue(queue_store)
        self.api = NEELTaskAPI(FakeChatAPI(), self.queue, clock=lambda: 100, enable_sandbox_python=True)

    def tearDown(self):
        self.temp.cleanup()

    def request(self, method, path, body=None, *, owner="owner-one", csrf=True):
        raw = json.dumps(body or {}).encode()
        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(raw)),
            "wsgi.input": io.BytesIO(raw),
            "HTTP_COOKIE": "session=valid-session",
            "HTTP_ORIGIN": "https://neel.example.test",
            "HTTP_X_CSRF_TOKEN": "valid-csrf" if csrf else "wrong",
        }
        original = FakeChatAPI.username
        FakeChatAPI.username = owner
        captured = {}
        def start_response(status, headers):
            captured["status"] = status
            captured["headers"] = headers
        try:
            response = b"".join(self.api(environ, start_response))
        finally:
            FakeChatAPI.username = original
        return captured["status"], json.loads(response)

    def test_submit_task_returns_202_and_persists_owner_scope(self):
        status, body = self.request("POST", "/api/v1/tasks", {
            "task_id": "task-api-0001",
            "operation": "calculate",
            "payload": {"action": "add", "a": 2, "b": 3},
        })
        self.assertEqual(status, "202 Accepted")
        self.assertEqual(body["status"], "queued")
        task = self.queue.get_for_owner("task-api-0001", "owner-one")
        self.assertEqual(task["payload"]["payload"]["a"], 2)


    def test_task_list_contains_only_authenticated_owners_tasks(self):
        self.queue.enqueue(
            "task-list-a001", {"operation": "analyze_text", "payload": {"text": "a"}},
            now=100, owner_id="owner-one",
        )
        self.queue.enqueue(
            "task-list-b001", {"operation": "analyze_text", "payload": {"text": "b"}},
            now=100, owner_id="owner-two",
        )
        status, body = self.request("GET", "/api/v1/tasks")
        self.assertEqual(status, "200 OK")
        self.assertEqual([item["task_id"] for item in body["tasks"]], ["task-list-a001"])

    def test_task_status_is_private_to_authenticated_owner(self):
        self.queue.enqueue(
            "task-api-0002", {"operation": "analyze_text", "payload": {"text": "hello"}},
            now=100, owner_id="owner-one",
        )
        self.assertEqual(self.request("GET", "/api/v1/tasks/task-api-0002", owner="owner-two")[0], "404 Not Found")
        status, body = self.request("GET", "/api/v1/tasks/task-api-0002")
        self.assertEqual(status, "200 OK")
        self.assertEqual(body["status"], "queued")

    def test_owner_can_cancel_queued_task(self):
        self.queue.enqueue(
            "task-api-0003", {"operation": "analyze_text", "payload": {"text": "hello"}},
            now=100, owner_id="owner-one",
        )
        status, body = self.request("POST", "/api/v1/tasks/task-api-0003/cancel")
        self.assertEqual(status, "200 OK")
        self.assertEqual(body["status"], "cancelled")
        task = self.queue.get_for_owner("task-api-0003", "owner-one")
        self.assertEqual(task["error_code"], "cancelled")

    def test_task_submission_requires_csrf(self):
        status, _ = self.request("POST", "/api/v1/tasks", {
            "operation": "analyze_text", "payload": {"text": "hello"},
        }, csrf=False)
        self.assertEqual(status, "403 Forbidden")


    def test_task_runs_through_queue_worker_and_owner_status_api(self):
        status, body = self.request("POST", "/api/v1/tasks", {
            "task_id": "task-api-e2e1",
            "operation": "calculate",
            "payload": {"action": "add", "a": 7, "b": 5},
        })
        self.assertEqual(status, "202 Accepted")
        runtime = WorkerRuntime(
            self.queue, "task-api-worker",
            {"calculate": lambda payload, context: {"result": payload["a"] + payload["b"]}},
        )
        outcome = runtime.run_once(now=101)
        self.assertEqual(outcome["status"], "completed")
        status, body = self.request("GET", "/api/v1/tasks/task-api-e2e1")
        self.assertEqual(status, "200 OK")
        self.assertEqual(body["status"], "completed")
        self.assertEqual(body["result"], {"result": 12})

    def test_sandbox_python_is_disabled_by_default(self):
        disabled_api = NEELTaskAPI(FakeChatAPI(), self.queue, clock=lambda: 100, enable_sandbox_python=False)
        previous = self.api
        self.api = disabled_api
        try:
            status, body = self.request("POST", "/api/v1/tasks", {
                "operation": "sandbox_python", "payload": {"code": "print(1)"},
            })
        finally:
            self.api = previous
        self.assertEqual(status, "400 Bad Request")
        self.assertEqual(body["error"], "invalid_task_request")

    def test_submit_sandbox_python_task_is_owner_scoped_and_bounded(self):
        status, body = self.request("POST", "/api/v1/tasks", {
            "task_id": "task-sandbox-001",
            "operation": "sandbox_python",
            "payload": {"code": "print(6 * 7)"},
        })
        self.assertEqual(status, "202 Accepted")
        self.assertEqual(body["status"], "queued")
        task = self.queue.get_for_owner("task-sandbox-001", "owner-one")
        self.assertEqual(task["payload"]["operation"], "sandbox_python")
        self.assertEqual(task["payload"]["payload"]["code"], "print(6 * 7)")

    def test_submit_sandbox_python_rejects_oversized_or_extra_payload(self):
        for payload in ({"code": "x" * 32769}, {"code": "print(1)", "shell": True}):
            with self.subTest(payload_size=len(payload.get("code", ""))):
                status, body = self.request("POST", "/api/v1/tasks", {
                    "operation": "sandbox_python", "payload": payload,
                })
                self.assertEqual(status, "400 Bad Request")
                self.assertEqual(body["error"], "invalid_task_request")

    def test_submit_concrete_volume_task(self):
        status, body = self.request("POST", "/api/v1/tasks", {
            "task_id": "task-concrete-001",
            "operation": "concrete_volume",
            "payload": {"length_m": 5, "width_m": 4, "thickness_m": 0.2},
        })
        self.assertEqual(status, "202 Accepted")
        self.assertEqual(body["status"], "queued")
        task = self.queue.get_for_owner("task-concrete-001", "owner-one")
        self.assertEqual(task["payload"]["operation"], "concrete_volume")
        runtime = WorkerRuntime(self.queue, "concrete-worker", {"concrete_volume": concrete_volume})
        outcome = runtime.run_once(now=101)
        self.assertEqual(outcome["status"], "completed")
        status, result = self.request("GET", "/api/v1/tasks/task-concrete-001")
        self.assertEqual(status, "200 OK")
        self.assertEqual(result["result"]["volume_m3"], 4.0)

    def test_concrete_volume_rejects_invalid_dimensions(self):
        status, body = self.request("POST", "/api/v1/tasks", {
            "operation": "concrete_volume",
            "payload": {"length_m": 5, "width_m": -4, "thickness_m": 0.2},
        })
        self.assertEqual(status, "400 Bad Request")
        self.assertEqual(body["error"], "invalid_task_request")

    def test_unsupported_operation_is_rejected(self):
        status, body = self.request("POST", "/api/v1/tasks", {
            "operation": "shell", "payload": {"command": "id"},
        })
        self.assertEqual(status, "400 Bad Request")
        self.assertEqual(body["error"], "invalid_task_request")


    def test_development_mission_is_submitted_with_owner_limits_and_runs_read_only(self):
        status, body = self.request("POST", "/api/v1/tasks", {
            "task_id": "dev-mission-001",
            "operation": "development_plan",
            "payload": {"request": "Review the engineering core and identify the next safe implementation step."},
        })
        self.assertEqual(status, "202 Accepted")
        self.assertEqual(body["status"], "queued")
        task = self.queue.get_for_owner("dev-mission-001", "owner-one")
        self.assertEqual(task["project_id"], "general")
        runtime = WorkerRuntime(self.queue, "development-plan-worker", {
            "development_plan": build_read_only_development_plan,
        })
        outcome = runtime.run_once(now=101)
        self.assertEqual(outcome["status"], "completed")
        self.assertEqual(outcome["result"]["mode"], "read_only_planning")
        self.assertFalse(outcome["result"]["safety"]["repository_write"])
        status, result = self.request("GET", "/api/v1/tasks/dev-mission-001")
        self.assertEqual(status, "200 OK")
        self.assertEqual(result["status"], "completed")

    def test_development_mission_rejects_invalid_payload(self):
        for payload in ({"text": "wrong field"}, {"request": " "}, {"request": "x" * 4001}):
            with self.subTest(payload=payload):
                status, body = self.request("POST", "/api/v1/tasks", {
                    "operation": "development_plan", "payload": payload,
                })
                self.assertEqual(status, "400 Bad Request")
                self.assertEqual(body["error"], "invalid_task_request")


if __name__ == "__main__":
    unittest.main()
