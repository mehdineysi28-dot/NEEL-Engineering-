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
            state = __import__("pathlib").Path(temp)
            self.assertTrue((state / "bridge.sqlite3").exists())
            self.assertTrue((state / "approval_replay.sqlite3").exists())

    def test_rejects_missing_owner(self):
        env = {
            "NEEL_OWNER_ID": "",
            "NEEL_APPROVAL_SECRET_HEX": "aa" * 32,
            "NEEL_BRIDGE_CLIENT_KEYS": '{"test-client":"' + "bb" * 32 + '"}',
        }
        with patch.dict(os.environ, env, clear=False):
            with self.assertRaises(RuntimeError):
                build_bridge_from_environment()

    def test_application_factory_wires_durable_queue_and_worker(self):
        with tempfile.TemporaryDirectory() as temp:
            env = {
                "NEEL_OWNER_ID": "owner-test",
                "NEEL_APPROVAL_SECRET_HEX": "aa" * 32,
                "NEEL_BRIDGE_CLIENT_KEYS": '{"test-client":"' + "bb" * 32 + '"}',
                "NEEL_STATE_DIR": temp,
                "NEEL_WORKER_ID": "worker-from-env",
            }
            with patch.dict(os.environ, env, clear=False):
                app = build_bridge_from_environment()
            self.assertTrue(hasattr(app, "task_queue"))
            self.assertTrue(hasattr(app, "task_worker"))
            self.assertEqual(app.task_worker.worker_id, "worker-from-env")
            self.assertTrue((__import__("pathlib").Path(temp) / "tasks.sqlite3").exists())


if __name__ == "__main__":
    unittest.main()
