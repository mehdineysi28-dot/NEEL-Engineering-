"""
موتور Whisper (پیاده‌سازی faster-whisper) — دقیق‌ترین گزینه برای فارسی

مبتنی بر CTranslate2؛ روی CPU با int8 بهینه می‌شود و روی GPU با float16.
مدل از پوشهٔ محلی بارگذاری می‌شود (دانلود از پنل مدیریت انجام می‌شود)، پس
هیچ‌وقت وسط تبدیل منتظر اینترنت نمی‌ماند.
"""

from __future__ import annotations

import os
from typing import Optional

from .base import BaseEngine, ProgressCallback, Segment, TranscriptionResult, normalize_persian


class WhisperEngine(BaseEngine):
    name = "whisper"
    title = "Whisper (faster-whisper)"
    description = "دقیق‌ترین موتور برای فارسی؛ پیشنهادی برای اکثر کاربردها."

    def __init__(
        self,
        model_path: str,
        model_name: str = "",
        device: str = "cpu",
        compute_type: str = "int8",
        cpu_threads: int = 0,
        beam_size: int = 5,
        word_timestamps: bool = True,
        **extra,
    ):
        super().__init__(model_path=model_path, device=device, compute_type=compute_type,
                         cpu_threads=cpu_threads)
        self.model_path = model_path
        self.model_size = model_name or os.path.basename(model_path)
        self.device = device
        self.compute_type = compute_type
        self.cpu_threads = cpu_threads or (os.cpu_count() or 4)
        self.beam_size = beam_size
        self.word_timestamps = word_timestamps

    @classmethod
    def is_available(cls) -> bool:
        try:
            import faster_whisper  # noqa: F401

            return True
        except ImportError:
            return False

    @classmethod
    def install_hint(cls) -> str:
        return "pip install faster-whisper"

    def _load(self):
        from faster_whisper import WhisperModel

        if not os.path.isfile(os.path.join(self.model_path, "model.bin")):
            raise FileNotFoundError(
                f"فایل مدل در «{self.model_path}» نیست. از پنل مدیریت › مدل‌ها دانلودش کنید."
            )
        try:
            self._model = WhisperModel(
                self.model_path,
                device=self.device,
                compute_type=self.compute_type,
                cpu_threads=self.cpu_threads,
                local_files_only=True,
            )
        except (RuntimeError, ValueError) as exc:
            if self.device == "cpu":
                raise
            # کارت گرافیک در دسترس نبود یا حافظه کم آورد → CPU
            self._logger_fallback(exc)
            self.device, self.compute_type = "cpu", "int8"
            self._model = WhisperModel(self.model_path, device="cpu", compute_type="int8",
                                       cpu_threads=self.cpu_threads, local_files_only=True)

    def _logger_fallback(self, exc):
        import logging

        logging.getLogger("zaal.engines").warning("GPU load failed (%s); falling back to CPU", exc)

    def _transcribe(
        self,
        audio_path: str,
        language: str,
        progress_callback: Optional[ProgressCallback],
        initial_prompt: Optional[str] = None,
        **kwargs,
    ) -> TranscriptionResult:
        segments_iter, info = self._model.transcribe(
            audio_path,
            language=language,
            beam_size=self.beam_size,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500},
            condition_on_previous_text=False,   # جلوگیری از تکرار/توهم
            initial_prompt=initial_prompt,
            # زمان‌بندی واژه‌به‌واژه: مدل‌های فارسیِ فاین‌تیون‌شده نشانهٔ زمان تولید
            # نمی‌کنند و بدون این، هر خط زیرنویس تا ۳۰ ثانیه می‌شد.
            word_timestamps=self.word_timestamps,
        )

        duration = float(info.duration or 0.0)
        segments: list[Segment] = []
        parts: list[str] = []

        for seg in segments_iter:
            clean = normalize_persian(seg.text)
            if not clean:
                continue
            if self.word_timestamps and getattr(seg, "words", None):
                segments.extend(_resegment(seg.words))
            else:
                segments.append(Segment(start=seg.start, end=seg.end, text=clean))
            parts.append(clean)
            if progress_callback and duration > 0:
                pct = min(99.0, (seg.end / duration) * 100.0)
                progress_callback(pct, " ".join(parts))

        return TranscriptionResult(
            text=normalize_persian(" ".join(parts)),
            segments=segments,
            language=info.language or language,
            duration=duration,
            model_name=self.model_size,
        )


_SENT_END = ("." , "؟", "?", "!", "…")


def _resegment(words, max_len: float = 7.0, max_gap: float = 0.6) -> list[Segment]:
    """واژه‌های زمان‌دار → خط‌های زیرنویس کوتاه (حداکثر ~۷ ثانیه، شکستن روی سکوت و پایان جمله)."""
    out: list[Segment] = []
    cur: list = []

    def flush():
        if cur:
            text = normalize_persian("".join(w.word for w in cur))
            if text:
                out.append(Segment(start=float(cur[0].start), end=float(cur[-1].end), text=text))
            cur.clear()

    for w in words:
        if cur:
            gap = float(w.start) - float(cur[-1].end)
            length = float(w.end) - float(cur[0].start)
            ends = cur[-1].word.strip().endswith(_SENT_END)
            if gap > max_gap or length > max_len or (ends and length > 2.0):
                flush()
        cur.append(w)
    flush()
    return out
