"""مدل‌های دیتابیس اپ متن به گفتار — پروژهٔ زال"""

from django.db import models


class SpeechJob(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "در صف"
        PROCESSING = "processing", "در حال ساخت صدا"
        DONE = "done", "انجام شد"
        FAILED = "failed", "خطا"

    text = models.TextField("متن")
    voice = models.CharField("صدا", max_length=80)
    speed = models.FloatField("سرعت", default=1.0)
    status = models.CharField("وضعیت", max_length=20, choices=Status.choices,
                              default=Status.PENDING, db_index=True)
    progress = models.FloatField("درصد پیشرفت", default=0.0)
    audio_file = models.FileField("فایل صوتی", upload_to="speech", blank=True, max_length=500)
    normalized_text = models.TextField("متن آماده‌شده برای خواندن", blank=True, default="")
    duration = models.FloatField("مدت (ثانیه)", null=True, blank=True)
    processing_time = models.FloatField("زمان ساخت (ثانیه)", null=True, blank=True)
    error_message = models.TextField("پیام خطا", blank=True, default="")
    created_at = models.DateTimeField("زمان ایجاد", auto_now_add=True)
    finished_at = models.DateTimeField("زمان پایان", null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "خوانش متن"
        verbose_name_plural = "خوانش‌های متن"

    def __str__(self):
        return self.title

    @property
    def title(self):
        t = " ".join(self.text.split())
        return (t[:60] + "…") if len(t) > 60 else t

    @property
    def duration_display(self):
        if not self.duration:
            return "—"
        m, s = divmod(int(round(self.duration)), 60)
        return f"{m:02d}:{s:02d}"
