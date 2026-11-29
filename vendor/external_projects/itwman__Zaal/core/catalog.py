"""
فهرست رسمی مدل‌های زال.

هر مدل در ``catalog.json`` با فهرست دقیق فایل‌ها، حجم و SHA-256 آمده تا:
* دانلود از هر منبعی (حتی سرور شخصی بدون API) ممکن باشد؛
* فایل ناقص یا خراب هرگز «آماده» حساب نشود.

نتیجهٔ آزمون (benchmark) هر مدل هم در همین فهرست است و در پنل نمایش داده می‌شود؛
این اعداد روی دادهٔ عمومی FLEURS فارسی و پردازندهٔ ۲ هسته‌ای اندازه‌گیری شده‌اند
(دستور ``python manage.py benchmark`` همین آزمون را روی سیستم خودتان اجرا می‌کند).
"""

from __future__ import annotations

import json
from pathlib import Path

CATALOG_PATH = Path(__file__).with_name("catalog.json")

_FIELDS = (
    "kind", "engine", "title", "description", "repo", "revision", "files", "license",
    "license_warning", "tiers", "ram_mb", "quality", "benchmark", "order", "options",
)


def load_catalog() -> list[dict]:
    with open(CATALOG_PATH, encoding="utf-8") as f:
        return json.load(f)["models"]


def sync_catalog() -> None:
    """ثبت/به‌روزرسانی مدل‌های فهرست در دیتابیس، بدون دست زدن به وضعیت دانلود."""
    from .models import ModelAsset

    seen = set()
    for item in load_catalog():
        seen.add(item["slug"])
        defaults = {k: item[k] for k in _FIELDS if k in item}
        arc = (item.get("options") or {}).get("archive")
        defaults["total_size"] = arc["size"] if arc else sum(f.get("size", 0) for f in item["files"])
        defaults["in_catalog"] = True
        obj, created = ModelAsset.objects.update_or_create(slug=item["slug"], defaults=defaults)
        # اگر فایل‌ها از قبل روی دیسک هستند (مثلاً بعد از نصب دوباره)، وضعیت را اصلاح کن
        if obj.status in (ModelAsset.Status.MISSING, ModelAsset.Status.BROKEN) and obj.files_present():
            obj.status = ModelAsset.Status.READY
            obj.downloaded_bytes = obj.total_size
            obj.error = ""
            obj.save(update_fields=["status", "downloaded_bytes", "error"])
        elif obj.status == ModelAsset.Status.READY and not obj.files_present():
            obj.status = ModelAsset.Status.MISSING
            obj.downloaded_bytes = 0
            obj.save(update_fields=["status", "downloaded_bytes"])
        elif obj.status in (ModelAsset.Status.QUEUED, ModelAsset.Status.DOWNLOADING):
            # سرور وسط دانلود بسته شده است
            obj.status = ModelAsset.Status.BROKEN
            obj.error = "دانلود نیمه‌کاره ماند. دوباره «دانلود» را بزنید تا ادامه پیدا کند."
            obj.save(update_fields=["status", "error"])
    ModelAsset.objects.exclude(slug__in=seen).update(in_catalog=False)


def ready_models(kind: str):
    from .models import ModelAsset

    return ModelAsset.objects.filter(kind=kind, status=ModelAsset.Status.READY, in_catalog=True)


def _fits_ram(m, ram_mb: int) -> bool:
    # مدل نباید بیش از ۶۰٪ رم سیستم را بگیرد (بقیه برای ویندوز و برنامه‌های دیگر)
    return not ram_mb or not m.ram_mb or m.ram_mb <= ram_mb * 0.6


def recommended(kind: str, tier: str, ram_mb: int | None = None):
    """بهترین مدل آمادهٔ مناسب این رده و این مقدار رم (بر اساس ترتیب فهرست)."""
    if ram_mb is None:
        from .hardware import detect

        ram_mb = detect().ram_mb
    ready = list(ready_models(kind).order_by("order"))
    for m in ready:
        if tier in m.tier_list and _fits_ram(m, ram_mb):
            return m
    for m in ready:
        if _fits_ram(m, ram_mb):
            return m
    return ready[0] if ready else None


def recommended_set(tier: str, ram_mb: int):
    """مدل‌هایی که برای این سیستم پیشنهاد می‌شود دانلود شوند."""
    from .models import ModelAsset

    out = []
    for kind in (ModelAsset.Kind.STT, ModelAsset.Kind.TTS):
        for m in ModelAsset.objects.filter(kind=kind, in_catalog=True).order_by("order"):
            if tier in m.tier_list and m.options.get("recommended") and _fits_ram(m, ram_mb):
                out.append(m)
    out += list(ModelAsset.objects.filter(kind=ModelAsset.Kind.G2P, in_catalog=True))
    return out
