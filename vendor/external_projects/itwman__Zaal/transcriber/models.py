"""مدل‌های دیتابیس اپ transcriber — پروژهٔ زال"""

import os

from django.db import models


def upload_path(instance, filename):
    """مسیر ذخیرهٔ فایل‌های صوتی آپلودشده."""
    return os.path.join("uploads", filename)


class Transcription(models.Model):
    """یک درخواست تبدیل گفتار به متن."""

    class Status(models.TextChoices):
        PENDING = "pending", "در صف"
        PROCESSING = "processing", "در حال پردازش"
        DONE = "done", "انجام شد"
        FAILED = "failed", "خطا"

    audio_file = models.FileField("فایل صوتی", upload_to=upload_path, max_length=500)
    original_name = models.CharField("نام اصلی فایل", max_length=300)
    status = models.CharField(
        "وضعیت", max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    engine = models.CharField("موتور", max_length=30, default="whisper", db_index=True)
    model_slug = models.CharField("شناسهٔ مدل", max_length=80, blank=True, default="")
    text = models.TextField("متن نهایی", blank=True, default="")
    segments_json = models.JSONField("قطعات زمان‌بندی‌شده", blank=True, default=list)
    language = models.CharField("زبان", max_length=10, blank=True, default="fa")
    duration = models.FloatField("مدت فایل (ثانیه)", null=True, blank=True)
    progress = models.FloatField("درصد پیشرفت", default=0.0)
    error_message = models.TextField("پیام خطا", blank=True, default="")
    model_size = models.CharField("مدل استفاده‌شده", max_length=50, blank=True, default="")
    processing_time = models.FloatField("زمان پردازش (ثانیه)", null=True, blank=True)
    created_at = models.DateTimeField("زمان ایجاد", auto_now_add=True)
    finished_at = models.DateTimeField("زمان پایان", null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "تبدیل صوت به متن"
        verbose_name_plural = "تبدیل‌های صوت به متن"

    def __str__(self):
        return f"{self.original_name} ({self.get_status_display()})"

    @property
    def duration_display(self):
        """نمایش مدت به صورت mm:ss یا hh:mm:ss"""
        if not self.duration:
            return "—"
        total = int(self.duration)
        h, rem = divmod(total, 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

    @property
    def word_count(self):
        return len(self.text.split()) if self.text else 0
