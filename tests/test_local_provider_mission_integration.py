"""Loopback HTTP integration proof for the local-model developer pipeline.

The test uses a deterministic local HTTP fixture, not a real language model.
It verifies the real HTTP adapter, response envelope, patch validation, and
review-only workspace boundary without network access or cloud credentials.
"""
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from neel_core.independent_developer import (
    IndependentDeveloper,
    LocalOpenAICompatibleProvider,
)


class LocalProviderMissionIntegrationTests(unittest.TestCase):
    def test_loopback_provider_prepares_review_only_patch(self):
        received = {}
        model_patch = {
            "summary": "Clarify the sample module documentation.",
            "files": [
                {
                    "path": "src/neel_core/sample.py",
                    "content": '"""A clearer sample module."""\nVALUE = 42\n',
                }
            ],
        }

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received["authorization"] = self.headers.get("Authorization")
                received["body"] = json.loads(
                    self.rfile.read(int(self.headers["Content-Length"]))
                )
                envelope = {
                    "choices": [
                        {"message": {"content": json.dumps(model_patch)}}
                    ]
                }
                payload = json.dumps(envelope).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                source = root / "source"
                (source / "src/neel_core").mkdir(parents=True)
                (source / "src/neel_core/sample.py").write_text(
                    "VALUE = 1\n", encoding="utf-8"
                )
                workspace = root / "isolated"
                provider = LocalOpenAICompatibleProvider(
                    f"http://127.0.0.1:{server.server_port}/v1/chat/completions",
                    "fixture-local-model",
                    timeout_seconds=5,
                )

                report = IndependentDeveloper(provider).prepare_mission(
                    "Make a small documentation improvement to the sample module.",
                    source,
                    workspace,
                )

                self.assertEqual(report["status"], "patch_prepared_for_review")
                self.assertEqual(
                    report["changed_files"], ["src/neel_core/sample.py"]
                )
                self.assertEqual(report["execution"], "not_run")
                self.assertEqual(report["tests"], "not_run")
                self.assertTrue(report["owner_approval_required"])
                self.assertFalse(report["git_write"])
                self.assertFalse(report["merge"])
                self.assertFalse(report["deploy"])
                self.assertEqual(
                    (workspace / "src/neel_core/sample.py").read_text(
                        encoding="utf-8"
                    ),
                    model_patch["files"][0]["content"],
                )
                self.assertEqual(
                    (source / "src/neel_core/sample.py").read_text(
                        encoding="utf-8"
                    ),
                    "VALUE = 1\n",
                )
                self.assertIsNone(received["authorization"])
                self.assertEqual(
                    received["body"]["model"], "fixture-local-model"
                )
                self.assertEqual(
                    received["body"]["response_format"],
                    {"type": "json_object"},
                )
        finally:
            server.shutdown()
            thread.join(timeout=2)
            server.server_close()


if __name__ == "__main__":
    unittest.main()
