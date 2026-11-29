import tempfile
import unittest
from pathlib import Path

from neel_core.independent_developer import IndependentDeveloperError
from neel_core.mission_control import MissionBudget, MissionPolicy, MissionSpec
from neel_core.mission_engine import MissionEngine, MissionEngineError


class FakeProvider:
    def __init__(self, response):
        self.response = response
        self.calls = 0

    def complete(self, *, system, user):
        self.calls += 1
        return self.response


class MissionEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "repo"
        (self.root / "src/neel_core").mkdir(parents=True)
        (self.root / "tests").mkdir()
        (self.root / "src/neel_core/sample.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.root / "tests/test_sample.py").write_text("def test_value(): pass\n", encoding="utf-8")
        self.policy = MissionPolicy(
            allowed_path_roots=("src/neel_core", "tests"),
            budget=MissionBudget(max_files=3, max_patch_bytes=4096),
        )
        self.spec = MissionSpec(
            mission_id="mission-engine-001",
            request="Change VALUE to 2",
            allowed_paths=("src/neel_core/sample.py",),
            acceptance_criteria=("VALUE equals 2",),
            policy=self.policy,
        )
        self.response = (
            '{"summary":"Update sample value","files":['
            '{"path":"src/neel_core/sample.py","content":"VALUE = 2\\n"}]}'
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_prepares_review_only_patch_and_hash_evidence(self):
        provider = FakeProvider(self.response)
        workspace = Path(self.temp.name) / "workspace"
        result = MissionEngine(provider).prepare(self.spec, self.root, workspace)
        self.assertEqual(result["status"], "review_only")
        self.assertEqual(result["changed_files"], ["src/neel_core/sample.py"])
        self.assertEqual((workspace / "src/neel_core/sample.py").read_text(), "VALUE = 2\n")
        self.assertTrue((workspace / ".neel-evidence/proposal.diff").is_file())
        self.assertTrue((workspace / ".neel-evidence/evidence.json").is_file())
        self.assertEqual(result["tests"], "not_run")
        self.assertFalse(result["git_write"])
        self.assertEqual((self.root / "src/neel_core/sample.py").read_text(), "VALUE = 1\n")
        self.assertEqual(provider.calls, 1)

    def test_document_mission_scans_only_exact_allowed_files(self):
        docs = self.root / "docs"
        docs.mkdir()
        (docs / "ANDROID_LOCAL_MODEL_SETUP_FA.md").write_text(
            "Install the local model safely.\n", encoding="utf-8"
        )
        (docs / "unrelated_large.md").write_bytes(b"x" * (40 * 1024))
        policy = MissionPolicy(
            allowed_path_roots=("docs",),
            budget=MissionBudget(max_files=3, max_patch_bytes=4096),
        )
        spec = MissionSpec(
            "mission-docs-001",
            "Improve the local model setup guide",
            ("docs/ANDROID_LOCAL_MODEL_SETUP_FA.md",),
            ("Keep the guide accurate",),
            policy,
        )
        provider = FakeProvider(
            '{"summary":"Clarify setup","files":['
            '{"path":"docs/ANDROID_LOCAL_MODEL_SETUP_FA.md",'
            '"content":"Install the local model safely and verify the endpoint.\\n"}]}'
        )
        workspace = Path(self.temp.name) / "docs-workspace"
        result = MissionEngine(provider).prepare(spec, self.root, workspace)
        self.assertEqual(result["status"], "review_only")
        self.assertEqual(
            result["changed_files"],
            ["docs/ANDROID_LOCAL_MODEL_SETUP_FA.md"],
        )
        self.assertTrue((workspace / "docs/unrelated_large.md").exists() is False)
        self.assertTrue((docs / "unrelated_large.md").exists())
        self.assertEqual(provider.calls, 1)

    def test_rejects_model_patch_outside_mission_scope(self):
        provider = FakeProvider(
            '{"summary":"bad","files":[{"path":"tests/test_sample.py","content":"x"}]}'
        )
        with self.assertRaisesRegex(MissionEngineError, "outside_mission_scope"):
            MissionEngine(provider).prepare(
                self.spec, self.root, Path(self.temp.name) / "workspace"
            )

    def test_rejects_patch_budget_overflow_before_workspace_creation(self):
        policy = MissionPolicy(
            allowed_path_roots=("src/neel_core",),
            budget=MissionBudget(max_files=1, max_patch_bytes=2),
        )
        spec = MissionSpec(
            "mission-engine-002", "change", ("src/neel_core/sample.py",),
            ("must change",), policy,
        )
        provider = FakeProvider(self.response)
        workspace = Path(self.temp.name) / "workspace"
        with self.assertRaisesRegex(MissionEngineError, "patch_budget_exceeded"):
            MissionEngine(provider).prepare(spec, self.root, workspace)
        self.assertFalse(workspace.exists())

    def test_rejects_workspace_inside_checkout_and_existing_workspace(self):
        provider = FakeProvider(self.response)
        with self.assertRaisesRegex(MissionEngineError, "outside_source_repository"):
            MissionEngine(provider).prepare(
                self.spec, self.root, self.root / "generated"
            )
        existing = Path(self.temp.name) / "existing"
        existing.mkdir()
        with self.assertRaisesRegex(MissionEngineError, "workspace_must_be_new"):
            MissionEngine(provider).prepare(self.spec, self.root, existing)

    def test_requires_validated_spec_and_provider(self):
        with self.assertRaises(MissionEngineError):
            MissionEngine(None)
        with self.assertRaises(MissionEngineError):
            MissionEngine(FakeProvider(self.response)).prepare(
                {}, self.root, Path(self.temp.name) / "workspace"
            )

    def test_invalid_provider_payload_fails_closed(self):
        provider = FakeProvider('{"summary":"bad","files":[{"path":"../escape.py","content":"x"}]}')
        with self.assertRaises(IndependentDeveloperError):
            MissionEngine(provider).prepare(
                self.spec, self.root, Path(self.temp.name) / "workspace"
            )


if __name__ == "__main__":
    unittest.main()
