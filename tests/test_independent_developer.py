import json
import tempfile
import unittest
from pathlib import Path
from neel_core.independent_developer import (
    IndependentDeveloper, IndependentDeveloperError, ModelUnavailable,
    OpenAICompatibleProvider, apply_patch_to_isolated_workspace,
    create_isolated_workspace, generate_patch, scan_repository,
)

class FakeProvider:
    def __init__(self, response):
        self.response = response
        self.calls = 0
    def complete(self, *, system, user):
        self.calls += 1
        self.payload = json.loads(user)
        return json.dumps(self.response)

class IndependentDeveloperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        (self.source / "src/neel_core").mkdir(parents=True)
        (self.source / "tests").mkdir()
        (self.source / "src/neel_core/sample.py").write_text("def value():\n    return 1\n")
        (self.source / "tests/test_sample.py").write_text("def test_value():\n    assert True\n")
        (self.source / ".env").write_text("SECRET=do-not-read")
        (self.source / "secrets").mkdir()
        (self.source / "secrets/token.json").write_text("secret")
        self.workspace = self.root / "isolated"
    def tearDown(self):
        self.temp.cleanup()
    def test_scan_allowlist_excludes_secrets(self):
        snapshot = scan_repository(self.source)
        self.assertIn("src/neel_core/sample.py", snapshot.files)
        self.assertIn("tests/test_sample.py", snapshot.files)
        self.assertNotIn(".env", snapshot.files)
        self.assertNotIn("secrets/token.json", snapshot.files)
    def test_workspace_is_copy_not_source(self):
        create_isolated_workspace(self.source, self.workspace)
        self.assertTrue((self.workspace / ".neel-isolated-workspace").exists())
        self.assertFalse((self.workspace / ".env").exists())
        self.assertIn("return 1", (self.source / "src/neel_core/sample.py").read_text())
    def test_patch_applies_only_to_isolated_copy(self):
        create_isolated_workspace(self.source, self.workspace)
        patch = {"summary":"update", "files":[{"path":"src/neel_core/sample.py","content":"def value():\n    return 2\n"}]}
        result = apply_patch_to_isolated_workspace(self.workspace, patch)
        self.assertEqual(result.changed_files, ("src/neel_core/sample.py",))
        self.assertIn("return 2", (self.workspace / "src/neel_core/sample.py").read_text())
        self.assertIn("return 1", (self.source / "src/neel_core/sample.py").read_text())
    def test_patch_rejects_traversal_and_workflow_path(self):
        create_isolated_workspace(self.source, self.workspace)
        for path in ("../outside.py", ".github/workflows/evil.yml", "src/../../evil.py"):
            with self.subTest(path=path), self.assertRaises(IndependentDeveloperError):
                apply_patch_to_isolated_workspace(self.workspace, {"summary":"bad","files":[{"path":path,"content":"x"}]})
    def test_model_output_is_schema_validated(self):
        snapshot = scan_repository(self.source)
        provider = FakeProvider({"summary":"small fix","files":[{"path":"src/neel_core/sample.py","content":"x=2\n"}]})
        result = generate_patch("Fix value", snapshot, provider)
        self.assertEqual(len(result["files"]), 1)
        self.assertEqual(provider.calls, 1)
        self.assertIn("repository_files", provider.payload)
    def test_model_cannot_target_secret(self):
        provider = FakeProvider({"summary":"bad","files":[{"path":".env","content":"LEAK=1"}]})
        with self.assertRaises(IndependentDeveloperError):
            generate_patch("change", scan_repository(self.source), provider)
    def test_unmarked_workspace_rejected(self):
        self.workspace.mkdir()
        with self.assertRaises(IndependentDeveloperError):
            apply_patch_to_isolated_workspace(self.workspace, {"summary":"x","files":[]})
    def test_provider_requires_https_and_configuration(self):
        with self.assertRaises(IndependentDeveloperError):
            OpenAICompatibleProvider("http://example.test/api","key","model")
        with self.assertRaises(ModelUnavailable):
            OpenAICompatibleProvider.from_env()
    def test_provider_failure_removes_temporary_workspace(self):
        class BrokenProvider:
            def complete(self, *, system, user):
                raise RuntimeError("simulated provider outage")
        with self.assertRaises(RuntimeError):
            IndependentDeveloper(BrokenProvider()).prepare_mission(
                "test provider failure", self.source, self.workspace
            )
        self.assertFalse(self.workspace.exists())

    def test_end_to_end_does_not_execute_or_push(self):
        provider = FakeProvider({"summary":"fix","files":[{"path":"src/neel_core/sample.py","content":"def value():\n    return 9\n"}]})
        report = IndependentDeveloper(provider).prepare_mission("Fix function",self.source,self.workspace)
        self.assertEqual(report["status"],"patch_prepared_for_review")
        self.assertEqual(report["execution"],"not_run")
        self.assertEqual(report["tests"],"not_run")
        self.assertFalse(report["git_write"])
        self.assertFalse(report["merge"])
        self.assertFalse(report["deploy"])
        self.assertIn("return 9",(self.workspace/"src/neel_core/sample.py").read_text())

if __name__ == "__main__":
    unittest.main()
