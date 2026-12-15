"""
سازگاری با نسخه‌های قبلی — پروژهٔ زال

هستهٔ موتورها به پکیج ``transcriber.engines`` منتقل شده است.
این فایل فقط برای این نگه داشته شده که کدهای قدیمی
(``from transcriber.engine import transcribe_file``) همچنان کار کنند.
"""

from .engines import (  # noqa: F401
    Segment,
    TranscriptionResult,
    normalize_persian,
    transcribe_file,
)
from .engines.whisper_engine import WhisperEngine as ZaalEngine  # noqa: F401
