"""ساخت صدا در پس‌زمینه — پروژهٔ زال"""

import logging
import threading
import time
import uuid

from django.core.files.base import ContentFile
from django.utils import timezone

from .models import SpeechJob

logger = logging.getLogger("zaal.speech")

# هم‌زمان فقط یک خوانش ساخته می‌شود (هر خوانش از همهٔ هسته‌ها استفاده می‌کند)
_work_lock = threading.Lock()


def build_request(voice_slug: str) -> dict:
    """پارامترهای ساخت صدا برای یک صدای آماده، به‌همراه مدل‌های کمکی تلفظ."""
    from core.models import ModelAsset, SiteConfig

    config = SiteConfig.get()
    asset = ModelAsset.objects.filter(slug=voice_slug, kind=ModelAsset.Kind.TTS).first()
    if not asset or not asset.is_ready:
        raise RuntimeError(
            "صدای انتخاب‌شده دانلود نشده است. از «پنل مدیریت › مدل‌های هوش مصنوعی» آن را دانلود کنید."
        )
    ezafe_dir = homographs = None
    if config.tts_use_ezafe:
        ez = ModelAsset.objects.filter(slug="g2p-ezafe-albert", status=ModelAsset.Status.READY).first()
        ezafe_dir = (ez.local_dir / ez.options.get("subdir", "")) if ez else None
    if config.tts_use_homographs:
        from zaal_text.g2p import DEFAULT_HOMOGRAPHS

        homographs = DEFAULT_HOMOGRAPHS
    return {
        "model_dir": str(asset.local_dir), "onnx": asset.options["onnx"],
        "ezafe_dir": str(ezafe_dir) if ezafe_dir else None,
        "homographs": str(homographs) if homographs else None,
        "pause": config.tts_sentence_pause,
    }


def _run(job_id: int):
    with _work_lock:
        job = SpeechJob.objects.get(pk=job_id)
        if job.status != SpeechJob.Status.PENDING:
            return
        job.status = SpeechJob.Status.PROCESSING
        job.save(update_fields=["status"])
        last = {"t": 0.0}

        def on_progress(pct):
            now = time.monotonic()
            if now - last["t"] >= 0.5 or pct >= 100:
                last["t"] = now
                SpeechJob.objects.filter(pk=job_id).update(progress=round(pct, 1))

        try:
            from .engines import encode_mp3
            from .worker import TTSWorker

            req = build_request(job.voice)
            req.update(text=job.text, speed=job.speed)
            result = TTSWorker.synthesize(req, progress=on_progress)
            mp3 = encode_mp3(result.audio, result.sample_rate)
            job.refresh_from_db()
            job.audio_file.save(f"{uuid.uuid4().hex}.mp3", ContentFile(mp3), save=False)
            job.normalized_text = result.normalized_text
            job.duration = result.duration
            job.processing_time = result.processing_time
            job.progress = 100.0
            job.status = SpeechJob.Status.DONE
            job.finished_at = timezone.now()
            job.save()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Speech job #%s failed", job_id)
            SpeechJob.objects.filter(pk=job_id).update(
                status=SpeechJob.Status.FAILED, error_message=str(exc), finished_at=timezone.now()
            )


def enqueue(job_id: int):
    t = threading.Thread(target=_run, args=(job_id,), daemon=True)
    t.start()
    return t
