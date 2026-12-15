"""
رجیستری موتورها — پروژهٔ زال

هر «مدل» در فهرست مدل‌ها (core/catalog.json) یک موتور دارد؛ این‌جا نام موتور
به کلاس پیاده‌سازی آن نگاشت می‌شود.
"""

from __future__ import annotations

from .base import BaseEngine
from .vosk_engine import VoskEngine
from .whisper_engine import WhisperEngine

ENGINES: dict[str, type[BaseEngine]] = {
    WhisperEngine.name: WhisperEngine,
    VoskEngine.name: VoskEngine,
}

DEFAULT_ENGINE = WhisperEngine.name


def get_engine_class(name: str) -> type[BaseEngine]:
    if name not in ENGINES:
        raise KeyError(f"موتور ناشناخته: {name!r}. موتورهای موجود: {list(ENGINES)}")
    return ENGINES[name]


def list_engines() -> list[dict]:
    return [
        {
            "name": cls.name,
            "title": cls.title,
            "description": cls.description,
            "available": cls.is_available(),
            "install_hint": cls.install_hint(),
        }
        for cls in ENGINES.values()
    ]
