import sqlite3
import tarfile
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from neel_core.backup import (
    BackupError,
    build_backup_archive,
    create_encrypted_backup,
    restore_archive_to_staging,
    restore_encrypted_backup,
    verify_backup_staging,
)


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.state = self.root / "state"
        self.queue = self.root / "queue"
        self.state.mkdir()
        self.queue.mkdir()
        self._database(self.state / "chat.sqlite3", "chat")
        self._database(self.state / "projects.sqlite3", "projects")
        self._database(self.queue / "worker.sqlite3", "tasks")
        (self.state / "audit.jsonl").write_text('{"event":"test"}\n', encoding="utf-8")
        (self.state / "audit.jsonl.1").write_text('{"event":"older"}\n', encoding="utf-8")
        objects = self.state / "files" / "objects"
        objects.mkdir(parents=True)
        (objects / "sample.pdf").write_bytes(b"%PDF-test-content")

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def _database(path: Path, table: str):
        with sqlite3.connect(path) as db:
            db.execute(f"CREATE TABLE {table}(id INTEGER PRIMARY KEY, value TEXT)")
            db.execute(f"INSERT INTO {table}(value) VALUES('preserved')")

    def test_backup_uses_consistent_sqlite_snapshots_and_restores_to_staging(self):
        archive = build_backup_archive(
            self.state, self.queue, self.root / "backups" / "neel.tar.gz",
        )
        staging = self.root / "restore-staging"
        manifest = restore_archive_to_staging(archive, staging)
        self.assertGreaterEqual(len(manifest["files"]), 6)
        self.assertEqual(
            (staging / "state/audit.jsonl.1").read_text(encoding="utf-8"),
            '{"event":"older"}\n',
        )
        self.assertEqual(
            (staging / "state/files/objects/sample.pdf").read_bytes(),
            b"%PDF-test-content",
        )
        with sqlite3.connect(staging / "queue/worker.sqlite3") as db:
            self.assertEqual(db.execute("SELECT value FROM tasks").fetchone()[0], "preserved")
        with sqlite3.connect(staging / "state/chat.sqlite3") as db:
            self.assertEqual(db.execute("SELECT value FROM chat").fetchone()[0], "preserved")

    def test_age_encryption_and_decryption_round_trip(self):
        if not shutil.which("age") or not shutil.which("age-keygen"):
            self.skipTest("age utility is not installed")
        identity = self.root / "age-identity.txt"
        subprocess.run(
            ["age-keygen", "-o", str(identity)],
            check=True, capture_output=True, text=True,
        )
        recipient = subprocess.run(
            ["age-keygen", "-y", str(identity)],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        encrypted = create_encrypted_backup(
            self.state, self.queue, self.root / "encrypted-backups", recipient,
        )
        self.assertTrue(encrypted.is_file())
        staging = self.root / "age-restore-staging"
        manifest = restore_encrypted_backup(encrypted, identity, staging)
        self.assertGreaterEqual(len(manifest["files"]), 5)
        self.assertEqual(
            (staging / "state/files/objects/sample.pdf").read_bytes(),
            b"%PDF-test-content",
        )

    def test_restore_refuses_nonempty_staging_directory(self):
        archive = build_backup_archive(self.state, self.queue, self.root / "backup.tar.gz")
        staging = self.root / "not-empty"
        staging.mkdir()
        (staging / "keep.txt").write_text("keep")
        with self.assertRaises(BackupError):
            restore_archive_to_staging(archive, staging)
        self.assertTrue((staging / "keep.txt").exists())

    def test_backup_refuses_symlink_inside_private_file_store(self):
        target = self.root / "outside.txt"
        target.write_text("outside")
        link = self.state / "files/objects/outside-link"
        link.symlink_to(target)
        with self.assertRaises(BackupError):
            build_backup_archive(self.state, self.queue, self.root / "bad.tar.gz")

    def test_manifest_detects_tampering_after_restore(self):
        archive = build_backup_archive(self.state, self.queue, self.root / "backup.tar.gz")
        staging = self.root / "restore-staging"
        restore_archive_to_staging(archive, staging)
        (staging / "state/files/objects/sample.pdf").write_bytes(b"tampered")
        with self.assertRaises(BackupError):
            verify_backup_staging(staging)

    def test_restore_rejects_archive_path_traversal(self):
        archive = self.root / "unsafe.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            info = tarfile.TarInfo("../escape.txt")
            info.size = 4
            import io
            tar.addfile(info, io.BytesIO(b"evil"))
        with self.assertRaises(BackupError):
            restore_archive_to_staging(archive, self.root / "unsafe-stage")
        self.assertFalse((self.root / "escape.txt").exists())


if __name__ == "__main__":
    unittest.main()
