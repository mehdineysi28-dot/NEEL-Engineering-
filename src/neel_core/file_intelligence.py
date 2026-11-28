"""Bounded, provenance-preserving text extraction for engineering PDFs.

PDF content is untrusted data. This module extracts text only; it does not
execute embedded content, perform OCR, or make engineering judgments.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from .sandbox import BubblewrapSandbox, SandboxPolicy, SandboxUnavailable

MAX_PDF_PAGES = 100
MAX_EXTRACTED_CHARS = 60_000
_PAGE_TEXT_LIMIT = 12_000

_DRAWING_TERMS = {
    "foundation": ("فونداسیون", "پی", "foundation", "footing"),
    "column_layout": ("ستون گذاری", "ستون‌گذاری", "column", "column layout"),
    "beam_layout": ("تیرریزی", "beam", "beam layout"),
    "slab": ("سقف", "دال", "slab", "roof"),
    "reinforcement": ("آرماتور", "میلگرد", "reinforcement", "rebar"),
    "section_detail": ("مقطع", "جزئیات", "section", "detail"),
}


class PDFExtractionError(ValueError):
    """The PDF cannot be safely or usefully extracted."""


def extract_pdf(content: bytes) -> dict[str, Any]:
    """Extract bounded page text from PDF bytes using optional pypdf."""
    if not isinstance(content, bytes) or not content.startswith(b"%PDF-"):
        raise PDFExtractionError("invalid_pdf_signature")
    try:
        from pypdf import PdfReader
    except ImportError:
        raise PDFExtractionError("pdf_extractor_not_installed") from None
    try:
        import io
        reader = PdfReader(io.BytesIO(content), strict=True)
        if reader.is_encrypted:
            raise PDFExtractionError("encrypted_pdf_not_supported")
        total = len(reader.pages)
        if total < 1 or total > MAX_PDF_PAGES:
            raise PDFExtractionError("pdf_page_limit_exceeded")
        pages = []
        used = 0
        for index, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            text = re.sub(r"[\t\r ]+", " ", text)
            text = re.sub(r"\n{3,}", "\n\n", text).strip()
            text = text[:_PAGE_TEXT_LIMIT]
            remaining = MAX_EXTRACTED_CHARS - used
            if remaining <= 0:
                break
            text = text[:remaining]
            used += len(text)
            pages.append({"page": index + 1, "text": text})
        combined = "\n".join(item["text"] for item in pages)
        lowered = combined.casefold()
        candidates = [
            {"type": kind, "matched_terms": [term for term in terms if term.casefold() in lowered]}
            for kind, terms in _DRAWING_TERMS.items()
            if any(term.casefold() in lowered for term in terms)
        ]
        return {
            "status": "extracted" if combined.strip() else "no_text",
            "page_count": total,
            "extracted_pages": len(pages),
            "character_count": len(combined),
            "pages": pages,
            "drawing_type_candidates": candidates,
            "ocr_performed": False,
            "engineering_review_required": True,
        }
    except PDFExtractionError:
        raise
    except Exception:
        raise PDFExtractionError("pdf_parse_failed") from None

_SANDBOX_SCRIPT = r"""
import json, re, sys
from pypdf import PdfReader
reader = PdfReader(sys.argv[1], strict=True)
if reader.is_encrypted:
    raise SystemExit(21)
total = len(reader.pages)
if total < 1 or total > 100:
    raise SystemExit(22)
pages = []
used = 0
for index, page in enumerate(reader.pages):
    value = re.sub(r"[\\t\\r ]+", " ", page.extract_text() or "")
    value = re.sub(r"\\n{3,}", "\\n\\n", value).strip()[:12000]
    remaining = 60000 - used
    if remaining <= 0:
        break
    value = value[:remaining]
    used += len(value)
    pages.append({"page": index + 1, "text": value})
print(json.dumps({"page_count": total, "pages": pages}, ensure_ascii=False))
"""


def extract_pdf_sandboxed(content: bytes, workspace: str | Path) -> dict[str, Any]:
    """Extract PDF text only inside the fail-closed Bubblewrap process sandbox."""
    if not isinstance(content, bytes) or not content.startswith(b"%PDF-"):
        raise PDFExtractionError("invalid_pdf_signature")
    policy = SandboxPolicy(
        allowed_executables=(sys.executable,), timeout_seconds=30,
        memory_limit_bytes=512 * 1024 * 1024, cpu_seconds=20,
        max_output_bytes=1024 * 1024, max_processes=16, max_open_files=64,
    )
    sandbox = BubblewrapSandbox(workspace, policy)
    result = sandbox.run_with_input_files(
        sys.executable, ["-c", _SANDBOX_SCRIPT, "/workspace/input.pdf"],
        {"input.pdf": content},
    )
    if result.timed_out:
        raise PDFExtractionError("pdf_extraction_timed_out")
    if result.returncode != 0:
        if result.returncode == 21:
            raise PDFExtractionError("encrypted_pdf_not_supported")
        if result.returncode == 22:
            raise PDFExtractionError("pdf_page_limit_exceeded")
        raise PDFExtractionError("pdf_parse_failed")
    try:
        parsed = json.loads(result.stdout.decode("utf-8"))
        pages = parsed["pages"]
        total = parsed["page_count"]
        if not isinstance(pages, list) or type(total) is not int:
            raise ValueError
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise PDFExtractionError("pdf_parse_failed") from None
    combined = "\\n".join(item["text"] for item in pages)
    lowered = combined.casefold()
    candidates = [
        {"type": kind, "matched_terms": [term for term in terms if term.casefold() in lowered]}
        for kind, terms in _DRAWING_TERMS.items()
        if any(term.casefold() in lowered for term in terms)
    ]
    return {
        "status": "extracted" if combined.strip() else "no_text",
        "page_count": total, "extracted_pages": len(pages),
        "character_count": len(combined), "pages": pages,
        "drawing_type_candidates": candidates, "ocr_performed": False,
        "engineering_review_required": True,
    }
