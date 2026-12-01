import json
import os
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "neel_local_model_preflight.py"


class LocalModelPreflightScriptTests(unittest.TestCase):
    def run_script(self, *, mode="local", provider_response=None):
        response = provider_response or json.dumps({
            "status": "ready",
            "message": "NEEL local model connection successful",
        })
        code = """
import runpy
from unittest.mock import patch
from neel_core.independent_developer import LocalOpenAICompatibleProvider
provider = LocalOpenAICompatibleProvider('http://127.0.0.1:8080/v1/chat/completions', 'test-model')
with patch.dict('os.environ', {'NEEL_MODEL_PROVIDER': %r}, clear=True):
    with patch('neel_core.independent_developer.model_provider_from_env', return_value=provider):
        with patch.object(provider, 'complete', return_value=%r):
            runpy.run_path(%r, run_name='__main__')
""" % (mode, response, str(SCRIPT))
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT / "src")
        return subprocess.run(
            [sys.executable, "-c", code],
            cwd=ROOT,
            env=env,
            text=True,
            capture_output=True,
            timeout=10,
        )

    def test_preflight_requires_explicit_local_mode(self):
        result = self.run_script(mode="cloud")
        self.assertEqual(result.returncode, 3)
        self.assertIn("set_NEEL_MODEL_PROVIDER_local_explicitly", result.stdout)

    def test_preflight_reports_success_for_valid_model_json(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "success")
        self.assertEqual(report["provider_mode"], "local")
        self.assertTrue(report["model_response_valid_json"])
        self.assertFalse(report["cloud_fallback"])

    def test_preflight_rejects_non_json_model_response(self):
        result = self.run_script(provider_response="not json")
        self.assertEqual(result.returncode, 1)
        self.assertIn("model_response_was_not_expected_json", result.stdout)


if __name__ == "__main__":
    unittest.main()
