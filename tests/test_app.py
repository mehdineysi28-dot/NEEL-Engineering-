import os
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
            }
            with patch.dict(os.environ, env, clear=False):
                app = build_bridge_from_environment()
            self.assertTrue(callable(app))
            self.assertTrue((__import__("pathlib").Path(temp) / "bridge.sqlite3").exists())
            audit_path = __import__("pathlib").Path(temp) / "audit.jsonl"
            self.assertTrue(audit_path.parent.exists())
            app.audit.record("factory_test", marker="guarded")
            self.assertIn("factory_test", audit_path.read_text(encoding="utf-8"))

    def test_integrated_application_disables_bridge_by_default(self):
        with tempfile.TemporaryDirectory() as temp:
            env = {
                "NEEL_BRIDGE_ENABLED": "false",
                "NEEL_STATE_DIR": temp,
                "NEEL_OWNER_USERNAME": "owner",
                "NEEL_OWNER_PASSWORD_PBKDF2": hash_password("a-long-test-password-2026", salt=b"p" * 16),
                "NEEL_PUBLIC_ORIGIN": "https://neel.example.test",
                "NEEL_MODEL_ENDPOINT": "https://api.example.test/v1/chat/completions",
                "NEEL_MODEL_API_KEY": "test-provider-key",
                "NEEL_MODEL_NAME": "test-model",
            }
            with patch.dict(os.environ, env, clear=False):
                app = build_application_from_environment()
            self.assertTrue(callable(app))
            self.assertIsNone(app.bridge)
            self.assertTrue((__import__("pathlib").Path(temp) / "chat.sqlite3").exists())
            self.assertTrue((__import__("pathlib").Path(temp) / "projects.sqlite3").exists())
            self.assertIsNotNone(app.chat_api.project_memory)

            captured = {}
            def start_response(status, headers):
                captured["status"] = status
            result = b"".join(app(
                {"PATH_INFO": "/v1/tasks", "REQUEST_METHOD": "GET"},
                start_response,
            ))
            self.assertEqual(captured["status"], "404 Not Found")
            self.assertIn(b'"error":"bridge_disabled"', result)

    def test_explicit_opt_in_builds_bridge(self):
        with tempfile.TemporaryDirectory() as temp:
            env = {
                "NEEL_BRIDGE_ENABLED": "true",
                "NEEL_OWNER_ID": "owner-test",
                "NEEL_APPROVAL_SECRET_HEX": "aa" * 32,
                "NEEL_BRIDGE_CLIENT_KEYS": '{"test-client":"' + "bb" * 32 + '"}',
                "NEEL_STATE_DIR": temp,
                "NEEL_OWNER_USERNAME": "owner",
                "NEEL_OWNER_PASSWORD_PBKDF2": hash_password("a-long-test-password-2026", salt=b"p" * 16),
                "NEEL_PUBLIC_ORIGIN": "https://neel.example.test",
                "NEEL_MODEL_ENDPOINT": "https://api.example.test/v1/chat/completions",
                "NEEL_MODEL_API_KEY": "test-provider-key",
                "NEEL_MODEL_NAME": "test-model",
            }
            with patch.dict(os.environ, env, clear=False):
                app = build_application_from_environment()
            self.assertIsNotNone(app.bridge)


if __name__ == "__main__":
    unittest.main()
