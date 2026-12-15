"""Guarded adapter for an explicitly initialized PaddleOCR 3.x engine.

The adapter never downloads models, initializes providers, accesses URLs, or
executes OCR outside the caller-provided NEEL workspace.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Iterable


class PaddleOCRAdapterError(RuntimeError):
    """Raised when OCR input or output violates the adapter contract."""


ALLOWED_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".pdf"}


class PaddleOCRAdapter:
    def __init__(
        self,
        engine: Any,
        workspace_root: str | Path,
        *,
        max_input_bytes: int = 25 * 1024 * 1024,
        max_results: int = 10000,
    ) -> None:
        if engine is None or not callable(getattr(engine, "predict", None)):
            raise ValueError("An initialized PaddleOCR 3.x engine must be injected.")
        if not 1 <= max_input_bytes <= 100 * 1024 * 1024:
            raise ValueError("max_input_bytes must be between 1 byte and 100 MiB.")
        if not 1 <= max_results <= 100000:
            raise ValueError("max_results must be between 1 and 100000.")
        root = Path(workspace_root).expanduser().resolve(strict=True)
        if not root.is_dir():
            raise ValueError("workspace_root must be an existing directory.")
        self._engine = engine
        self._root = root
        self._max_bytes = max_input_bytes
        self._max_results = max_results

    def _resolve_input(self, file_path: str | Path) -> Path:
        candidate = Path(file_path)
        unresolved = candidate if candidate.is_absolute() else self._root / candidate
        if unresolved.is_symlink():
            raise PaddleOCRAdapterError("Input must not be a symlink.")
        # Do not require the target to exist until after workspace containment
        # has been checked; this avoids leaking raw FileNotFoundError.
        resolved = unresolved.resolve(strict=False)
        try:
            resolved.relative_to(self._root)
        except ValueError:
            raise PaddleOCRAdapterError("Input is outside the NEEL workspace.") from None
        if not resolved.is_file():
            raise PaddleOCRAdapterError("Input must be an existing regular workspace file.")
        if resolved.suffix.lower() not in ALLOWED_SUFFIXES:
            raise PaddleOCRAdapterError("Unsupported OCR input extension.")
        if resolved.stat().st_size > self._max_bytes:
            raise PaddleOCRAdapterError("Input exceeds the configured size limit.")
        return resolved

    @staticmethod
    def _payload(item: Any) -> dict[str, Any]:
        if isinstance(item, dict):
            return item
        value = getattr(item, "json", None)
        if callable(value):
            value = value()
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except (TypeError, ValueError):
                value = None
        if isinstance(value, dict):
            return value.get("res", value)
        if isinstance(item, dict):
            return item
        raise PaddleOCRAdapterError("PaddleOCR returned an unsupported result object.")

    def recognize(self, file_path: str | Path) -> dict[str, Any]:
        resolved = self._resolve_input(file_path)
        try:
            raw_results = self._engine.predict(input=str(resolved))
            if raw_results is None:
                raise PaddleOCRAdapterError("PaddleOCR returned no result.")
            if isinstance(raw_results, dict):
                iterator: Iterable[Any] = [raw_results]
            else:
                iterator = raw_results
            pages: list[dict[str, Any]] = []
            total = 0
            for page_index, item in enumerate(iterator):
                if page_index >= self._max_results:
                    raise PaddleOCRAdapterError("OCR result count exceeds the configured limit.")
                payload = self._payload(item)
                texts = payload.get("rec_texts", [])
                scores = payload.get("rec_scores", [])
                if texts is None:
                    texts = []
                if scores is None:
                    scores = []
                if not isinstance(texts, (list, tuple)) or not isinstance(scores, (list, tuple)):
                    raise PaddleOCRAdapterError("PaddleOCR text/score fields have invalid types.")
                lines = []
                for index, text_value in enumerate(texts):
                    if total >= self._max_results:
                        raise PaddleOCRAdapterError("OCR line count exceeds the configured limit.")
                    if not isinstance(text_value, str):
                        continue
                    score = scores[index] if index < len(scores) else None
                    if score is not None:
                        try:
                            score = float(score)
                        except (TypeError, ValueError):
                            score = None
                        if score is not None and (not math.isfinite(score) or score < 0 or score > 1):
                            score = None
                    lines.append({"text": text_value, "confidence": score})
                    total += 1
                pages.append({"page_index": page_index, "lines": lines})
            return {
                "source_name": resolved.name,
                "page_count": len(pages),
                "line_count": total,
                "pages": pages,
            }
        except PaddleOCRAdapterError:
            raise
        except Exception as exc:
            raise PaddleOCRAdapterError(
                f"PaddleOCR inference failed: {type(exc).__name__}"
            ) from None
