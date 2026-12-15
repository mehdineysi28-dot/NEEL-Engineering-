"""Focused smoke test for the NEEL independent developer mission pipeline.

Uses a deterministic fake provider so CI validates the real agent pipeline
without requiring a paid API key or making network requests.
"""
import json
import tempfile
import unittest
from pathlib import Path

from neel_core.independent_developer import (
    IndependentDeveloper,
    IndependentDeveloperError,
    apply_patch_to_isolated_workspace,
)


class DeterministicProvider:
    def __init__(self, response):
        self.response = response
        self.calls = 0

    def complete(self, *, system, user):
        self.calls += 1
        payload = json.loads(user)
        assert "repository_files" in payload
        assert "mission" in payload
        return json.dumps(self.response)


class IndependentDeveloperSmokeTest(unittest.TestCase):
    def test_agent_reads_plans_and_prepares_patch_without_touching_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "repo"
            (source / "src").mkdir(parents=True)
            (source / "src" / "sample.py").write_text("VALUE = 1\n", encoding="utf-8")
            workspace = root / "isolated"
            provider = DeterministicProvider({
                "summary": "Change the sample value for smoke testing.",
                "files": [{
                    "path": "src/sample.py",
                    "content": "VALUE = 2\n",
                }],
            })

            report = IndependentDeveloper(provider).prepare_mission(
                "Change VALUE from 1 to 2.",
                source,
                workspace,
            )

            self.assertEqual(provider.calls, 1)
            self.assertEqual(report["status"], "patch_prepared_for_review")
            self.assertEqual(report["execution"], "not_run")
            self.assertEqual(report["tests"], "not_run")
            self.assertFalse(report["git_write"])
            self.assertEqual(
                (workspace / "src" / "sample.py").read_text(encoding="utf-8"),
                "VALUE = 2\n",
            )
            self.assertEqual(
                (source / "src" / "sample.py").read_text(encoding="utf-8"),
                "VALUE = 1\n",
            )

    def test_agent_rejects_patch_outside_allowed_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "repo"
            (source / "src").mkdir(parents=True)
            (source / "src" / "sample.py").write_text("VALUE = 1\n", encoding="utf-8")
            workspace = root / "isolated"
            provider = DeterministicProvider({
                "summary": "Attempt path traversal.",
                "files": [{
                    "path": "../outside.py",
                    "content": "SHOULD_NOT_WRITE = True\n",
                }],
            })

            with self.assertRaises(IndependentDeveloperError):
                IndependentDeveloper(provider).prepare_mission(
                    "Try a path traversal.",
                    source,
                    workspace,
                )
            self.assertFalse((root / "outside.py").exists())


if __name__ == "__main__":
    unittest.main()
