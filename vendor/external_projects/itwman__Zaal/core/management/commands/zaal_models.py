"""
مدیریت مدل‌ها از خط فرمان — پروژهٔ زال

    python manage.py zaal_models list
    python manage.py zaal_models download --recommended
    python manage.py zaal_models download stt-whisper-turbo tts-piper-mana
    python manage.py zaal_models verify
    python manage.py zaal_models export stt-whisper-turbo D:\\backup\\turbo.zip
    python manage.py zaal_models import D:\\backup\\turbo.zip
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core import downloader, hardware
from core.models import ModelAsset


class Command(BaseCommand):
    help = "فهرست، دانلود، بررسی و انتقال آفلاین مدل‌های زال"

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["list", "download", "verify", "export", "import"])
        parser.add_argument("items", nargs="*")
        parser.add_argument("--recommended", action="store_true",
                            help="مدل‌های پیشنهادی ردهٔ همین سیستم")

    def handle(self, *args, **opts):
        action = opts["action"]
        args = opts.get("items") or []
        if action == "list":
            tier = hardware.effective_tier()
            self.stdout.write(f"ردهٔ این سیستم: {tier}\n")
            for m in ModelAsset.objects.filter(in_catalog=True):
                mark = "★" if tier in m.tier_list else " "
                self.stdout.write(f"{mark} {m.slug:32} {m.get_status_display():14} "
                                  f"{m.total_size / 1024 ** 2:8.0f}MB  {m.title}")
            return

        if action == "import":
            if not args:
                raise CommandError("مسیر فایل zip را بدهید.")
            done = downloader.import_zip(Path(args[0]))
            if not done:
                raise CommandError("هیچ مدل معتبری در فایل نبود.")
            self.stdout.write(self.style.SUCCESS("نصب شد: " + "، ".join(done)))
            return

        if action == "export":
            if len(args) != 2:
                raise CommandError("شناسهٔ مدل و مسیر خروجی را بدهید.")
            m = self._get(args[0])
            if not m.is_ready:
                raise CommandError("این مدل هنوز آماده نیست.")
            out = downloader.export_zip(m, Path(args[1]))
            self.stdout.write(self.style.SUCCESS(f"ساخته شد: {out}"))
            return

        if action == "verify":
            qs = [self._get(s) for s in args] or ModelAsset.objects.exclude(status=ModelAsset.Status.MISSING)
            for m in qs:
                ok, msg = downloader.verify(m)
                ModelAsset.objects.filter(pk=m.pk).update(
                    status=ModelAsset.Status.READY if ok else ModelAsset.Status.BROKEN,
                    error="" if ok else msg)
                self.stdout.write((self.style.SUCCESS if ok else self.style.ERROR)(f"{m.slug}: {msg}"))
            return

        # download
        if opts["recommended"]:
            from core.catalog import recommended_set

            targets = recommended_set(hardware.effective_tier(), hardware.detect().ram_mb)
        else:
            targets = [self._get(s) for s in args]
        if not targets:
            raise CommandError("شناسهٔ مدل یا --recommended را بدهید.")
        for m in targets:
            if m.is_ready:
                self.stdout.write(f"✓ {m.slug} قبلاً آماده است")
                continue
            if m.license_warning:
                self.stdout.write(self.style.WARNING(f"مجوز: {m.license_warning}"))
            self.stdout.write(f"↓ {m.slug} ({m.total_size / 1024 ** 2:.0f}MB)…")
            downloader.download_asset(m.pk)
            m.refresh_from_db()
            if m.is_ready:
                self.stdout.write(self.style.SUCCESS(f"✓ {m.slug} آماده شد"))
            else:
                self.stdout.write(self.style.ERROR(f"✗ {m.slug}: {m.error}"))

    @staticmethod
    def _get(slug):
        try:
            return ModelAsset.objects.get(slug=slug)
        except ModelAsset.DoesNotExist as exc:
            raise CommandError(f"مدل ناشناخته: {slug}") from exc
