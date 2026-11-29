"""Tests for the review-only independent developer command-line runner."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "neel_independent_developer.py"
SPEC = importlib.util.spec_from_file_location("neel_independent_developer_script", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


class FakeAgent:
    def prepare_advanced_mission(self, mission, source, workspace):
        source = Path(source).resolve()
        workspace = Path(workspace).resolve()
        self.workspace_was_external = not workspace.is_relative_to(source)
        workspace.mkdir(parents=True)
        (workspace / "src").mkdir()
        (workspace / "src" / "proposal.py").write_text("VALUE = 42\n", encoding="utf-8")
        evidence = workspace / ".neel-evidence"
        evidence.mkdir()
        (evidence / "evidence.json").write_text('{"status":"review_only"}\n', encoding="utf-8")
        return {
            "status": "review_only",
            "workspace": str(workspace),
            "evidence_directory": str(evidence),
            "changed_files": ["src/proposal.py"],
        }


class IndependentDeveloperScriptTests(unittest.TestCase):
    def test_runner_uses_external_writable_workspace_and_exports_review_artifacts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "checkout"
            source.mkdir()
            output = source / "neel-mission-output"
            agent = FakeAgent()
            with (
                patch.object(MODULE, "ROOT", source),
                patch.object(MODULE.AdvancedIndependentDeveloper, "from_env", return_value=agent),
                patch.object(sys, "argv", ["neel_independent_developer.py", "--mission", "Create proposal", "--output", str(output)]),
            ):
                result = MODULE.main()
            self.assertEqual(result, 0)
            self.assertTrue(agent.workspace_was_external)
            report = json.loads((output / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["workspace"], "workspace")
            self.assertEqual(report["evidence_directory"], "workspace/.neel-evidence")
            self.assertEqual((output / "workspace/src/proposal.py").read_text(encoding="utf-8"), "VALUE = 42\n")
            self.assertTrue((output / "workspace/.neel-evidence/evidence.json").is_file())

    def test_runner_refuses_to_overwrite_existing_output(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "existing"
            output.mkdir()
            with patch.object(sys, "argv", ["neel_independent_developer.py", "--mission", "Create proposal", "--output", str(output)]):
                self.assertEqual(MODULE.main(), 2)


if __name__ == "__main__":
    unittest.main()
