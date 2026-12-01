"""
اجرای پردازش در پس‌زمینه — پروژهٔ زال

پردازش هر فایل در یک نخ (Thread) جداگانه انجام می‌شود تا رابط کاربری
قفل نشود. وضعیت و پیشرفت به‌صورت زنده در دیتابیس به‌روزرسانی می‌شود
و فرانت‌اند با polling آن را می‌خواند.

نکته: در استقرار بزرگ‌مقیاس می‌توانید همین توابع را داخل Celery صدا
بزنید؛ پکیج engines بدون تغییر کار می‌کند.
"""

import logging
import threading
import time

from django.utils import timezone

from .engines import BaseEngine, get_engine_class
from .models import Transcription

logger = logging.getLogger("zaal.tasks")

# صف سراسری: هم‌زمان فقط یک تبدیل اجرا می‌شود تا CPU اشباع نشود.
# (هر تبدیل خودش از همهٔ هسته‌ها استفاده می‌کند؛ موازی‌کاری سودی ندارد.)
_work_lock = threading.Lock()


def resolve_model(slug: str | None = None):
    """مدل انتخابی کاربر، یا پیش‌فرض تنظیمات، یا بهترین مدل آمادهٔ ردهٔ این سیستم."""
    from core import hardware
    from core.catalog import recommended
    from core.models import ModelAsset, SiteConfig

    config = SiteConfig.get()
    for candidate in (slug, config.stt_default_model):
        if candidate:
            m = ModelAsset.objects.filter(slug=candidate, kind=ModelAsset.Kind.STT).first()
            if m and m.is_ready:
                return m
            if candidate == slug and slug:
                raise RuntimeError(
                    "مدل انتخاب‌شده آماده نیست. از «پنل مدیریت › مدل‌های هوش مصنوعی» دانلودش کنید."
                )
    m = recommended(ModelAsset.Kind.STT, hardware.effective_tier(config))
    if not m:
        raise RuntimeError(
            "هنوز هیچ مدل گفتار به متنی دانلود نشده است. "
            "به «پنل مدیریت › مدل‌های هوش مصنوعی» بروید و «دانلود مدل‌های پیشنهادی» را بزنید."
        )
    return m


def get_engine(slug: str | None = None) -> BaseEngine:
    """ساخت/گرفتن نمونهٔ موتور برای یک مدل آماده، با تنظیمات سخت‌افزار از پنل."""
    from core import hardware
    from core.models import SiteConfig

    asset = resolve_model(slug)
    config = SiteConfig.get()
    device, compute_type = hardware.effective_device(config)
    beam = config.stt_beam_size or 5
    cls = get_engine_class(asset.engine)
    return cls.get(
        model_path=str(asset.local_dir),
        model_name=asset.title,
        device=device,
        compute_type=asset.options.get("compute_type_" + device, compute_type),
        cpu_threads=hardware.cpu_threads(config),
        beam_size=beam,
    )


def _run(transcription_id: int):
    obj = Transcription.objects.get(pk=transcription_id)
    with _work_lock:
        obj.refresh_from_db()
        if obj.status != Transcription.Status.PENDING:
            return
        # progress = -1 یعنی «در حال آماده‌سازی/دانلود مدل» (قبل از شروع تبدیل)
        obj.status = Transcription.Status.PROCESSING
        obj.progress = -1.0
        obj.save(update_fields=["status", "progress"])

        # مرحلهٔ ۱: بارگذاری مدل (در اولین اجرا شامل دانلود است).
        # جدا از تبدیل انجام می‌شود تا اگر دانلود ممکن نبود، به‌جای
        # هنگ کردن، خطای واضح ثبت شود.
        try:
            engine = get_engine(obj.model_slug or None)
            engine.warm_up()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Model load/download failed for #%s", transcription_id)
            obj.refresh_from_db()
            obj.status = Transcription.Status.FAILED
            obj.error_message = f"بارگذاری مدل ناموفق بود: {exc}"
            obj.finished_at = timezone.now()
            obj.save(update_fields=["status", "error_message", "finished_at"])
            return

        Transcription.objects.filter(pk=transcription_id).update(progress=0.0)

        # پیشرفت را حداکثر هر ۱ ثانیه در دیتابیس بنویس (نه هر قطعه)
        last_save = {"t": 0.0}

        def on_progress(pct: float, partial_text: str):
            now = time.monotonic()
            if now - last_save["t"] >= 1.0 or pct >= 100.0:
                last_save["t"] = now
                Transcription.objects.filter(pk=transcription_id).update(
                    progress=round(pct, 1), text=partial_text
                )

        try:
            from core.models import SiteConfig

            prompt = SiteConfig.get().stt_initial_prompt.strip() or None
            result = engine.transcribe(
                obj.audio_file.path,
                language="fa",
                progress_callback=on_progress,
                **({"initial_prompt": prompt} if prompt and obj.engine == "whisper" else {}),
            )
            obj.refresh_from_db()
            obj.text = result.text
            obj.segments_json = [s.as_dict() for s in result.segments]
            obj.language = result.language
            obj.duration = result.duration
            obj.processing_time = result.processing_time
            obj.model_size = result.model_name
            obj.progress = 100.0
            obj.status = Transcription.Status.DONE
            obj.finished_at = timezone.now()
            obj.save()
            logger.info("Transcription #%s done (engine=%s).", transcription_id, obj.engine)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Transcription #%s failed", transcription_id)
            obj.refresh_from_db()
            obj.status = Transcription.Status.FAILED
            obj.error_message = str(exc)
            obj.finished_at = timezone.now()
            obj.save(update_fields=["status", "error_message", "finished_at"])


def enqueue(transcription_id: int):
    """شروع پردازش در پس‌زمینه."""
    t = threading.Thread(target=_run, args=(transcription_id,), daemon=True)
    t.start()
    return t
