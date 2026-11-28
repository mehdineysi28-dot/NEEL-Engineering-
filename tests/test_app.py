import os
import tempfile
import unittest
from unittest.mock import patch

from neel_core.app import build_bridge_from_environment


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
