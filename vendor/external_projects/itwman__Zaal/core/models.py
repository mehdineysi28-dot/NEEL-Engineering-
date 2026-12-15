"""
مدل‌های دیتابیس هستهٔ زال: تنظیمات کلی (از پنل مدیریت) و فهرست مدل‌های هوش مصنوعی.

همهٔ تنظیمات زال از پنل مدیریت انجام می‌شود؛ نیازی به فایل .env نیست.
"""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.db import models


class SiteConfig(models.Model):
    """تنظیمات سراسری زال (تک‌رکوردی)."""

    class Source(models.TextChoices):
        HF_MIRROR = "hf-mirror", "hf-mirror.com (بدون فیلترشکن از ایران)"
        HUGGINGFACE = "huggingface", "huggingface.co (سایت اصلی)"
        CUSTOM = "custom", "سرور اختصاصی (آینهٔ خودتان)"

    class Device(models.TextChoices):
        AUTO = "auto", "خودکار"
        CPU = "cpu", "فقط پردازنده (CPU)"
        CUDA = "cuda", "کارت گرافیک انویدیا (CUDA)"

    class Tier(models.TextChoices):
        AUTO = "auto", "تشخیص خودکار"
        LIGHT = "light", "سبک (سیستم ضعیف)"
        MEDIUM = "medium", "متوسط"
        STRONG = "strong", "قوی (کارت گرافیک)"

    # ------------------------------------------------ دانلود
    download_source = models.CharField(
        "منبع دانلود مدل‌ها", max_length=20, choices=Source.choices, default=Source.HF_MIRROR
    )
    custom_mirror_url = models.URLField(
        "آدرس سرور اختصاصی", blank=True, default="",
        help_text="مثلاً https://dl.example.ir/zaal-models — ساختار پوشه: {آدرس}/{شناسهٔ مخزن}/{نام فایل}",
    )

    # ------------------------------------------------ سخت‌افزار
    tier = models.CharField("ردهٔ سخت‌افزار", max_length=10, choices=Tier.choices, default=Tier.AUTO)
    device = models.CharField("پردازشگر", max_length=10, choices=Device.choices, default=Device.AUTO)
    cpu_threads = models.PositiveSmallIntegerField(
        "تعداد نخ‌های CPU", default=0, help_text="۰ یعنی همهٔ هسته‌ها"
    )

    # ------------------------------------------------ گفتار به متن
    stt_default_model = models.CharField(
        "مدل پیش‌فرض گفتار به متن", max_length=80, blank=True, default="",
        help_text="خالی = انتخاب خودکار بر اساس ردهٔ سخت‌افزار",
    )
    stt_beam_size = models.PositiveSmallIntegerField(
        "beam size", default=0,
        help_text="۰ = خودکار (سیستم سبک ۱، بقیه ۵). عدد بزرگ‌تر کمی دقیق‌تر ولی کندتر است.",
    )
    stt_initial_prompt = models.TextField(
        "واژه‌نامهٔ اختصاصی", blank=True, default="",
        help_text="نام‌ها و اصطلاحات تخصصی که زیاد در فایل‌هایتان می‌آید (با «،» جدا کنید). "
                  "به مدل کمک می‌کند آن‌ها را درست بنویسد.",
    )

    # ------------------------------------------------ متن به گفتار
    tts_default_voice = models.CharField(
        "صدای پیش‌فرض", max_length=80, blank=True, default="",
        help_text="خالی = اولین صدای آماده",
    )
    tts_use_ezafe = models.BooleanField(
        "تشخیص کسرهٔ اضافه", default=True,
        help_text="تلفظ «کتابِ مردِ بزرگ» را درست می‌کند (نیازمند مدل «تشخیص کسرهٔ اضافه»).",
    )
    tts_use_homographs = models.BooleanField(
        "تشخیص هم‌نگاشت‌ها", default=True,
        help_text="مثلاً «کرم» را بسته به جمله کَرَم، کِرم یا کِرِم می‌خواند.",
    )
    tts_sentence_pause = models.FloatField("مکث بین جمله‌ها (ثانیه)", default=0.35)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "تنظیمات زال"
        verbose_name_plural = "تنظیمات زال"

    def __str__(self):
        return "تنظیمات زال"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get(cls) -> "SiteConfig":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def download_base(self) -> tuple[str, str]:
        """(آدرس پایه، قالب مسیر). قالب برای هاگینگ‌فیس و سرور اختصاصی فرق دارد."""
        if self.download_source == self.Source.CUSTOM and self.custom_mirror_url:
            return self.custom_mirror_url.rstrip("/"), "{base}/{repo}/{path}"
        if self.download_source == self.Source.HUGGINGFACE:
            return "https://huggingface.co", "{base}/{repo}/resolve/{rev}/{path}"
        return "https://hf-mirror.com", "{base}/{repo}/resolve/{rev}/{path}"


class ModelAsset(models.Model):
    """یک مدل هوش مصنوعی قابل دانلود (فهرست آن در catalog.py تعریف شده است)."""

    class Kind(models.TextChoices):
        STT = "stt", "گفتار به متن"
        TTS = "tts", "متن به گفتار"
        G2P = "g2p", "تلفظ (کمکی)"

    class Status(models.TextChoices):
        MISSING = "missing", "دانلود نشده"
        QUEUED = "queued", "در صف دانلود"
        DOWNLOADING = "downloading", "در حال دانلود"
        READY = "ready", "آماده"
        BROKEN = "broken", "ناقص یا خراب"

    slug = models.SlugField("شناسه", max_length=80, unique=True)
    kind = models.CharField("نوع", max_length=5, choices=Kind.choices, db_index=True)
    engine = models.CharField("موتور", max_length=30)
    title = models.CharField("عنوان", max_length=150)
    description = models.TextField("توضیح", blank=True, default="")
    repo = models.CharField("مخزن", max_length=200)
    revision = models.CharField("نسخه", max_length=80, default="main")
    files = models.JSONField("فایل‌ها", default=list)
    total_size = models.BigIntegerField("حجم کل (بایت)", default=0)
    license = models.CharField("مجوز", max_length=100, blank=True, default="")
    license_warning = models.TextField("هشدار مجوز", blank=True, default="")
    tiers = models.CharField("رده‌های مناسب", max_length=40, default="light,medium,strong")
    ram_mb = models.PositiveIntegerField("حافظهٔ لازم (MB)", default=0)
    quality = models.PositiveSmallIntegerField("کیفیت (۱ تا ۵)", default=3)
    benchmark = models.JSONField("نتیجهٔ آزمون", default=dict, blank=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=100)
    options = models.JSONField("تنظیمات موتور", default=dict, blank=True)

    status = models.CharField(
        "وضعیت", max_length=15, choices=Status.choices, default=Status.MISSING, db_index=True
    )
    downloaded_bytes = models.BigIntegerField("دانلودشده (بایت)", default=0)
    error = models.TextField("خطا", blank=True, default="")
    in_catalog = models.BooleanField("در فهرست رسمی", default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["kind", "order", "slug"]
        verbose_name = "مدل هوش مصنوعی"
        verbose_name_plural = "مدل‌های هوش مصنوعی"

    def __str__(self):
        return self.title

    # ------------------------------------------------ مسیرها
    @property
    def local_dir(self) -> Path:
        return Path(settings.ZAAL_MODEL_DIR) / self.kind / self.slug

    @property
    def progress(self) -> float:
        if not self.total_size:
            return 0.0
        return min(100.0, 100.0 * self.downloaded_bytes / self.total_size)

    @property
    def tier_list(self) -> list[str]:
        return [t for t in self.tiers.split(",") if t]

    @property
    def is_ready(self) -> bool:
        return self.status == self.Status.READY

    def files_present(self) -> bool:
        """بررسی سریع: همهٔ فایل‌ها با حجم درست روی دیسک هستند؟"""
        for f in self.files:
            p = self.local_dir / f["path"]
            if not p.is_file():
                return False
            if f.get("size") and p.stat().st_size != f["size"]:
                return False
        return bool(self.files)
