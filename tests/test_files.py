import tempfile
import unittest
from pathlib import Path

from neel_core.files import FileStoreError, SecureFileStore


class SecureFileStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = SecureFileStore(Path(self.temp.name) / "private-files")
        self.pdf = b"%PDF-1.7\nminimal test fixture"

    def tearDown(self):
        self.temp.cleanup()

    def test_legacy_file_database_migrates_project_column_without_losing_rows(self):
        import sqlite3
        legacy_root = Path(self.temp.name) / "legacy"
        legacy_root.mkdir()
        db_path = legacy_root / "files.sqlite3"
        with sqlite3.connect(db_path) as db:
            db.execute("""CREATE TABLE files(
                id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, storage_name TEXT NOT NULL UNIQUE,
                original_name TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER NOT NULL,
                sha256 TEXT NOT NULL, status TEXT NOT NULL, created_at INTEGER NOT NULL
            )""")
            db.execute("INSERT INTO files VALUES(?,?,?,?,?,?,?,?,?)",
                       ("a"*32,"owner","a"*32+".pdf","old.pdf","application/pdf",10,"b"*64,"quarantined",100))
        migrated = SecureFileStore(legacy_root)
        records = migrated.list_for_owner("owner")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["name"], "old.pdf")
        self.assertIsNone(records[0]["project_id"])
        with migrated._connect() as db:
            columns = {row["name"] for row in db.execute("PRAGMA table_info(files)")}
        self.assertIn("project_id", columns)
    def test_saves_with_opaque_name_and_quarantine_status(self):
        result = self.store.save("owner-a", "../../drawing.pdf", self.pdf, now=100)
        self.assertEqual(result["status"], "quarantined")
        self.assertNotEqual(result["id"], "drawing")
        self.assertTrue((self.store.objects / (result["id"] + ".pdf")).exists())
        self.assertEqual((self.store.objects / (result["id"] + ".pdf")).stat().st_mode & 0o777, 0o600)

    def test_rejects_mime_spoofing_and_unknown_content(self):
        with self.assertRaises(FileStoreError):
            self.store.save("owner-a", "fake.pdf", b"<html>not a pdf</html>", now=100)

    def test_rejects_empty_and_oversized_content(self):
        with self.assertRaises(FileStoreError):
            self.store.save("owner-a", "empty.pdf", b"", now=100)
        with self.assertRaises(FileStoreError):
            self.store.save("owner-a", "big.pdf", b"x" * (20 * 1024 * 1024 + 1), now=100)

    def test_owner_scoped_read_and_list(self):
        saved = self.store.save("owner-a", "drawing.pdf", self.pdf, now=100)
        self.assertEqual(len(self.store.list_for_owner("owner-a")), 1)
        self.assertEqual(self.store.list_for_owner("owner-b"), [])
        with self.assertRaises(FileNotFoundError):
            self.store.read_for_owner("owner-b", saved["id"])
        meta, content = self.store.read_for_owner("owner-a", saved["id"])
        self.assertEqual(content, self.pdf)
        self.assertEqual(meta["status"], "quarantined")

    def test_delete_is_owner_scoped(self):
        saved = self.store.save("owner-a", "drawing.pdf", self.pdf, now=100)
        self.assertFalse(self.store.delete_for_owner("owner-b", saved["id"]))
        self.assertTrue(self.store.delete_for_owner("owner-a", saved["id"]))
        self.assertEqual(self.store.list_for_owner("owner-a"), [])

    def test_owner_file_count_quota_is_enforced(self):
        for index in range(50):
            self.store.save("owner-a", f"plan-{index}.pdf", self.pdf, now=100 + index)
        with self.assertRaises(FileStoreError):
            self.store.save("owner-a", "one-too-many.pdf", self.pdf, now=200)

    def test_object_directory_symlink_is_rejected_for_writes(self):
        outside = Path(self.temp.name) / "outside-objects"
        outside.mkdir()
        real_objects = Path(self.temp.name) / "real-objects"
        self.store.objects.rename(real_objects)
        self.store.objects.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(PermissionError):
            self.store.save("owner-a", "drawing.pdf", self.pdf, now=100)
        self.assertEqual(list(outside.iterdir()), [])

    def test_rejects_symlink_root(self):
        root = Path(self.temp.name)
        outside = root / "outside"
        outside.mkdir()
        link = root / "link"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unsupported")
        with self.assertRaises(PermissionError):
            SecureFileStore(link)


if __name__ == "__main__":
    unittest.main()
