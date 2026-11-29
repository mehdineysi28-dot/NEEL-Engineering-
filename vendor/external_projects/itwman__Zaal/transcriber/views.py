"""ویوهای اپ transcriber — پروژهٔ زال"""

import io
import os
import uuid

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from core import hardware
from core.catalog import ready_models
from core.models import ModelAsset, SiteConfig

from .engines import ENGINES
from .models import Transcription
from .tasks import enqueue, resolve_model


def _ext_ok(filename: str) -> bool:
    ext = os.path.splitext(filename)[1].lower().lstrip(".")
    return ext in settings.ZAAL_ALLOWED_EXTENSIONS


# ------------------------------------------------------------------ صفحات

def index(request):
    """صفحهٔ اصلی: فرم آپلود + آخرین تبدیل‌ها"""
    recent = Transcription.objects.all()[:8]
    models_ready = list(ready_models(ModelAsset.Kind.STT).order_by("order"))
    try:
        default_model = resolve_model().slug if models_ready else ""
    except RuntimeError:
        default_model = models_ready[0].slug if models_ready else ""
    return render(request, "transcriber/index.html", {
        "recent": recent,
        "allowed_extensions": settings.ZAAL_ALLOWED_EXTENSIONS,
        "models": models_ready,
        "default_model": default_model,
        "tier": hardware.effective_tier(),
        "tier_label": dict(SiteConfig.Tier.choices).get(hardware.effective_tier(), ""),
    })


def history(request):
    """تاریخچهٔ کامل تبدیل‌ها"""
    items = Transcription.objects.all()
    return render(request, "transcriber/history.html", {"items": items})


def detail(request, pk):
    """صفحهٔ نتیجهٔ یک تبدیل"""
    obj = get_object_or_404(Transcription, pk=pk)
    return render(request, "transcriber/detail.html", {"obj": obj})


# ------------------------------------------------------------------ API

@require_POST
def upload(request):
    """دریافت فایل صوتی، ثبت در دیتابیس و شروع پردازش پس‌زمینه."""
    f = request.FILES.get("audio_file")
    if not f:
        return JsonResponse({"ok": False, "error": "فایلی ارسال نشده است."}, status=400)
    if not _ext_ok(f.name):
        return JsonResponse(
            {"ok": False,
             "error": "پسوند فایل مجاز نیست. پسوندهای مجاز: "
                      + "، ".join(settings.ZAAL_ALLOWED_EXTENSIONS)},
            status=400,
        )

    # اعتبارسنجی مدل انتخابی
    try:
        asset = resolve_model(request.POST.get("model") or None)
    except RuntimeError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
    engine = asset.engine
    if engine not in ENGINES:
        return JsonResponse({"ok": False, "error": "موتور این مدل پشتیبانی نمی‌شود."}, status=400)
    if not ENGINES[engine].is_available():
        return JsonResponse(
            {"ok": False,
             "error": f"وابستگی‌های موتور «{ENGINES[engine].title}» نصب نیست. "
                      f"دستور نصب: {ENGINES[engine].install_hint()}"},
            status=400,
        )

    # نام امن و یکتا برای ذخیره روی دیسک؛ نام اصلی در دیتابیس می‌ماند
    ext = os.path.splitext(f.name)[1].lower()
    safe_name = f"{uuid.uuid4().hex}{ext}"

    obj = Transcription(original_name=f.name, engine=engine, model_slug=asset.slug)
    obj.audio_file.save(safe_name, f, save=True)
    enqueue(obj.pk)

    return JsonResponse({"ok": True, "id": obj.pk})


def status(request, pk):
    """وضعیت زندهٔ یک تبدیل (برای polling از سمت جاوااسکریپت)."""
    obj = get_object_or_404(Transcription, pk=pk)
    return JsonResponse({
        "ok": True,
        "id": obj.pk,
        "status": obj.status,
        "status_display": obj.get_status_display(),
        "progress": obj.progress,
        "text": obj.text,
        "error": obj.error_message,
        "duration": obj.duration,
        "processing_time": obj.processing_time,
    })


@require_POST
def delete(request, pk):
    """حذف یک تبدیل به‌همراه فایل صوتی آن."""
    obj = get_object_or_404(Transcription, pk=pk)
    if obj.audio_file and default_storage.exists(obj.audio_file.name):
        default_storage.delete(obj.audio_file.name)
    obj.delete()
    return redirect("transcriber:history")


# ------------------------------------------------------------------ خروجی‌ها

def download_txt(request, pk):
    """دانلود متن به صورت فایل txt (UTF-8)"""
    obj = get_object_or_404(Transcription, pk=pk)
    if obj.status != Transcription.Status.DONE:
        raise Http404
    base = os.path.splitext(obj.original_name)[0] or f"zaal-{obj.pk}"
    buf = io.BytesIO(obj.text.encode("utf-8"))
    return FileResponse(buf, as_attachment=True, filename=f"{base}.txt",
                        content_type="text/plain; charset=utf-8")


def download_docx(request, pk):
    """دانلود متن به صورت فایل Word با فونت وزیر و راست‌به‌چپ"""
    obj = get_object_or_404(Transcription, pk=pk)
    if obj.status != Transcription.Status.DONE:
        raise Http404

    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt

    doc = Document()

    def add_rtl_paragraph(text, bold=False, size=12):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        # راست‌به‌چپ کردن پاراگراف
        pPr = p._p.get_or_add_pPr()
        bidi = pPr.makeelement(qn("w:bidi"), {})
        pPr.append(bidi)
        run = p.add_run(text)
        run.bold = bold
        run.font.name = "Vazirmatn"
        run.font.size = Pt(size)
        rPr = run._r.get_or_add_rPr()
        rFonts = rPr.makeelement(qn("w:rFonts"), {qn("w:cs"): "Vazirmatn"})
        rPr.append(rFonts)
        rtl = rPr.makeelement(qn("w:rtl"), {})
        rPr.append(rtl)
        return p

    add_rtl_paragraph(f"متن پیاده‌شدهٔ «{obj.original_name}»", bold=True, size=14)
    for para in obj.text.split("\n"):
        if para.strip():
            add_rtl_paragraph(para.strip())

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    base = os.path.splitext(obj.original_name)[0] or f"zaal-{obj.pk}"
    return FileResponse(
        buf, as_attachment=True, filename=f"{base}.docx",
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


def download_srt(request, pk):
    """دانلود زیرنویس SRT (برای فایل‌های ویدیویی)"""
    obj = get_object_or_404(Transcription, pk=pk)
    if obj.status != Transcription.Status.DONE or not obj.segments_json:
        raise Http404

    def fmt(t):
        ms = int(round((t - int(t)) * 1000))
        h, rem = divmod(int(t), 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    lines = []
    for i, seg in enumerate(obj.segments_json, 1):
        lines += [str(i), f"{fmt(seg['start'])} --> {fmt(seg['end'])}", seg["text"], ""]

    base = os.path.splitext(obj.original_name)[0] or f"zaal-{obj.pk}"
    buf = io.BytesIO("\n".join(lines).encode("utf-8"))
    return FileResponse(buf, as_attachment=True, filename=f"{base}.srt",
                        content_type="text/plain; charset=utf-8")
