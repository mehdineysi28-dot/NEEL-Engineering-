"""ویوهای اپ متن به گفتار — پروژهٔ زال"""

from django.core.files.storage import default_storage
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.catalog import ready_models
from core.models import ModelAsset, SiteConfig

from . import engines
from .models import SpeechJob
from .tasks import enqueue

MAX_CHARS = 20000


def _voices():
    return list(ready_models(ModelAsset.Kind.TTS).order_by("order"))


def index(request):
    config = SiteConfig.get()
    voices = _voices()
    default = config.tts_default_voice if any(v.slug == config.tts_default_voice for v in voices) else (
        voices[0].slug if voices else "")
    return render(request, "speech/index.html", {
        "voices": voices,
        "default_voice": default,
        "engine_available": engines.is_available(),
        "recent": SpeechJob.objects.all()[:8],
        "max_chars": MAX_CHARS,
        "missing_voices": ModelAsset.objects.filter(kind=ModelAsset.Kind.TTS, in_catalog=True)
        .exclude(status=ModelAsset.Status.READY).count(),
    })


def history(request):
    return render(request, "speech/history.html", {"items": SpeechJob.objects.all()})


def detail(request, pk):
    return render(request, "speech/detail.html", {"obj": get_object_or_404(SpeechJob, pk=pk)})


@require_POST
def create(request):
    text = (request.POST.get("text") or "").strip()
    voice = request.POST.get("voice") or ""
    try:
        speed = float(request.POST.get("speed") or 1.0)
    except ValueError:
        speed = 1.0
    if not text:
        return JsonResponse({"ok": False, "error": "متنی وارد نشده است."}, status=400)
    if len(text) > MAX_CHARS:
        return JsonResponse({"ok": False, "error": f"متن نباید بیشتر از {MAX_CHARS:,} نویسه باشد."},
                            status=400)
    if not engines.is_available():
        return JsonResponse({"ok": False, "error": "کتابخانهٔ piper-tts نصب نیست: pip install piper-tts"},
                            status=400)
    if not any(v.slug == voice for v in _voices()):
        return JsonResponse({"ok": False, "error": "صدای انتخاب‌شده آماده نیست."}, status=400)
    job = SpeechJob.objects.create(text=text, voice=voice, speed=max(0.5, min(2.0, speed)))
    enqueue(job.pk)
    return JsonResponse({"ok": True, "id": job.pk})


def status(request, pk):
    job = get_object_or_404(SpeechJob, pk=pk)
    return JsonResponse({
        "ok": True, "id": job.pk, "status": job.status, "status_display": job.get_status_display(),
        "progress": job.progress, "error": job.error_message,
        "audio_url": reverse("speech:audio", args=[job.pk]) if job.audio_file else "",
        "duration": job.duration, "processing_time": job.processing_time,
    })


def audio(request, pk):
    job = get_object_or_404(SpeechJob, pk=pk)
    if not job.audio_file:
        raise Http404
    download = request.GET.get("download") == "1"
    return FileResponse(job.audio_file.open("rb"), as_attachment=download,
                        filename=f"zaal-speech-{job.pk}.mp3", content_type="audio/mpeg")


@require_POST
def delete(request, pk):
    job = get_object_or_404(SpeechJob, pk=pk)
    if job.audio_file and default_storage.exists(job.audio_file.name):
        default_storage.delete(job.audio_file.name)
    job.delete()
    return redirect("speech:history")
