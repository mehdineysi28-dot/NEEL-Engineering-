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
