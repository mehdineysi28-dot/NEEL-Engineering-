import json
import tempfile
import unittest
from pathlib import Path

from neel_core.advanced_independent_developer import AdvancedIndependentDeveloper
from neel_core.independent_developer import IndependentDeveloperError


class SequenceProvider:
    def __init__(self):
        self.responses = [
            {
                "title": "Small implementation",
                "summary": "Add a safe module",
                "tasks": [{
                    "id": "add_module",
                    "title": "Add module",
                    "objective": "Create a small source module",
                    "depends_on": [],
                    "acceptance_criteria": ["The module is present in the proposal"],
                    "risk": "low",
                    "allowed_paths": ["src/example.py"],
                }],
            },
            {
                "summary": "Add a tiny module for evidence testing",
                "files": [{
                    "path": "src/example.py",
                    "content": "VALUE = 7\n",
                }],
            },
        ]

    def complete(self, *, system, user):
        return json.dumps(self.responses.pop(0))


class AdvancedIndependentDeveloperTests(unittest.TestCase):
    def test_creates_review_only_diff_hashes_and_audit_without_touching_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "repo"
            (source / "src").mkdir(parents=True)
            (source / "src" / "existing.py").write_text("VALUE = 1\n", encoding="utf-8")
            workspace = root / "proposal" / "workspace"
            agent = AdvancedIndependentDeveloper(SequenceProvider())

            report = agent.prepare_advanced_mission(
                "Add a small example module",
                source,
                workspace,
            )

            evidence_dir = workspace / ".neel-evidence"
            evidence = json.loads((evidence_dir / "evidence.json").read_text(encoding="utf-8"))
            diff = (evidence_dir / "proposal.diff").read_bytes()
            audit = (evidence_dir / "audit.jsonl").read_text(encoding="utf-8").splitlines()

            self.assertEqual(report["status"], "review_only")
            self.assertEqual(report["agent_version"], "2.0.0")
            self.assertFalse(report["git_write"])
            self.assertEqual(report["execution"], "not_run")
            self.assertEqual(evidence["diff"]["sha256"], agent._sha256(diff))
            self.assertEqual(evidence["changed_files"][0]["sha256"], agent._sha256(b"VALUE = 7\n"))
            self.assertGreaterEqual(len(audit), 4)
            self.assertFalse((source / "src" / "example.py").exists())
            self.assertIn("VALUE = 7", diff.decode("utf-8"))

    def test_refuses_workspace_inside_scanned_source_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "repo"
            (source / "src").mkdir(parents=True)
            agent = AdvancedIndependentDeveloper(SequenceProvider())
            with self.assertRaises(IndependentDeveloperError):
                agent.prepare_advanced_mission(
                    "Add a small example module",
                    source,
                    source / "src" / "workspace",
                )

    def test_refuses_workspace_inside_unscanned_repository_root(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "repo"
            (source / "src").mkdir(parents=True)
            agent = AdvancedIndependentDeveloper(SequenceProvider())
            workspace = source / "untracked-workspace"
            with self.assertRaisesRegex(IndependentDeveloperError, "workspace_must_be_outside_source_repository"):
                agent.prepare_advanced_mission(
                    "Add a small example module",
                    source,
                    workspace,
                )
            self.assertFalse(workspace.exists())

    def test_refuses_workspace_inside_arbitrary_nested_repository_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "repo"
            (source / "src").mkdir(parents=True)
            agent = AdvancedIndependentDeveloper(SequenceProvider())
            workspace = source / "cache" / "isolated"
            with self.assertRaisesRegex(IndependentDeveloperError, "workspace_must_be_outside_source_repository"):
                agent.prepare_advanced_mission(
                    "Add a small example module",
                    source,
                    workspace,
                )
            self.assertFalse((source / "cache").exists())


if __name__ == "__main__":
    unittest.main()
