"""NEEL's constrained bridge to an injected Docling converter.

This adapter never downloads models, opens URLs, or chooses a provider.
The caller supplies an initialized converter and a workspace root.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


class DoclingAdapterError(RuntimeError):
    """Raised when a document cannot safely be converted."""


ALLOWED_SUFFIXES = {
    ".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm",
    ".md", ".txt", ".adoc", ".csv",
}


class DoclingDocumentAdapter:
    def __init__(
        self,
        converter: Any,
        workspace_root: str | Path,
        *,
        max_input_bytes: int = 20 * 1024 * 1024,
    ) -> None:
        if converter is None or not callable(getattr(converter, "convert", None)):
            raise ValueError("An initialized Docling converter must be injected.")
        if not 1 <= max_input_bytes <= 100 * 1024 * 1024:
            raise ValueError("max_input_bytes must be between 1 byte and 100 MiB.")
        root = Path(workspace_root).expanduser().resolve(strict=True)
        if not root.is_dir():
            raise ValueError("workspace_root must be an existing directory.")
        self._converter = converter
        self._root = root
        self._max_bytes = max_input_bytes

    def convert_file(self, file_path: str | Path) -> dict[str, str]:
        candidate = Path(file_path)
        unresolved = candidate if candidate.is_absolute() else self._root / candidate
        if unresolved.is_symlink():
            raise DoclingAdapterError("Input must not be a symlink.")

        # Resolve without requiring existence so traversal is rejected before
        # filesystem existence checks; missing files receive a controlled error.
        resolved = unresolved.resolve(strict=False)
        try:
            resolved.relative_to(self._root)
        except ValueError:
            raise DoclingAdapterError("Input file is outside the NEEL workspace.") from None

        if not resolved.is_file():
            raise DoclingAdapterError("Input must be an existing regular file inside the workspace.")
        if resolved.suffix.lower() not in ALLOWED_SUFFIXES:
            raise DoclingAdapterError("This document extension is not allowed.")
        if resolved.stat().st_size > self._max_bytes:
            raise DoclingAdapterError("Input exceeds the configured size limit.")

        try:
            result = self._converter.convert(str(resolved))
            document = getattr(result, "document", None)
            export = getattr(document, "export_to_markdown", None)
            if not callable(export):
                raise DoclingAdapterError("Docling result has no Markdown export method.")
            markdown = export()
            if not isinstance(markdown, str):
                raise DoclingAdapterError("Docling returned a non-text Markdown result.")
            return {"markdown": markdown, "source_name": resolved.name}
        except DoclingAdapterError:
            raise
        except Exception as exc:
            raise DoclingAdapterError(
                f"Docling conversion failed: {type(exc).__name__}"
            ) from None
