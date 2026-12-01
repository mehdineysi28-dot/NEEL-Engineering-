"""
موتور Vosk — سبک‌ترین گزینه برای سخت‌افزارهای خیلی ضعیف

مدل فارسی کوچک (~۵۰ مگابایت) روی هر سیستمی اجرا می‌شود. دقت آن از Whisper
خیلی پایین‌تر است (نتیجهٔ آزمون در پنل مدیریت)؛ فقط وقتی Whisper روی سیستم
اجرا نمی‌شود از آن استفاده کنید.
"""

from __future__ import annotations

import json
import os
from typing import Optional

from .audio import SAMPLE_RATE, decode_pcm16_chunks, get_duration
from .base import BaseEngine, ProgressCallback, Segment, TranscriptionResult, normalize_persian


class VoskEngine(BaseEngine):
    name = "vosk"
    title = "Vosk"
    description = "خیلی سبک؛ دقت پایین."

    def __init__(self, model_path: str, model_name: str = "", **extra):
        super().__init__(model_path=model_path)
        self.model_path = model_path
        self.model_name = model_name or os.path.basename(model_path)

    @classmethod
    def is_available(cls) -> bool:
        try:
            import vosk  # noqa: F401

            return True
        except ImportError:
            return False

    @classmethod
    def install_hint(cls) -> str:
        return "pip install vosk"

    def _load(self):
        import vosk

        vosk.SetLogLevel(-1)  # لاگ‌های پرحجم C++ را خاموش کن
        if not os.path.isdir(os.path.join(self.model_path, "am")):
            raise FileNotFoundError(
                f"مدل Vosk در «{self.model_path}» نیست. از پنل مدیریت › مدل‌ها دانلودش کنید."
            )
        self._model = vosk.Model(self.model_path)

    # ------------------------------------------------------------ تبدیل
    def _transcribe(
        self,
        audio_path: str,
        language: str,
        progress_callback: Optional[ProgressCallback],
        **kwargs,
    ) -> TranscriptionResult:
        from vosk import KaldiRecognizer

        duration = get_duration(audio_path)
        rec = KaldiRecognizer(self._model, SAMPLE_RATE)
        rec.SetWords(True)

        segments: list[Segment] = []
        parts: list[str] = []
        processed_seconds = 0.0

        def take(res_json: str):
            res = json.loads(res_json)
            text = normalize_persian(res.get("text", ""))
            if not text:
                return
            words = res.get("result") or []
            start = words[0]["start"] if words else processed_seconds
            end = words[-1]["end"] if words else processed_seconds
            segments.append(Segment(start=start, end=end, text=text))
            parts.append(text)

        chunk_seconds = 5.0
        for chunk in decode_pcm16_chunks(audio_path, chunk_seconds=chunk_seconds):
            if rec.AcceptWaveform(chunk):
                take(rec.Result())
            processed_seconds += len(chunk) / (SAMPLE_RATE * 2)
            if progress_callback and duration > 0:
                pct = min(99.0, (processed_seconds / duration) * 100.0)
                progress_callback(pct, " ".join(parts))
        take(rec.FinalResult())

        return TranscriptionResult(
            text=normalize_persian(" ".join(parts)),
            segments=segments,
            language=language,
            duration=duration,
            model_name=self.model_name,
        )
