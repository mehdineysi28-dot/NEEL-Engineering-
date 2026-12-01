import hashlib
import tempfile
import unittest
from pathlib import Path

from neel_core.mission_artifacts import MissionArtifactError, MissionArtifactStore


class MissionArtifactStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "artifacts"
        self.store = MissionArtifactStore(self.root)

    def test_put_and_get_verify_content_addressed_artifact(self):
        content = b'{"schema_version":2,"mode":"read_only_planning"}'
        reference = self.store.put("mission-0001", "read_only_plan", content)
        self.assertEqual(reference["sha256"], hashlib.sha256(content).hexdigest())
        self.assertEqual(reference["size_bytes"], len(content))
        restored = self.store.get(
            "mission-0001", reference["path"],
            expected_sha256=reference["sha256"],
            expected_size=reference["size_bytes"],
            artifact_name="read_only_plan",
        )
        self.assertEqual(restored["content"], content)

    def test_retry_reuses_existing_immutable_blob(self):
        content = b"stable"
        first = self.store.put("mission-0001", "test_report", content)
        second = self.store.put("mission-0001", "test_report", content)
        self.assertEqual(first, second)

    def test_tampered_content_fails_digest_verification(self):
        reference = self.store.put("mission-0001", "patch", b"original")
        target = self.root / reference["path"]
        target.write_bytes(b"tampered")
        with self.assertRaisesRegex(MissionArtifactError, "integrity_check_failed"):
            self.store.get(
                "mission-0001", reference["path"],
                expected_sha256=reference["sha256"],
                expected_size=reference["size_bytes"],
                artifact_name="patch",
            )

    def test_path_traversal_and_wrong_digest_path_are_rejected(self):
        reference = self.store.put("mission-0001", "diff", b"diff")
        with self.assertRaises(MissionArtifactError):
            self.store.get(
                "mission-0001", "../escape",
                expected_sha256=reference["sha256"], expected_size=4,
                artifact_name="diff",
            )
        with self.assertRaises(MissionArtifactError):
            self.store.get(
                "mission-0001", reference["path"],
                expected_sha256="0" * 64, expected_size=4,
                artifact_name="diff",
            )

    def test_artifact_size_is_bounded(self):
        with self.assertRaises(MissionArtifactError):
            self.store.put("mission-0001", "read_only_plan", b"x" * (2 * 1024 * 1024 + 1))


    def test_interrupted_write_never_publishes_partial_content_addressed_blob(self):
        from unittest.mock import patch
        original_write = __import__("os").write
        calls = {"count": 0}

        def interrupted_write(fd, data):
            calls["count"] += 1
            if calls["count"] == 1:
                return original_write(fd, data[:2])
            raise OSError("simulated process interruption")

        with patch("neel_core.mission_artifacts.os.write", side_effect=interrupted_write):
            with self.assertRaises(OSError):
                self.store.put("mission-0001", "patch", b"complete-patch")

        task_artifacts = self.root / "tasks" / "mission-0001" / "artifacts"
        final_blobs = list(task_artifacts.glob("patch-*.blob"))
        self.assertEqual(final_blobs, [])
        self.assertEqual(list(task_artifacts.glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
