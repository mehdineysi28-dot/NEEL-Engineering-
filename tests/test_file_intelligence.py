import sys
import types
import unittest
from unittest.mock import patch

from neel_core.file_intelligence import PDFExtractionError, extract_pdf


class FakePage:
    def __init__(self, value):
        self.value = value
    def extract_text(self):
        return self.value


class PDFExtractionTests(unittest.TestCase):
    def test_extracts_page_text_and_only_suggests_drawing_types(self):
        module = types.SimpleNamespace(PdfReader=lambda stream, strict=True: types.SimpleNamespace(
            is_encrypted=False, pages=[FakePage("نقشه فونداسیون F1"), FakePage("ستون گذاری و آرماتور")]))
        with patch.dict(sys.modules, {"pypdf": module}):
            result = extract_pdf(b"%PDF-1.7\\nplaceholder")
        self.assertEqual(result["status"], "extracted")
        self.assertEqual([p["page"] for p in result["pages"]], [1, 2])
        self.assertIn("foundation", [item["type"] for item in result["drawing_type_candidates"]])
        self.assertTrue(result["engineering_review_required"])
        self.assertFalse(result["ocr_performed"])

    def test_rejects_non_pdf_signature_before_parser(self):
        with self.assertRaises(PDFExtractionError) as ctx:
            extract_pdf(b"not a pdf")
        self.assertEqual(str(ctx.exception), "invalid_pdf_signature")

    def test_rejects_encrypted_pdf(self):
        module = types.SimpleNamespace(PdfReader=lambda stream, strict=True: types.SimpleNamespace(
            is_encrypted=True, pages=[]))
        with patch.dict(sys.modules, {"pypdf": module}):
            with self.assertRaises(PDFExtractionError) as ctx:
                extract_pdf(b"%PDF-1.7\\nplaceholder")
        self.assertEqual(str(ctx.exception), "encrypted_pdf_not_supported")

    def test_rejects_excessive_page_count(self):
        module = types.SimpleNamespace(PdfReader=lambda stream, strict=True: types.SimpleNamespace(
            is_encrypted=False, pages=[FakePage("x")] * 101))
        with patch.dict(sys.modules, {"pypdf": module}):
            with self.assertRaises(PDFExtractionError) as ctx:
                extract_pdf(b"%PDF-1.7\\nplaceholder")
        self.assertEqual(str(ctx.exception), "pdf_page_limit_exceeded")


if __name__ == "__main__":
    unittest.main()
