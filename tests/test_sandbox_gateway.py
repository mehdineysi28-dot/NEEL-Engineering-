import io
import json
import unittest

from neel_core.sandbox_gateway import NEELSandboxGateway


class FakeQueue:
    def __init__(self, state="completed", result=None, error_code=None):
        self.state = state
        self.result = result or {"execution": "bubblewrap", "exit_code": 0, "stdout": "42\n", "stderr": "", "timed_out": False}
        self.error_code = error_code
        self.enqueued = None
        self.cancelled = False
        self.recent = []

    def list_for_owner(self, owner_id, *, limit):
        return self.recent[:limit]

    def enqueue_with_owner_limits(self, task_id, payload, **kwargs):
        now = kwargs["now"]
        recent_count = sum(1 for item in self.recent if item.get("created_at", 0) >= now - kwargs["window_seconds"])
        active_count = sum(1 for item in self.recent if item.get("state") in {"queued", "running"})
        if recent_count >= kwargs["max_recent"]:
            return {"created": False, "reason": "rate_limited"}
        if active_count >= kwargs["max_active"]:
            return {"created": False, "reason": "capacity_reached"}
        self.enqueued = (task_id, payload, kwargs)
        return {"created": True, "state": "queued", "attempts": 0}

    def get_for_owner(self, task_id, owner_id):
        return {
            "task_id": task_id,
            "state": self.state,
            "result": self.result,
            "error_code": self.error_code,
        }

    def cancel_for_owner(self, task_id, owner_id, *, now):
        self.cancelled = True
        return True


def request(app, method, path, *, token="t" * 32, body=None):
    raw = b"" if body is None else json.dumps(body).encode("utf-8")
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "HTTP_AUTHORIZATION": f"Bearer {token}" if token else "",
        "CONTENT_LENGTH": str(len(raw)),
        "wsgi.input": io.BytesIO(raw),
    }
    captured = {}
    def start_response(status, headers):
        captured["status"] = status
        captured["headers"] = dict(headers)
    output = b"".join(app(environ, start_response))
    captured["body"] = json.loads(output.decode("utf-8"))
    return captured


class SandboxGatewayTests(unittest.TestCase):
    def test_health_requires_bearer_token_and_reports_gateway(self):
        queue = FakeQueue()
        app = NEELSandboxGateway(queue, "t" * 32)
        denied = request(app, "GET", "/api/v1/sandbox/health", token="x" * 32)
        self.assertEqual(denied["status"], "401 Unauthorized")
        ok = request(app, "GET", "/api/v1/sandbox/health")
        self.assertEqual(ok["status"], "200 OK")
        self.assertEqual(ok["body"]["status"], "ok")
        self.assertEqual(ok["body"]["worker_liveness"], "verified_on_execution")

    def test_execute_enqueues_only_sandbox_python_and_returns_result(self):
        queue = FakeQueue()
        app = NEELSandboxGateway(queue, "t" * 32)
        response = request(app, "POST", "/api/v1/sandbox/execute", body={"source": "print(6 * 7)"})
        self.assertEqual(response["status"], "200 OK")
        self.assertTrue(response["body"]["ok"])
        self.assertEqual(response["body"]["stdout"], "42\n")
        self.assertEqual(queue.enqueued[1]["operation"], "sandbox_python")
        self.assertEqual(queue.enqueued[2]["owner_id"], "floot-sandbox-gateway")
        self.assertEqual(queue.enqueued[2]["max_attempts"], 1)

    def test_execute_rejects_unauthenticated_invalid_and_oversized_source(self):
        app = NEELSandboxGateway(FakeQueue(), "t" * 32)
        denied = request(app, "POST", "/api/v1/sandbox/execute", token="x" * 32, body={"source": "print(1)"})
        self.assertEqual(denied["status"], "401 Unauthorized")
        invalid = request(app, "POST", "/api/v1/sandbox/execute", body={"source": " "})
        self.assertEqual(invalid["status"], "400 Bad Request")
        oversized = request(app, "POST", "/api/v1/sandbox/execute", body={"source": "x" * 32769})
        self.assertEqual(oversized["status"], "413 Payload Too Large")

    def test_gateway_reports_truncated_worker_output(self):
        queue = FakeQueue(result={
            "execution": "bubblewrap", "exit_code": 0,
            "stdout": "partial", "stderr": "",
            "timed_out": False, "output_truncated": True,
        })
        app = NEELSandboxGateway(queue, "t" * 32)
        response = request(app, "POST", "/api/v1/sandbox/execute", body={"source": "print('x')"})
        self.assertEqual(response["status"], "200 OK")
        self.assertTrue(response["body"]["outputTruncated"])

    def test_sandbox_unavailable_is_reported_as_service_unavailable(self):
        queue = FakeQueue(state="failed", error_code="sandbox_unavailable")
        app = NEELSandboxGateway(queue, "t" * 32)
        response = request(app, "POST", "/api/v1/sandbox/execute", body={"source": "print(1)"})
        self.assertEqual(response["status"], "503 Service Unavailable")
        self.assertEqual(response["body"]["error"], "sandbox_unavailable")

    def test_disabled_sandbox_operation_is_reported_as_service_unavailable(self):
        queue = FakeQueue(state="failed", error_code="unsupported_operation")
        app = NEELSandboxGateway(queue, "t" * 32)
        response = request(app, "POST", "/api/v1/sandbox/execute", body={"source": "print(1)"})
        self.assertEqual(response["status"], "503 Service Unavailable")
        self.assertEqual(response["body"]["error"], "sandbox_disabled")

    def test_gateway_rate_limits_recent_tasks(self):
        queue = FakeQueue()
        queue.recent = [{"created_at": 999, "state": "completed"} for _ in range(10)]
        app = NEELSandboxGateway(queue, "t" * 32, clock=lambda: 1000)
        response = request(app, "POST", "/api/v1/sandbox/execute", body={"source": "print(1)"})
        self.assertEqual(response["status"], "429 Too Many Requests")
        self.assertEqual(response["body"]["error"], "sandbox_rate_limited")
        self.assertIsNone(queue.enqueued)

    def test_gateway_limits_concurrent_active_tasks(self):
        queue = FakeQueue()
        queue.recent = [{"created_at": 999, "state": "running"} for _ in range(2)]
        app = NEELSandboxGateway(queue, "t" * 32, clock=lambda: 1000)
        response = request(app, "POST", "/api/v1/sandbox/execute", body={"source": "print(1)"})
        self.assertEqual(response["status"], "429 Too Many Requests")
        self.assertEqual(response["body"]["error"], "sandbox_capacity_reached")
        self.assertIsNone(queue.enqueued)

    def test_gateway_fails_closed_without_a_configured_token(self):
        app = NEELSandboxGateway(FakeQueue(), None)
        response = request(app, "GET", "/api/v1/sandbox/health")
        self.assertEqual(response["status"], "401 Unauthorized")


if __name__ == "__main__":
    unittest.main()
