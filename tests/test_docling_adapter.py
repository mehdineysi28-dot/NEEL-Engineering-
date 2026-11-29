import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from neel_core.docling_adapter import DoclingAdapterError, DoclingDocumentAdapter


class FakeConverter:
    def __init__(self):
        self.seen = None

    def convert(self, path):
        self.seen = path
        return SimpleNamespace(
            document=SimpleNamespace(export_to_markdown=lambda: "# parsed")
        )


class DoclingAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "sample.pdf").write_bytes(b"%PDF-test")
        self.converter = FakeConverter()
        self.adapter = DoclingDocumentAdapter(self.converter, self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_converts_workspace_file(self):
        result = self.adapter.convert_file("sample.pdf")
        self.assertEqual(result["markdown"], "# parsed")
        self.assertEqual(result["source_name"], "sample.pdf")
        self.assertEqual(self.converter.seen, str((self.root / "sample.pdf").resolve()))

    def test_rejects_outside_path(self):
        with self.assertRaises(DoclingAdapterError):
            self.adapter.convert_file("../outside.pdf")

    def test_rejects_unsupported_extension(self):
        (self.root / "payload.exe").write_bytes(b"x")
        with self.assertRaises(DoclingAdapterError):
            self.adapter.convert_file("payload.exe")

    def test_rejects_oversized_input(self):
        (self.root / "large.pdf").write_bytes(b"x" * 20)
        adapter = DoclingDocumentAdapter(
            self.converter, self.root, max_input_bytes=10
        )
        with self.assertRaises(DoclingAdapterError):
            adapter.convert_file("large.pdf")

    def test_requires_converter(self):
        with self.assertRaises(ValueError):
            DoclingDocumentAdapter(None, self.root)


if __name__ == "__main__":
    unittest.main()
