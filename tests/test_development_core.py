import unittest

from neel_core.development_core import (
    ArtifactKind,
    DevelopmentArtifact,
    DevelopmentCoreError,
    DevelopmentStage,
    DevelopmentTask,
)


def artifact(kind, name):
    return DevelopmentArtifact(kind, name, "a" * 64, 128)


def ready_for_owner():
    task = DevelopmentTask.create("dev-task-001", "owner-1", "project-1", "Improve a bounded unit test")
    task = task.advance(DevelopmentStage.INSPECTED, artifact(ArtifactKind.INSPECTION_REPORT, "reports/inspection.json"))
    task = task.advance(DevelopmentStage.PATCHED, artifact(ArtifactKind.PATCH, "patches/change.patch"))
    task = task.advance(DevelopmentStage.TESTED, artifact(ArtifactKind.TEST_REPORT, "reports/tests.json"))
    task = task.advance(DevelopmentStage.DIFF_READY, artifact(ArtifactKind.DIFF, "reports/change.diff"))
    return task.request_owner_decision()


class DevelopmentCoreContractTests(unittest.TestCase):
    def test_new_task_starts_planned_without_execution_capabilities(self):
        task = DevelopmentTask.create("dev-task-001", "owner-1", "project-1", "Review source")
        self.assertEqual(task.stage, DevelopmentStage.PLANNED)
        self.assertEqual(task.artifacts, ())

    def test_lifecycle_requires_ordered_evidence(self):
        task = DevelopmentTask.create("dev-task-001", "owner-1", "project-1", "Review source")
        with self.assertRaises(DevelopmentCoreError):
            task.advance(DevelopmentStage.PATCHED, artifact(ArtifactKind.PATCH, "patch.diff"))
        task = task.advance(DevelopmentStage.INSPECTED, artifact(ArtifactKind.INSPECTION_REPORT, "inspection.json"))
        self.assertEqual(task.stage, DevelopmentStage.INSPECTED)

    def test_each_stage_requires_matching_artifact(self):
        task = DevelopmentTask.create("dev-task-001", "owner-1", "project-1", "Review source")
        with self.assertRaises(DevelopmentCoreError):
            task.advance(DevelopmentStage.INSPECTED, artifact(ArtifactKind.PATCH, "wrong.patch"))

    def test_owner_decision_requires_tested_diff_and_review_stage(self):
        task = DevelopmentTask.create("dev-task-001", "owner-1", "project-1", "Review source")
        with self.assertRaises(DevelopmentCoreError):
            task.decide("owner-1", approved=True)
        with self.assertRaises(DevelopmentCoreError):
            task.request_owner_decision()

    def test_direct_construction_cannot_bypass_ordered_evidence(self):
        test_and_diff_only = (
            artifact(ArtifactKind.TEST_REPORT, "reports/tests.json"),
            artifact(ArtifactKind.DIFF, "reports/change.diff"),
        )
        with self.assertRaises(DevelopmentCoreError):
            DevelopmentTask(
                "dev-task-001", "owner-1", "project-1", "Review",
                stage=DevelopmentStage.AWAITING_OWNER,
                artifacts=test_and_diff_only,
            )

        with self.assertRaises(DevelopmentCoreError):
            DevelopmentTask(
                "dev-task-001", "owner-1", "project-1", "Review",
                stage=DevelopmentStage.APPROVED,
                artifacts=(),
                owner_decision_by="owner-1",
            )

    def test_failed_task_may_only_retain_a_valid_evidence_prefix(self):
        with self.assertRaises(DevelopmentCoreError):
            DevelopmentTask(
                "dev-task-001", "owner-1", "project-1", "Review",
                stage=DevelopmentStage.FAILED,
                artifacts=(artifact(ArtifactKind.PATCH, "patches/change.patch"),),
            )
        valid = DevelopmentTask.create(
            "dev-task-001", "owner-1", "project-1", "Review"
        ).advance(
            DevelopmentStage.INSPECTED,
            artifact(ArtifactKind.INSPECTION_REPORT, "reports/inspection.json"),
        ).fail()
        self.assertEqual(valid.stage, DevelopmentStage.FAILED)

    def test_artifact_paths_must_be_normalized(self):
        for path in ("reports//patch.diff", "reports/./patch.diff", "reports/patch.diff/"):
            with self.subTest(path=path):
                with self.assertRaises(DevelopmentCoreError):
                    artifact(ArtifactKind.PATCH, path)

    def test_non_owner_cannot_approve_or_reject(self):
        task = ready_for_owner()
        with self.assertRaises(DevelopmentCoreError):
            task.decide("another-user", approved=True)
        with self.assertRaises(DevelopmentCoreError):
            task.decide("another-user", approved=False)

    def test_owner_can_approve_but_patch_is_not_applied(self):
        task = ready_for_owner()
        approved = task.decide("owner-1", approved=True, note="Reviewed")
        self.assertEqual(approved.stage, DevelopmentStage.APPROVED)
        self.assertEqual(approved.owner_decision_by, "owner-1")
        self.assertEqual(approved.artifacts, task.artifacts)
        self.assertFalse(hasattr(approved, "apply_patch"))

    def test_owner_can_reject_with_reason(self):
        rejected = ready_for_owner().decide("owner-1", approved=False, note="Needs changes")
        self.assertEqual(rejected.stage, DevelopmentStage.REJECTED)
        self.assertEqual(rejected.owner_decision_note, "Needs changes")

    def test_final_tasks_cannot_be_reopened(self):
        approved = ready_for_owner().decide("owner-1", approved=True)
        with self.assertRaises(DevelopmentCoreError):
            approved.fail()
        with self.assertRaises(DevelopmentCoreError):
            approved.advance(DevelopmentStage.PATCHED, artifact(ArtifactKind.PATCH, "another.patch"))

    def test_failure_is_terminal(self):
        task = DevelopmentTask.create("dev-task-001", "owner-1", "project-1", "Review source").fail()
        self.assertEqual(task.stage, DevelopmentStage.FAILED)
        with self.assertRaises(DevelopmentCoreError):
            task.fail()

    def test_artifact_rejects_path_traversal_and_absolute_paths(self):
        for path in ("../escape.patch", "/tmp/escape.patch", "reports/../../escape.patch"):
            with self.subTest(path=path):
                with self.assertRaises(DevelopmentCoreError):
                    artifact(ArtifactKind.PATCH, path)

    def test_artifact_rejects_invalid_hash_and_oversized_content(self):
        with self.assertRaises(DevelopmentCoreError):
            DevelopmentArtifact(ArtifactKind.PATCH, "patch.diff", "not-a-hash", 10)
        with self.assertRaises(DevelopmentCoreError):
            DevelopmentArtifact(ArtifactKind.PATCH, "patch.diff", "a" * 64, 20 * 1024 * 1024 + 1)

    def test_owner_project_and_request_are_required(self):
        with self.assertRaises(DevelopmentCoreError):
            DevelopmentTask.create("dev-task-001", "", "project-1", "Review")
        with self.assertRaises(DevelopmentCoreError):
            DevelopmentTask.create("dev-task-001", "owner-1", "../outside", "Review")
        with self.assertRaises(DevelopmentCoreError):
            DevelopmentTask.create("dev-task-001", "owner-1", "project-1", " ")

    def test_duplicate_artifact_paths_are_rejected(self):
        first = artifact(ArtifactKind.INSPECTION_REPORT, "reports/evidence.json")
        second = artifact(ArtifactKind.PATCH, "reports/evidence.json")
        task = DevelopmentTask.create("dev-task-001", "owner-1", "project-1", "Review")
        task = task.advance(DevelopmentStage.INSPECTED, first)
        with self.assertRaises(DevelopmentCoreError):
            task.advance(DevelopmentStage.PATCHED, second)


if __name__ == "__main__":
    unittest.main()
