import io
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from neel_core.app import build_bridge_from_environment, build_application_from_environment
from neel_core.chat_api import hash_password


class AppFactoryTests(unittest.TestCase):
    def test_builds_bridge_from_environment(self):
        with tempfile.TemporaryDirectory() as temp:
            env = {
                "NEEL_OWNER_ID": "owner-test",
                "NEEL_APPROVAL_SECRET_HEX": "aa" * 32,
                "NEEL_BRIDGE_CLIENT_KEYS": '{"test-client":"' + "bb" * 32 + '"}',
                "NEEL_STATE_DIR": temp,
                "NEEL_BRIDGE_DB": "bridge.sqlite3",
                "NEEL_QUEUE_DB": "queue/worker.sqlite3",
            }
            with patch.dict(os.environ, env, clear=False):
                app = build_bridge_from_environment()
            self.assertTrue(callable(app))
            root = __import__("pathlib").Path(temp)
            bridge_db = root / "bridge.sqlite3"
            queue_db = root / "queue" / "worker.sqlite3"
            self.assertTrue(bridge_db.exists())
            self.assertTrue(queue_db.exists())
            with sqlite3.connect(bridge_db) as db:
                bridge_tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            with sqlite3.connect(queue_db) as db:
                queue_tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("used_nonces", bridge_tables)
            self.assertNotIn("worker_tasks", bridge_tables)
            self.assertIn("worker_tasks", queue_tables)
            self.assertNotIn("used_nonces", queue_tables)
            self.assertNotIn("requests", queue_tables)
            audit_path = __import__("pathlib").Path(temp) / "audit.jsonl"
            self.assertTrue(audit_path.parent.exists())
            app.audit.record("factory_test", marker="guarded")
            self.assertIn("factory_test", audit_path.read_text(encoding="utf-8"))

    def test_builds_integrated_application_from_environment(self):
        with tempfile.TemporaryDirectory() as temp:
            env = {
                "NEEL_OWNER_ID": "owner-test",
                "NEEL_APPROVAL_SECRET_HEX": "aa" * 32,
                "NEEL_BRIDGE_CLIENT_KEYS": '{"test-client":"' + "bb" * 32 + '"}',
                "NEEL_STATE_DIR": temp,
                "NEEL_BRIDGE_DB": "bridge.sqlite3",
                "NEEL_QUEUE_DB": "queue/worker.sqlite3",
                "NEEL_OWNER_USERNAME": "owner",
                "NEEL_OWNER_PASSWORD_PBKDF2": hash_password("a-long-test-password-2026", salt=b"p" * 16),
                "NEEL_PUBLIC_ORIGIN": "https://neel.example.test",
                "NEEL_MODEL_ENDPOINT": "https://api.example.test/v1/chat/completions",
                "NEEL_MODEL_API_KEY": "test-provider-key",
                "NEEL_MODEL_NAME": "test-model",
                "NEEL_SANDBOX_GATEWAY_TOKEN": "sandbox-gateway-test-token-32-bytes",
            }
            with patch.dict(os.environ, env, clear=False):
                app = build_application_from_environment()
            self.assertTrue(callable(app))
            self.assertTrue((__import__("pathlib").Path(temp) / "chat.sqlite3").exists())
            self.assertTrue((__import__("pathlib").Path(temp) / "projects.sqlite3").exists())
            self.assertIsNotNone(app.chat_api.project_memory)
            self.assertIsNotNone(app.development_task_api)
            self.assertTrue((__import__("pathlib").Path(temp) / "development.sqlite3").exists())
            self.assertIs(app.task_api.queue, app.bridge.queue)
            self.assertIs(app.sandbox_gateway.queue, app.bridge.queue)
            self.assertNotEqual(app.bridge.store.path, app.bridge.queue.store.path)

    def test_development_task_api_is_mounted_and_requires_chat_session(self):
        with tempfile.TemporaryDirectory() as temp:
            env = {
                "NEEL_OWNER_ID": "owner-test",
                "NEEL_APPROVAL_SECRET_HEX": "aa" * 32,
                "NEEL_BRIDGE_CLIENT_KEYS": '{"test-client":"' + "bb" * 32 + '"}',
                "NEEL_STATE_DIR": temp,
                "NEEL_BRIDGE_DB": "bridge.sqlite3",
                "NEEL_QUEUE_DB": "queue/worker.sqlite3",
                "NEEL_OWNER_USERNAME": "owner",
                "NEEL_OWNER_PASSWORD_PBKDF2": hash_password("a-long-test-password-2026", salt=b"p" * 16),
                "NEEL_PUBLIC_ORIGIN": "https://neel.example.test",
                "NEEL_MODEL_ENDPOINT": "https://api.example.test/v1/chat/completions",
                "NEEL_MODEL_API_KEY": "test-provider-key",
                "NEEL_MODEL_NAME": "test-model",
                "NEEL_SANDBOX_GATEWAY_TOKEN": "sandbox-gateway-test-token-32-bytes",
            }
            with patch.dict(os.environ, env, clear=False):
                app = build_application_from_environment()
            captured = {}
            environ = {"REQUEST_METHOD": "GET", "PATH_INFO": "/api/v1/development/tasks/example-task-01",
                       "CONTENT_LENGTH": "0", "wsgi.input": io.BytesIO(b"")}
            body = b"".join(app(environ, lambda status, headers: captured.update(status=status)))
            self.assertEqual(captured["status"], "401 Unauthorized")
            self.assertEqual(json.loads(body)["error"], "authentication_required")

    def test_sandbox_gateway_is_configured_on_the_shared_queue(self):
        with tempfile.TemporaryDirectory() as temp:
            env = {
                "NEEL_OWNER_ID": "owner-test",
                "NEEL_APPROVAL_SECRET_HEX": "aa" * 32,
                "NEEL_BRIDGE_CLIENT_KEYS": '{"test-client":"' + "bb" * 32 + '"}',
                "NEEL_STATE_DIR": temp,
                "NEEL_BRIDGE_DB": "bridge.sqlite3",
                "NEEL_QUEUE_DB": "queue/worker.sqlite3",
                "NEEL_OWNER_USERNAME": "owner",
                "NEEL_OWNER_PASSWORD_PBKDF2": hash_password("a-long-test-password-2026", salt=b"p" * 16),
                "NEEL_PUBLIC_ORIGIN": "https://neel.example.test",
                "NEEL_MODEL_ENDPOINT": "https://api.example.test/v1/chat/completions",
                "NEEL_MODEL_API_KEY": "test-provider-key",
                "NEEL_MODEL_NAME": "test-model",
                "NEEL_SANDBOX_GATEWAY_TOKEN": "sandbox-gateway-test-token-32-bytes",
            }
            with patch.dict(os.environ, env, clear=False):
                app = build_application_from_environment()
            self.assertIsNotNone(app.sandbox_gateway)
            self.assertIs(app.sandbox_gateway.queue, app.bridge.queue)
            self.assertEqual(app.sandbox_gateway.token, env["NEEL_SANDBOX_GATEWAY_TOKEN"])

    def test_integrated_router_protects_sandbox_gateway_with_server_token(self):
        with tempfile.TemporaryDirectory() as temp:
            token = "sandbox-gateway-test-token-32-bytes"
            env = {
                "NEEL_OWNER_ID": "owner-test",
                "NEEL_APPROVAL_SECRET_HEX": "aa" * 32,
                "NEEL_BRIDGE_CLIENT_KEYS": '{"test-client":"' + "bb" * 32 + '"}',
                "NEEL_STATE_DIR": temp,
                "NEEL_BRIDGE_DB": "bridge.sqlite3",
                "NEEL_QUEUE_DB": "queue/worker.sqlite3",
                "NEEL_OWNER_USERNAME": "owner",
                "NEEL_OWNER_PASSWORD_PBKDF2": hash_password("a-long-test-password-2026", salt=b"p" * 16),
                "NEEL_PUBLIC_ORIGIN": "https://neel.example.test",
                "NEEL_MODEL_ENDPOINT": "https://api.example.test/v1/chat/completions",
                "NEEL_MODEL_API_KEY": "test-provider-key",
                "NEEL_MODEL_NAME": "test-model",
                "NEEL_SANDBOX_GATEWAY_TOKEN": token,
            }
            with patch.dict(os.environ, env, clear=False):
                app = build_application_from_environment()

            def call(auth):
                captured = {}
                environ = {
                    "REQUEST_METHOD": "GET",
                    "PATH_INFO": "/api/v1/sandbox/health",
                    "HTTP_AUTHORIZATION": auth,
                    "CONTENT_LENGTH": "0",
                    "wsgi.input": io.BytesIO(b""),
                }
                def start_response(status, headers):
                    captured["status"] = status
                captured["body"] = b"".join(app(environ, start_response))
                return captured

            denied = call("Bearer " + "x" * 32)
            self.assertEqual(denied["status"], "401 Unauthorized")
            self.assertEqual(json.loads(denied["body"])["error"], "authentication_required")
            allowed = call("Bearer " + token)
            self.assertEqual(allowed["status"], "200 OK")
            self.assertEqual(json.loads(allowed["body"])["service"], "neel-sandbox-gateway")

    def test_rejects_missing_owner(self):
        env = {
            "NEEL_OWNER_ID": "",
            "NEEL_APPROVAL_SECRET_HEX": "aa" * 32,
            "NEEL_BRIDGE_CLIENT_KEYS": '{"test-client":"' + "bb" * 32 + '"}',
        }
        with patch.dict(os.environ, env, clear=False):
            with self.assertRaises(RuntimeError):
                build_bridge_from_environment()


if __name__ == "__main__":
    unittest.main()
