import tempfile
import unittest
from pathlib import Path

from neel_core.development_core import DevelopmentTask
from neel_core.development_store import DevelopmentTaskStore
from neel_core.repair_loop import (
    BoundedRepairLoop, RepairLoopBlocked, RepairLoopError,
)


class FakeExecutor:
    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    def execute(self, workspace, changed_files):
        self.calls.append((Path(workspace), list(changed_files)))
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class BoundedRepairLoopTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.source = root / "repo"
        (self.source / "src").mkdir(parents=True)
        self.database = root / "state.sqlite3"
        self.store = DevelopmentTaskStore(self.database)
        self.task = DevelopmentTask.create(
            "task-0001", "owner-1", "project-1", "Fix the failing unit test"
        )
        self.store.create(self.task)
        self.root = root
        self.proposals = []

    def prepare(self, request, source, workspace):
        workspace = Path(workspace)
        workspace.mkdir(parents=True)
        (workspace / "src").mkdir()
        (workspace / "src" / "module.py").write_text("VALUE = 1\\n", encoding="utf-8")
        self.proposals.append((request, Path(source), workspace))
        return {"status": "review_only", "changed_files": ["src/module.py"]}

    def make_loop(self, results, max_attempts=3):
        executor = FakeExecutor(results)
        loop = BoundedRepairLoop(
            self.store, self.prepare, executor,
            lambda attempt: self.root / f"workspace-{attempt}",
            max_attempts=max_attempts,
        )
        return loop, executor

    def test_retries_failed_tests_and_stops_after_success(self):
        loop, executor = self.make_loop([
            {"returncode": 1, "stdout": "failed", "stderr": "assertion"},
            {"returncode": 0, "stdout": "OK", "stderr": ""},
        ])
        result = loop.run_from_source(self.task.task_id, self.task.owner_id, self.source)
        self.assertEqual(result["status"], "passed_review_only")
        self.assertEqual(result["attempts_used"], 2)
        self.assertEqual(len(executor.calls), 2)
        self.assertEqual(self.proposals[1][1], self.root / "workspace-1")
        self.assertIn("assertion", self.proposals[1][0])
        events = self.store.events(self.task.task_id, self.task.owner_id)
        self.assertEqual(
            [event["event"] for event in events],
            ["task_created", "mission_checkpoint", "repair_attempt_completed",
             "mission_checkpoint", "repair_attempt_completed"],
        )
        self.assertFalse(result["git_write"])

    def test_exhaustion_is_bounded_to_three_attempts(self):
        loop, executor = self.make_loop([
            {"returncode": 1, "stdout": "", "stderr": "one"},
            {"returncode": 1, "stdout": "", "stderr": "two"},
            {"returncode": 1, "stdout": "", "stderr": "three"},
        ])
        result = loop.run_from_source(self.task.task_id, self.task.owner_id, self.source)
        self.assertEqual(result["status"], "repair_exhausted")
        self.assertEqual(result["attempts_used"], 3)
        self.assertEqual(len(executor.calls), 3)

    def test_sandbox_failure_blocks_without_host_fallback_or_retry(self):
        loop, executor = self.make_loop([RuntimeError("sandbox unavailable")])
        with self.assertRaises(RepairLoopBlocked):
            loop.run_from_source(self.task.task_id, self.task.owner_id, self.source)
        self.assertEqual(len(executor.calls), 1)
        events = self.store.events(self.task.task_id, self.task.owner_id)
        self.assertEqual(events[-1]["event"], "mission_recovery_blocked")

    def test_timeout_stops_without_another_repair_attempt(self):
        loop, executor = self.make_loop([
            {"returncode": 124, "stdout": "", "stderr": "timeout", "timed_out": True},
            {"returncode": 0, "stdout": "must not run", "stderr": ""},
        ])
        result = loop.run_from_source(self.task.task_id, self.task.owner_id, self.source)
        self.assertEqual(result["status"], "stopped_timeout")
        self.assertEqual(result["attempts_used"], 1)
        self.assertEqual(len(executor.calls), 1)

    def test_truncated_sandbox_output_stops_without_repair(self):
        loop, executor = self.make_loop([
            {"returncode": 1, "stdout": "partial", "stderr": "", "output_truncated": True},
            {"returncode": 0, "stdout": "must not run", "stderr": ""},
        ])
        result = loop.run_from_source(self.task.task_id, self.task.owner_id, self.source)
        self.assertEqual(result["status"], "stopped_output_truncated")
        self.assertEqual(result["attempts_used"], 1)
        self.assertEqual(len(executor.calls), 1)

    def test_workspace_inside_source_is_rejected(self):
        loop = BoundedRepairLoop(
            self.store, self.prepare, FakeExecutor([]),
            lambda attempt: self.source / "inside",
        )
        with self.assertRaisesRegex(RepairLoopError, "outside_source"):
            loop.run_from_source(self.task.task_id, self.task.owner_id, self.source)

    def test_cannot_configure_more_than_three_attempts(self):
        with self.assertRaises(ValueError):
            self.make_loop([], max_attempts=4)

    def test_run_requires_and_uses_explicit_repository(self):
        loop, executor = self.make_loop([
            {"returncode": 0, "stdout": "OK", "stderr": ""}
        ])
        result = loop.run(self.task.task_id, self.task.owner_id, self.source)
        self.assertEqual(result["status"], "passed_review_only")
        self.assertEqual(len(executor.calls), 1)
        self.assertEqual(self.proposals[0][1], self.source)

    def test_rejects_non_normalized_and_hostile_changed_paths(self):
        hostile = [
            "src//module.py",
            "src/./module.py",
            "src/../tests/test_x.py",
            "/src/module.py",
            "src\\\\module.py",
            "src/\x00module.py",
        ]
        for path in hostile:
            with self.subTest(path=repr(path)):
                with self.assertRaises(RepairLoopError):
                    BoundedRepairLoop._changed_paths({
                        "changed_files": [path]
                    })


if __name__ == "__main__":
    unittest.main()
