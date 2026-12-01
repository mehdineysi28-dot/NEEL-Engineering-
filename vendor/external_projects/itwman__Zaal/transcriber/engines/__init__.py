"""پکیج موتورهای تبدیل گفتار به متن — پروژهٔ زال"""

from .base import BaseEngine, Segment, TranscriptionResult, normalize_persian
from .registry import DEFAULT_ENGINE, ENGINES, get_engine_class, list_engines

__all__ = [
    "BaseEngine",
    "Segment",
    "TranscriptionResult",
    "normalize_persian",
    "DEFAULT_ENGINE",
    "ENGINES",
    "get_engine_class",
    "list_engines",
    "transcribe_file",
]


def transcribe_file(audio_path: str, engine: str = DEFAULT_ENGINE, **kwargs):
    """
    میان‌بر سطح ماژول: تبدیل یک فایل با موتور دلخواه (مستقل از جنگو).

    >>> from transcriber.engines import transcribe_file
    >>> result = transcribe_file("voice.mp3", engine="whisper",
    ...                          model_path="models/stt/stt-whisper-turbo")
    >>> print(result.text)
    """
    cls = get_engine_class(engine)
    transcribe_kwargs = {
        k: kwargs.pop(k) for k in ("initial_prompt", "language") if k in kwargs
    }
    return cls.get(**kwargs).transcribe(audio_path, **transcribe_kwargs)
