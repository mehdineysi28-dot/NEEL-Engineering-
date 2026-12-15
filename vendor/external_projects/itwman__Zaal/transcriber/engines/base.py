"""
زیرساخت مشترک موتورهای تبدیل گفتار به متن — پروژهٔ زال
=========================================================

هر موتور (ویسپر، Vosk، wav2vec2 و…) یک زیرکلاس از ``BaseEngine`` است.
این ماژول مستقل از جنگو است و در هر پروژهٔ پایتونی قابل استفاده است.

برای افزودن موتور جدید:
  1. فایلی مثل ``my_engine.py`` در همین پکیج بسازید.
  2. از ``BaseEngine`` ارث ببرید و ``_load`` و ``_transcribe`` را پیاده کنید.
  3. موتور را در ``registry.py`` ثبت کنید.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

logger = logging.getLogger("zaal.engines")

# ------------------------------------------------------- نرمال‌سازی متن فارسی

_DIGITS = str.maketrans("0123456789٤٥٦", "۰۱۲۳۴۵۶۷۸۹۴۵۶")


def normalize_persian(text: str) -> str:
    """نرمال‌سازی متن خروجی مدل برای فارسی معیار (حروف عربی، نیم‌فاصله، علائم، ارقام)."""
    if not text:
        return text
    from zaal_text.normalize import normalize_transcript

    return normalize_transcript(text).translate(_DIGITS)


# ------------------------------------------------------------------ ساختارها

@dataclass
class Segment:
    start: float
    end: float
    text: str

    def as_dict(self) -> dict:
        return {"start": round(self.start, 2), "end": round(self.end, 2), "text": self.text}


@dataclass
class TranscriptionResult:
    text: str
    segments: list[Segment] = field(default_factory=list)
    language: str = "fa"
    duration: float = 0.0
    processing_time: float = 0.0
    engine: str = ""
    model_name: str = ""


ProgressCallback = Callable[[float, str], None]


# ------------------------------------------------------------- کلاس پایه

class BaseEngine:
    """
    کلاس پایهٔ همهٔ موتورها.

    مدل به‌صورت تنبل (lazy) و فقط یک بار بارگذاری می‌شود؛ نمونه‌ها
    به ازای هر پیکربندی مشترک‌اند تا مدل چند بار در حافظه ننشیند.
    """

    #: شناسهٔ یکتای موتور (در UI و دیتابیس استفاده می‌شود)
    name: str = "base"
    #: عنوان نمایشی
    title: str = "Base"
    #: توضیح کوتاه برای UI
    description: str = ""

    _instances: dict[tuple, "BaseEngine"] = {}
    _instances_lock = threading.Lock()

    def __init__(self, **config):
        self.config = config
        self._model = None
        self._model_lock = threading.Lock()

    # ---------------------------------------------------------- singleton
    @classmethod
    def get(cls, **config) -> "BaseEngine":
        key = (cls.__name__, tuple(sorted((k, str(v)) for k, v in config.items())))
        with BaseEngine._instances_lock:
            if key not in BaseEngine._instances:
                BaseEngine._instances[key] = cls(**config)
            return BaseEngine._instances[key]

    # ------------------------------------------------- رابط عمومی
    @classmethod
    def is_available(cls) -> bool:
        """آیا وابستگی‌های این موتور نصب است؟"""
        raise NotImplementedError

    @classmethod
    def install_hint(cls) -> str:
        """دستور نصب وابستگی‌ها (برای نمایش به کاربر)."""
        return ""

    def warm_up(self):
        """بارگذاری پیش‌دستانهٔ مدل (شامل دانلود در اولین اجرا)."""
        self._ensure_model()

    def transcribe(
        self,
        audio_path: str,
        language: str = "fa",
        progress_callback: Optional[ProgressCallback] = None,
        **kwargs,
    ) -> TranscriptionResult:
        import os

        if not os.path.isfile(audio_path):
            raise FileNotFoundError(f"فایل یافت نشد: {audio_path}")

        self._ensure_model()
        t0 = time.time()
        result = self._transcribe(audio_path, language, progress_callback, **kwargs)
        result.processing_time = time.time() - t0
        result.engine = self.name
        if progress_callback:
            progress_callback(100.0, result.text)
        logger.info(
            "[%s] transcribed %.1fs audio in %.1fs",
            self.name, result.duration, result.processing_time,
        )
        return result

    # ------------------------------------------------- پیاده‌سازی زیرکلاس‌ها
    def _load(self):
        """بارگذاری مدل؛ خروجی در self._model ذخیره می‌شود."""
        raise NotImplementedError

    def _transcribe(
        self,
        audio_path: str,
        language: str,
        progress_callback: Optional[ProgressCallback],
        **kwargs,
    ) -> TranscriptionResult:
        raise NotImplementedError

    # ------------------------------------------------- داخلی
    def _ensure_model(self):
        if self._model is None:
            with self._model_lock:
                if self._model is None:
                    logger.info("[%s] loading model…", self.name)
                    t0 = time.time()
                    self._load()
                    logger.info("[%s] model loaded in %.1fs", self.name, time.time() - t0)
