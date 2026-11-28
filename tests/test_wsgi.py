import importlib
import os
import tempfile
import unittest
from unittest.mock import patch


class WSGIEntryPointTests(unittest.TestCase):
    def test_application_is_built_from_environment(self):
        with tempfile.TemporaryDirectory() as temp:
            env = {
                "NEEL_OWNER_ID": "owner-wsgi",
                "NEEL_APPROVAL_SECRET_HEX": "dd" * 32,
                "NEEL_BRIDGE_CLIENT_KEYS": '{"wsgi-client":"' + "ee" * 32 + '"}',
                "NEEL_STATE_DIR": temp,
            }
            with patch.dict(os.environ, env, clear=False):
                module = importlib.import_module("neel_core.wsgi")
                module = importlib.reload(module)
            self.assertTrue(callable(module.application))


if __name__ == "__main__":
    unittest.main()
