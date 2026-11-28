import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class WSGIEntryPointTests(unittest.TestCase):
    def test_chat_factory_secures_state_directory_without_bridge_factory(self):
        from pathlib import Path
        from neel_core.app import build_chat_api_from_environment
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / "private-state"
            state.mkdir()
            os.chmod(state, 0o755)
            env = {
                "NEEL_STATE_DIR": str(state),
                "NEEL_OWNER_USERNAME": "owner",
                "NEEL_OWNER_PASSWORD_PBKDF2": "11" * 16 + "$" + "22" * 32,
                "NEEL_PUBLIC_ORIGIN": "https://neel.example.test",
                "NEEL_MODEL_ENDPOINT": "https://api.example.test/v1/chat/completions",
                "NEEL_MODEL_API_KEY": "test-provider-key",
                "NEEL_MODEL_NAME": "test-model",
            }
            with patch.dict(os.environ, env, clear=False):
                api = build_chat_api_from_environment()
            self.assertTrue(callable(api))
            self.assertEqual(state.stat().st_mode & 0o777, 0o700)

    def test_application_is_built_from_environment(self):
        with tempfile.TemporaryDirectory() as temp:
            env = {
                "NEEL_OWNER_ID": "owner-wsgi",
                "NEEL_APPROVAL_SECRET_HEX": "dd" * 32,
                "NEEL_BRIDGE_CLIENT_KEYS": '{"wsgi-client":"' + "ee" * 32 + '"}',
                "NEEL_STATE_DIR": temp,
                "NEEL_OWNER_USERNAME": "owner",
                "NEEL_OWNER_PASSWORD_PBKDF2": "11111111111111111111111111111111$" + "22" * 32,
                "NEEL_PUBLIC_ORIGIN": "https://neel.example.test",
                "NEEL_MODEL_ENDPOINT": "https://api.example.test/v1/chat/completions",
                "NEEL_MODEL_API_KEY": "test-provider-key",
                "NEEL_MODEL_NAME": "test-model",
            }
            with patch.dict(os.environ, env, clear=False):
                module = importlib.import_module("neel_core.wsgi")
                module = importlib.reload(module)
            self.assertTrue(callable(module.application))
            self.assertIsNotNone(module.application.task_api)
            self.assertIsNotNone(module.application.bridge.queue)
            approval_db = Path(temp) / "approval-nonces.sqlite3"
            self.assertTrue(approval_db.is_file())
            self.assertEqual(approval_db.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
