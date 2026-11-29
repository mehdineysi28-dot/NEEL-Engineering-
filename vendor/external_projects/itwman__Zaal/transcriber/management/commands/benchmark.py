"""
آزمون دقت و سرعت مدل‌ها روی فایل‌های خودتان — پروژهٔ زال

یک پوشه بسازید و کنار هر فایل صوتی، متن درستش را با همان نام و پسوند .txt
بگذارید (مثلاً voice1.mp3 و voice1.txt). سپس:

    python manage.py benchmark D:\\testset
    python manage.py benchmark D:\\testset --models stt-whisper-turbo,stt-whisper-small

خروجی برای هر مدل آماده: درصد خطای واژه (WER)، درصد خطای حرف (CER، بدون
در نظر گرفتن فاصله و نیم‌فاصله) و ضریب زمان واقعی (RTF؛ ۰٫۵ یعنی هر دقیقه
صدا در ۳۰ ثانیه پردازش می‌شود). اگر فایل .txt نباشد فقط سرعت سنجیده می‌شود.
"""

import re
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.catalog import ready_models
from core.models import ModelAsset
from transcriber.tasks import get_engine

_AR = str.maketrans({"ي": "ی", "ك": "ک", "ة": "ه", "ۀ": "ه", "أ": "ا", "إ": "ا", "ؤ": "و", "ئ": "ی"})


def _norm(t: str) -> str:
    from zaal_text.normalize import normalize_for_speech

    t = normalize_for_speech(t).translate(_AR)        # عددها هر دو طرف به حروف
    t = re.sub(r"[^\w\s\u200c]", " ", t).replace("\u200c", " ")
    return re.sub(r"\s+", " ", t).strip()


def _edits(a, b) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


class Command(BaseCommand):
    help = "سنجش دقت (WER/CER) و سرعت مدل‌های گفتار به متن روی فایل‌های خودتان"

    def add_arguments(self, parser):
        parser.add_argument("folder", help="پوشهٔ فایل‌های صوتی (+ فایل .txt هم‌نام با متن درست)")
        parser.add_argument("--models", default=None, help="شناسهٔ مدل‌ها با کاما (پیش‌فرض: همهٔ مدل‌های آماده)")

    def handle(self, *args, **opts):
        folder = Path(opts["folder"])
        if not folder.is_dir():
            raise CommandError(f"پوشه پیدا نشد: {folder}")
        exts = {"." + e for e in settings.ZAAL_ALLOWED_EXTENSIONS}
        files = sorted(p for p in folder.iterdir() if p.suffix.lower() in exts)
        if not files:
            raise CommandError("هیچ فایل صوتی در پوشه نیست.")

        if opts["models"]:
            assets = [ModelAsset.objects.get(slug=s.strip()) for s in opts["models"].split(",")]
        else:
            assets = list(ready_models(ModelAsset.Kind.STT).order_by("order"))
        if not assets:
            raise CommandError("هیچ مدل آماده‌ای نیست؛ اول از پنل مدیریت مدل دانلود کنید.")

        rows = []
        for asset in assets:
            self.stdout.write(f"▶ {asset.title} …")
            engine = get_engine(asset.slug)
            t0 = time.time()
            engine.warm_up()
            load = time.time() - t0
            w_err = w_tot = c_err = c_tot = 0
            audio = proc = 0.0
            for f in files:
                res = engine.transcribe(str(f), language="fa")
                audio += res.duration
                proc += res.processing_time
                ref_file = f.with_suffix(".txt")
                if ref_file.is_file():
                    ref = _norm(ref_file.read_text(encoding="utf-8"))
                    hyp = _norm(res.text)
                    w_err += _edits(ref.split(), hyp.split())
                    w_tot += len(ref.split())
                    c_err += _edits(ref.replace(" ", ""), hyp.replace(" ", ""))
                    c_tot += len(ref.replace(" ", ""))
            rows.append((asset.title, 100 * w_err / w_tot if w_tot else None,
                         100 * c_err / c_tot if c_tot else None, proc / audio if audio else 0, load))

        self.stdout.write("\n" + "=" * 78)
        self.stdout.write(f"{'مدل':40} {'WER%':>7} {'CER%':>7} {'RTF':>6} {'بارگذاری':>9}")
        self.stdout.write("=" * 78)
        for title, wer, cer, rtf, load in rows:
            f = lambda v: f"{v:7.1f}" if v is not None else "      —"  # noqa: E731
            self.stdout.write(f"{title[:40]:40} {f(wer)} {f(cer)} {rtf:6.2f} {load:8.1f}s")
        self.stdout.write("\nRTF کمتر = سریع‌تر (۱ یعنی هم‌اندازهٔ طول صدا). WER/CER کمتر = دقیق‌تر.")
