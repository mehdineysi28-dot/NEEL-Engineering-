"""پنل مدیریت زال: تنظیمات، مدل‌ها، سخت‌افزار و نصب آفلاین."""

from __future__ import annotations

import tempfile
from pathlib import Path

from django import forms
from django.contrib import admin, messages
from django.http import FileResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html

from . import downloader, hardware
from .models import ModelAsset, SiteConfig

admin.site.site_header = "پنل مدیریت زال"
admin.site.site_title = "زال"
admin.site.index_title = "مدیریت زال"


def _size(n: int) -> str:
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.2f} GB"
    return f"{n / 1024 ** 2:.0f} MB"


@admin.register(SiteConfig)
class SiteConfigAdmin(admin.ModelAdmin):
    fieldsets = (
        ("دانلود مدل‌ها", {"fields": ("download_source", "custom_mirror_url")}),
        ("سخت‌افزار", {"fields": ("tier", "device", "cpu_threads"),
                       "description": "ردهٔ «خودکار» از روی پردازنده، رم و کارت گرافیک تعیین می‌شود. "
                                      "جزئیات در صفحهٔ «سخت‌افزار این سیستم»."}),
        ("گفتار به متن", {"fields": ("stt_default_model", "stt_beam_size", "stt_initial_prompt")}),
        ("متن به گفتار", {"fields": ("tts_default_voice", "tts_use_ezafe", "tts_use_homographs",
                                     "tts_sentence_pause")}),
    )

    def has_add_permission(self, request):
        return not SiteConfig.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        obj = SiteConfig.get()
        return HttpResponseRedirect(reverse("admin:core_siteconfig_change", args=[obj.pk]))

    def change_view(self, request, object_id, form_url="", extra_context=None):
        hw = hardware.detect()
        extra_context = extra_context or {}
        extra_context["subtitle"] = (
            f"ردهٔ تشخیص‌داده‌شدهٔ این سیستم: {dict(SiteConfig.Tier.choices)[hw.tier]} — "
            + "؛ ".join(hw.reasons)
        )
        return super().change_view(request, object_id, form_url, extra_context)


class ImportZipForm(forms.Form):
    zip_file = forms.FileField(label="فایل zip بستهٔ مدل")


@admin.register(ModelAsset)
class ModelAssetAdmin(admin.ModelAdmin):
    list_display = ("title", "kind", "status_badge", "size_display", "tiers_display",
                    "bench_display", "license_display")
    list_filter = ("kind", "status")
    search_fields = ("title", "slug", "repo")
    actions = ("action_download", "action_verify", "action_delete_files", "action_export")
    readonly_fields = [f.name for f in ModelAsset._meta.fields if f.name != "id"]
    change_list_template = "admin/core/modelasset/change_list.html"

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    # ------------------------------------------------------------ نمایش
    @admin.display(description="وضعیت")
    def status_badge(self, obj):
        colors = {"ready": "#1f9d55", "downloading": "#2b6cb0", "queued": "#2b6cb0",
                  "broken": "#c53030", "missing": "#718096"}
        label = obj.get_status_display()
        if obj.status in ("downloading", "queued"):
            label += f" ({obj.progress:.0f}٪)"
        html = format_html('<b style="color:{}">{}</b>', colors.get(obj.status, "#000"), label)
        if obj.error and obj.status == "broken":
            html = format_html('{}<br><small style="color:#c53030">{}</small>', html, obj.error[:200])
        return html

    @admin.display(description="حجم")
    def size_display(self, obj):
        return _size(obj.total_size)

    @admin.display(description="مناسب برای")
    def tiers_display(self, obj):
        names = {"light": "سبک", "medium": "متوسط", "strong": "قوی"}
        return "، ".join(names.get(t, t) for t in obj.tier_list)

    @admin.display(description="نتیجهٔ آزمون")
    def bench_display(self, obj):
        b = obj.benchmark or {}
        if not b:
            return "—"
        return format_html('<span dir="ltr" style="font-size:90%">{}</span>', b.get("summary", ""))

    @admin.display(description="مجوز")
    def license_display(self, obj):
        if obj.license_warning:
            return format_html('{} <span title="{}" style="color:#c05621">⚠</span>',
                               obj.license, obj.license_warning)
        return obj.license

    # ------------------------------------------------------------ عملیات
    @admin.action(description="دانلود (یا ادامهٔ دانلود) مدل‌های انتخاب‌شده")
    def action_download(self, request, queryset):
        started = [a.title for a in queryset if a.status != ModelAsset.Status.READY and
                   downloader.start_download(a)]
        if started:
            self.message_user(request, "دانلود شروع شد: " + "، ".join(started)
                              + ". صفحه را چند دقیقه بعد تازه کنید.", messages.SUCCESS)
        else:
            self.message_user(request, "مدلی برای دانلود نبود (یا قبلاً آماده/در حال دانلود است).",
                              messages.WARNING)
        warn = [a for a in queryset if a.license_warning]
        for a in warn:
            self.message_user(request, f"مجوز «{a.title}»: {a.license_warning}", messages.WARNING)

    @admin.action(description="بررسی سلامت فایل‌ها (SHA-256)")
    def action_verify(self, request, queryset):
        for a in queryset:
            ok, msg = downloader.verify(a, deep=True)
            if ok:
                ModelAsset.objects.filter(pk=a.pk).update(
                    status=ModelAsset.Status.READY, downloaded_bytes=a.total_size, error="")
                self.message_user(request, f"{a.title}: سالم ✓", messages.SUCCESS)
            else:
                ModelAsset.objects.filter(pk=a.pk).update(
                    status=ModelAsset.Status.BROKEN if a.local_dir.exists() else ModelAsset.Status.MISSING,
                    error=msg)
                self.message_user(request, f"{a.title}: {msg}", messages.ERROR)

    @admin.action(description="حذف فایل‌های مدل از دیسک")
    def action_delete_files(self, request, queryset):
        for a in queryset:
            downloader.delete_files(a)
        self.message_user(request, "فایل‌ها حذف شد.", messages.SUCCESS)

    @admin.action(description="ساخت بستهٔ آفلاین (zip) برای سیستم بدون اینترنت")
    def action_export(self, request, queryset):
        ready = [a for a in queryset if a.is_ready]
        if len(ready) != 1:
            self.message_user(request, "دقیقاً یک مدل «آماده» انتخاب کنید.", messages.ERROR)
            return None
        a = ready[0]
        dest = Path(tempfile.gettempdir()) / f"zaal-{a.slug}.zip"
        downloader.export_zip(a, dest)
        return FileResponse(open(dest, "rb"), as_attachment=True, filename=dest.name)

    # ------------------------------------------------------------ صفحه‌های اضافه
    def get_urls(self):
        return [
            path("hardware/", self.admin_site.admin_view(self.hardware_view), name="core_hardware"),
            path("import/", self.admin_site.admin_view(self.import_view), name="core_import"),
            path("recommended/", self.admin_site.admin_view(self.recommended_view),
                 name="core_recommended"),
        ] + super().get_urls()

    def hardware_view(self, request):
        hardware.detect.cache_clear()
        hw = hardware.detect()
        config = SiteConfig.get()
        tier = hardware.effective_tier(config)
        from .catalog import recommended_set

        rec = recommended_set(tier, hw.ram_mb)
        ctx = dict(self.admin_site.each_context(request), title="سخت‌افزار این سیستم", hw=hw,
                   tier=tier, tier_label=dict(SiteConfig.Tier.choices).get(tier, tier),
                   device=hardware.effective_device(config), threads=hardware.cpu_threads(config),
                   recommended=rec)
        return TemplateResponse(request, "admin/core/hardware.html", ctx)

    def recommended_view(self, request):
        """دانلود یک‌جای مدل‌های پیشنهادیِ ردهٔ این سیستم."""
        from .catalog import recommended_set

        picked = recommended_set(hardware.effective_tier(), hardware.detect().ram_mb)
        for m in picked:
            if not m.is_ready:
                downloader.start_download(m)
        self.message_user(request, "دانلود مدل‌های پیشنهادی شروع شد: "
                          + "، ".join(m.title for m in picked), messages.SUCCESS)
        return HttpResponseRedirect(reverse("admin:core_modelasset_changelist"))

    def import_view(self, request):
        form = ImportZipForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            f = form.cleaned_data["zip_file"]
            with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
                for chunk in f.chunks():
                    tmp.write(chunk)
                tmp_path = Path(tmp.name)
            try:
                installed = downloader.import_zip(tmp_path)
            except Exception as exc:  # noqa: BLE001
                installed = []
                self.message_user(request, f"فایل zip قابل خواندن نیست: {exc}", messages.ERROR)
            finally:
                tmp_path.unlink(missing_ok=True)
            if installed:
                self.message_user(request, "نصب شد: " + "، ".join(installed), messages.SUCCESS)
                return HttpResponseRedirect(reverse("admin:core_modelasset_changelist"))
            self.message_user(request, "هیچ مدل معتبری در این فایل پیدا نشد.", messages.ERROR)
        ctx = dict(self.admin_site.each_context(request), title="نصب مدل از فایل zip", form=form)
        return TemplateResponse(request, "admin/core/import.html", ctx)
