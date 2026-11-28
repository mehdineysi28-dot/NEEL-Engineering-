import os
import tempfile
import unittest
from pathlib import Path

from neel_core.workspace import WorkspaceGuard, WorkspaceViolation


@unittest.skipUnless(os.name == "posix" and hasattr(os, "O_NOFOLLOW"), "requires POSIX O_NOFOLLOW")
class WorkspaceGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "workspace"
        self.guard = WorkspaceGuard(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def test_open_file_reads_regular_file(self):
        target = self.root / "notes.txt"
        target.write_text("NEEL", encoding="utf-8")
        fd = self.guard.open_file("notes.txt")
        try:
            self.assertEqual(os.read(fd, 32), b"NEEL")
        finally:
            os.close(fd)

    def test_open_file_creates_file_with_explicit_flags(self):
        fd = self.guard.open_file("new.txt", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, b"created safely")
        finally:
            os.close(fd)
        self.assertEqual((self.root / "new.txt").read_bytes(), b"created safely")

    def test_open_file_rejects_parent_traversal(self):
        with self.assertRaises(WorkspaceViolation):
            self.guard.open_file("../outside.txt")

    def test_open_file_rejects_absolute_path_outside_root(self):
        outside = Path(self.temp.name) / "outside.txt"
        outside.write_text("outside", encoding="utf-8")
        with self.assertRaises(WorkspaceViolation):
            self.guard.open_file(outside)

    def test_open_file_rejects_symlink_as_final_component(self):
        outside = Path(self.temp.name) / "secret.txt"
        outside.write_text("secret", encoding="utf-8")
        (self.root / "linked.txt").symlink_to(outside)
        with self.assertRaises(WorkspaceViolation):
            self.guard.open_file("linked.txt")

    def test_open_file_rejects_symlink_in_parent_component(self):
        outside_dir = Path(self.temp.name) / "outside-dir"
        outside_dir.mkdir()
        (outside_dir / "secret.txt").write_text("secret", encoding="utf-8")
        (self.root / "linked-dir").symlink_to(outside_dir, target_is_directory=True)
        with self.assertRaises(WorkspaceViolation):
            self.guard.open_file("linked-dir/secret.txt")

    def test_open_file_rejects_directory_as_final_target(self):
        (self.root / "folder").mkdir()
        with self.assertRaises(WorkspaceViolation):
            self.guard.open_file("folder")

    def test_ensure_parent_creates_nested_directories(self):
        parent = self.guard.ensure_parent("a/b/file.txt")
        self.assertEqual(parent, self.root / "a" / "b")
        self.assertTrue(parent.is_dir())

    def test_ensure_parent_refuses_symlink_parent(self):
        outside_dir = Path(self.temp.name) / "outside-dir"
        outside_dir.mkdir()
        (self.root / "linked-dir").symlink_to(outside_dir, target_is_directory=True)
        with self.assertRaises(WorkspaceViolation):
            self.guard.ensure_parent("linked-dir/new.txt")
        self.assertFalse((outside_dir / "new.txt").exists())

    def test_ensure_directory_creates_private_directory(self):
        target = self.guard.ensure_directory("sandbox")
        self.assertTrue(target.is_dir())
        self.assertEqual(target.stat().st_mode & 0o777, 0o700)

    def test_ensure_directory_rejects_final_symlink_without_chmod_target(self):
        outside = Path(self.temp.name) / "outside-dir"
        outside.mkdir()
        (self.root / "linked-dir").symlink_to(outside, target_is_directory=True)
        before = outside.stat().st_mode & 0o777
        with self.assertRaises(WorkspaceViolation):
            self.guard.ensure_directory("linked-dir")
        self.assertEqual(outside.stat().st_mode & 0o777, before)

    def test_unlink_file_uses_safe_parent_and_missing_ok(self):
        target = self.root / "safe.txt"
        target.write_text("data", encoding="utf-8")
        self.guard.unlink_file("safe.txt")
        self.assertFalse(target.exists())
        self.guard.unlink_file("missing.txt", missing_ok=True)

    def test_unlink_file_rejects_symlink_parent(self):
        outside = Path(self.temp.name) / "outside-dir"
        outside.mkdir()
        secret = outside / "secret.txt"
        secret.write_text("safe", encoding="utf-8")
        (self.root / "linked-dir").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(WorkspaceViolation):
            self.guard.unlink_file("linked-dir/secret.txt")
        self.assertEqual(secret.read_text(encoding="utf-8"), "safe")

    def test_rename_file_moves_regular_file_within_workspace(self):
        source = self.root / "audit.jsonl"
        source.write_text("record", encoding="utf-8")
        self.guard.rename_file("audit.jsonl", "audit.jsonl.1")
        self.assertFalse(source.exists())
        self.assertEqual((self.root / "audit.jsonl.1").read_text(encoding="utf-8"), "record")

    def test_rename_file_refuses_symlink_source(self):
        outside = Path(self.temp.name) / "outside.txt"
        outside.write_text("secret", encoding="utf-8")
        (self.root / "linked.txt").symlink_to(outside)
        with self.assertRaises(WorkspaceViolation):
            self.guard.rename_file("linked.txt", "rotated.txt")
        self.assertEqual(outside.read_text(encoding="utf-8"), "secret")
        self.assertFalse((self.root / "rotated.txt").exists())

    def test_resolve_rejects_escape(self):
        with self.assertRaises(WorkspaceViolation):
            self.guard.resolve("../../outside")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires FIFO support")
    def test_open_file_rejects_fifo_without_blocking(self):
        os.mkfifo(self.root / "pipe")
        with self.assertRaises(WorkspaceViolation):
            self.guard.open_file("pipe")


if __name__ == "__main__":
    unittest.main()
