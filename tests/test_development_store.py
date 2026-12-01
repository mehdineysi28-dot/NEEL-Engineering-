import tempfile
import unittest
from pathlib import Path

from neel_core.development_core import (
    ArtifactKind, DevelopmentArtifact, DevelopmentStage, DevelopmentTask,
)
from neel_core.development_store import (
    DevelopmentStoreError, DevelopmentTaskConflict,
    DevelopmentTaskNotFound, DevelopmentTaskStore,
)


def evidence(kind, path):
    return DevelopmentArtifact(kind, path, "b" * 64, 42)


class DevelopmentTaskStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name) / "neel.sqlite3"
        self.store = DevelopmentTaskStore(self.database)
        self.task = DevelopmentTask.create(
            "task-001", "owner-1", "project-1", "Improve bounded test coverage"
        )

    def _advance_to_review(self):
        task, revision = self.store.create(self.task)
        steps = (
            (DevelopmentStage.INSPECTED, ArtifactKind.INSPECTION_REPORT, "inspection.json"),
            (DevelopmentStage.PATCHED, ArtifactKind.PATCH, "proposal.patch"),
            (DevelopmentStage.TESTED, ArtifactKind.TEST_REPORT, "tests.json"),
            (DevelopmentStage.DIFF_READY, ArtifactKind.DIFF, "proposal.diff"),
        )
        for stage, kind, path in steps:
            task, revision = self.store.advance(
                task.task_id, task.owner_id, revision, stage, evidence(kind, path)
            )
        return self.store.request_owner_decision(task.task_id, task.owner_id, revision)

    def test_database_path_rejects_dangling_symlink(self):
        target = Path(self.temp.name) / "missing.sqlite3"
        link = Path(self.temp.name) / "linked.sqlite3"
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable on this platform")
        with self.assertRaisesRegex(DevelopmentStoreError, "database_path_must_not_be_symlink"):
            DevelopmentTaskStore(link)
        self.assertFalse(target.exists())

    def test_database_path_rejects_directory(self):
        directory = Path(self.temp.name) / "database-directory"
        directory.mkdir()
        with self.assertRaisesRegex(DevelopmentStoreError, "database_path_must_be_regular_file"):
            DevelopmentTaskStore(directory)

    def test_events_support_bounded_pagination(self):
        self._advance_to_review()
        first_page = self.store.events("task-001", "owner-1", limit=2)
        second_page = self.store.events(
            "task-001", "owner-1", after_sequence=first_page[-1]["sequence"], limit=2
        )
        self.assertEqual(len(first_page), 2)
        self.assertEqual(len(second_page), 2)
        self.assertEqual(first_page[-1]["sequence"] + 1, second_page[0]["sequence"])
        self.assertEqual(
            self.store.events("task-001", "owner-1", after_sequence=999), []
        )
        with self.assertRaises(DevelopmentStoreError):
            self.store.events("task-001", "owner-1", limit=501)
        with self.assertRaises(DevelopmentStoreError):
            self.store.events("task-001", "owner-1", after_sequence=-1)

    def test_create_persists_and_reopens_database(self):
        created, revision = self.store.create(self.task)
        reopened = DevelopmentTaskStore(self.database)
        loaded, loaded_revision = reopened.get(self.task.task_id, "owner-1")
        self.assertEqual((created, revision), (loaded, loaded_revision))
        self.assertEqual(revision, 1)

    def test_idempotent_create_replays_same_task(self):
        first = self.store.create(self.task, idempotency_key="request-001")
        replay = self.store.create(self.task, idempotency_key="request-001")
        self.assertEqual(first, replay)
        with self.assertRaises(DevelopmentTaskConflict):
            other = DevelopmentTask.create("task-002", "owner-1", "project-1", "Different task")
            self.store.create(other, idempotency_key="request-001")

    def test_idempotency_replay_must_match_original_payload(self):
        self.store.create(self.task, idempotency_key="request-001")
        changed = DevelopmentTask.create(
            "task-001", "owner-1", "project-1", "Altered request"
        )
        with self.assertRaises(DevelopmentTaskConflict):
            self.store.create(changed, idempotency_key="request-001")

    def test_stale_revision_is_rejected_without_mutation(self):
        self.store.create(self.task)
        self.store.advance(
            "task-001", "owner-1", 1, DevelopmentStage.INSPECTED,
            evidence(ArtifactKind.INSPECTION_REPORT, "inspection.json"),
        )
        with self.assertRaises(DevelopmentTaskConflict):
            self.store.advance(
                "task-001", "owner-1", 1, DevelopmentStage.INSPECTED,
                evidence(ArtifactKind.INSPECTION_REPORT, "other.json"),
            )
        loaded, revision = self.store.get("task-001", "owner-1")
        self.assertEqual(revision, 2)
        self.assertEqual(loaded.stage, DevelopmentStage.INSPECTED)
        self.assertEqual(loaded.artifacts[0].relative_path, "inspection.json")

    def test_owner_scope_hides_other_users_tasks_and_events(self):
        self.store.create(self.task)
        with self.assertRaises(DevelopmentTaskNotFound):
            self.store.get("task-001", "owner-2")
        with self.assertRaises(DevelopmentTaskNotFound):
            self.store.events("task-001", "owner-2")
        self.assertEqual(self.store.list_for_owner("owner-2"), [])

    def test_project_filter_and_limit(self):
        self.store.create(self.task)
        other = DevelopmentTask.create("task-002", "owner-1", "project-2", "Another task")
        self.store.create(other)
        self.assertEqual(len(self.store.list_for_owner("owner-1", project_id="project-1")), 1)
        with self.assertRaises(DevelopmentStoreError):
            self.store.list_for_owner("owner-1", limit=101)

    def test_events_are_sequenced_and_decision_is_owner_only(self):
        awaiting, revision = self._advance_to_review()
        self.assertEqual(awaiting.stage, DevelopmentStage.AWAITING_OWNER)
        with self.assertRaises(DevelopmentStoreError):
            self.store.decide("task-001", "intruder", revision, approved=True)
        approved, next_revision = self.store.decide(
            "task-001", "owner-1", revision, approved=True, note="Reviewed"
        )
        self.assertEqual(approved.stage, DevelopmentStage.APPROVED)
        self.assertEqual(next_revision, revision + 1)
        events = self.store.events("task-001", "owner-1")
        self.assertEqual([item["sequence"] for item in events], list(range(1, len(events) + 1)))
        self.assertEqual(events[-1]["event"], "owner_decision_recorded")
        self.assertTrue(events[-1]["payload"]["approved"])

    def test_approval_does_not_apply_patch_or_grant_git_capabilities(self):
        awaiting, revision = self._advance_to_review()
        approved, _ = self.store.decide(
            awaiting.task_id, awaiting.owner_id, revision, approved=True
        )
        self.assertEqual(approved.stage, DevelopmentStage.APPROVED)
        self.assertFalse(hasattr(approved, "apply_patch"))
        self.assertFalse(hasattr(self.store, "commit"))
        self.assertFalse(hasattr(self.store, "push"))

    def test_invalid_idempotency_key_is_rejected(self):
        with self.assertRaises(DevelopmentStoreError):
            self.store.create(self.task, idempotency_key="../bad")

    def test_record_progress_persists_bounded_owner_scoped_checkpoints(self):
        self.store.create(self.task)
        task, revision = self.store.record_progress(
            "task-001", "owner-1", 1,
            event="repair_attempt_completed",
            payload={"attempt": 1, "status": "failed", "changed_files": ["src/example.py"]},
        )
        self.assertEqual(task.stage, DevelopmentStage.PLANNED)
        self.assertEqual(revision, 2)
        events = self.store.events("task-001", "owner-1")
        self.assertEqual(events[-1]["event"], "repair_attempt_completed")
        self.assertEqual(events[-1]["payload"]["attempt"], 1)
        with self.assertRaises(DevelopmentTaskNotFound):
            self.store.record_progress(
                "task-001", "intruder", 2,
                event="mission_checkpoint", payload={"phase": "retry"},
            )

    def test_record_progress_idempotency_survives_retry_without_duplicate_event(self):
        self.store.create(self.task)
        _, revision = self.store.record_progress(
            "task-001", "owner-1", 1,
            event="mission_checkpoint",
            payload={"phase": "read_only_plan_completed", "workstream": "tests"},
            idempotency_key="read-only-plan-v1",
        )
        self.assertEqual(revision, 2)
        _, replay_revision = self.store.record_progress(
            "task-001", "owner-1", 1,
            event="mission_checkpoint",
            payload={"phase": "read_only_plan_completed", "workstream": "tests"},
            idempotency_key="read-only-plan-v1",
        )
        self.assertEqual(replay_revision, 2)
        self.assertEqual(len(self.store.events("task-001", "owner-1")), 2)
        with self.assertRaises(DevelopmentTaskConflict):
            self.store.record_progress(
                "task-001", "owner-1", 2,
                event="mission_checkpoint",
                payload={"phase": "different"},
                idempotency_key="read-only-plan-v1",
            )

    def test_record_progress_rejects_stale_revision_invalid_event_and_oversize_payload(self):
        self.store.create(self.task)
        with self.assertRaises(DevelopmentTaskConflict):
            self.store.record_progress(
                "task-001", "owner-1", 2,
                event="mission_checkpoint", payload={"phase": "retry"},
            )
        with self.assertRaises(DevelopmentStoreError):
            self.store.record_progress(
                "task-001", "owner-1", 1,
                event="arbitrary_event", payload={},
            )
        with self.assertRaises(DevelopmentStoreError):
            self.store.record_progress(
                "task-001", "owner-1", 1,
                event="mission_checkpoint", payload={"data": "x" * 9000},
            )
        self.assertEqual(self.store.get("task-001", "owner-1")[1], 1)

    def test_failure_is_audited_and_terminal(self):
        self.store.create(self.task)
        failed, revision = self.store.fail(
            "task-001", "owner-1", 1, reason_code="provider_unavailable"
        )
        self.assertEqual(failed.stage, DevelopmentStage.FAILED)
        self.assertEqual(revision, 2)
        self.assertEqual(self.store.events("task-001", "owner-1")[-1]["event"], "task_failed")


if __name__ == "__main__":
    unittest.main()
