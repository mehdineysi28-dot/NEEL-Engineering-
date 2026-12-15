"""تست‌های هستهٔ زال: متن فارسی، فهرست مدل‌ها، دانلودر و تنظیمات."""

import hashlib
import http.server
import tempfile
import threading
from pathlib import Path

from django.test import TestCase, override_settings
from django.urls import reverse

from zaal_text.normalize import normalize_for_speech, normalize_transcript, split_sentences
from zaal_text.numbers import ordinal, to_words

from . import downloader, hardware
from .models import ModelAsset, SiteConfig


class NumberTests(TestCase):
    def test_integers(self):
        self.assertEqual(to_words(0), "صفر")
        self.assertEqual(to_words(1405), "هزار و چهارصد و پنج")
        self.assertEqual(to_words("۱۲٬۵۰۰"), "دوازده هزار و پانصد")
        self.assertEqual(to_words(2_000_000), "دو میلیون")

    def test_decimals(self):
        self.assertEqual(to_words("2.5"), "دو و پنج دهم")
        self.assertEqual(to_words("0.25"), "بیست و پنج صدم")

    def test_ordinals(self):
        self.assertEqual(ordinal(1), "یکم")
        self.assertEqual(ordinal(3), "سوم")
        self.assertEqual(ordinal(23), "بیست و سوم")
        self.assertEqual(ordinal(30), "سی‌ام")


class SpeechNormalizeTests(TestCase):
    def test_date_and_time(self):
        out = normalize_for_speech("جلسه ۱۴۰۵/۰۸/۰۳ ساعت ۱۴:۳۰ است.")
        self.assertIn("سوم آبان هزار و چهارصد و پنج", out)
        self.assertIn("ساعت چهارده و نیم", out)
        self.assertNotIn("ساعت ساعت", out)

    def test_percent_price_phone(self):
        out = normalize_for_speech("قیمت ۱۲٬۵۰۰٬۰۰۰ تومان، تخفیف ۱۵٪، تلفن 09125347596")
        self.assertIn("دوازده میلیون و پانصد هزار تومان", out)
        self.assertIn("پانزده درصد", out)
        self.assertIn("صفر نه یک دو", out)

    def test_letters_are_not_eaten_by_abbreviations(self):
        # «ص» و «م» داخل واژه‌ها نباید به اختصار تبدیل شوند
        self.assertEqual(normalize_for_speech("صدای مردم"), "صدای مردم")

    def test_dimensions(self):
        self.assertIn("سه در چهار متر", normalize_for_speech("فرش ۳×۴ متر"))

    def test_sentence_split(self):
        self.assertEqual(split_sentences("سلام. خوبی؟ بله"), ["سلام.", "خوبی؟", "بله"])
        long = "واژه " * 120
        self.assertTrue(all(len(s) <= 220 for s in split_sentences(long)))


class TranscriptNormalizeTests(TestCase):
    def test_zwnj(self):
        self.assertEqual(normalize_transcript("می روم و کتاب ها را"), "می‌روم و کتاب‌ها را")

    def test_arabic_and_punct(self):
        self.assertEqual(normalize_transcript("علي ، كتاب"), "علی، کتاب")


class _Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@override_settings(ZAAL_MODEL_DIR=tempfile.mkdtemp())
class DownloaderTests(TestCase):
    """دانلود از یک «سرور اختصاصی» محلی، ادامه از نقطهٔ قطع و بررسی SHA-256."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        repo = self.root / "test" / "repo"
        repo.mkdir(parents=True)
        self.payload = b"zaal" * 300_000
        (repo / "model.bin").write_bytes(self.payload)
        handler = lambda *a, **k: _Handler(*a, directory=str(self.root), **k)  # noqa: E731
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        cfg = SiteConfig.get()
        cfg.download_source = SiteConfig.Source.CUSTOM
        cfg.custom_mirror_url = f"http://127.0.0.1:{self.httpd.server_port}"
        cfg.save()
        self.asset = ModelAsset.objects.create(
            slug="test-asset", kind="stt", engine="whisper", title="test", repo="test/repo",
            files=[{"path": "model.bin", "size": len(self.payload),
                    "sha256": hashlib.sha256(self.payload).hexdigest()}],
            total_size=len(self.payload),
        )

    def tearDown(self):
        self.httpd.shutdown()

    def test_download_resume_and_verify(self):
        # نیمی از فایل از قبل دانلود شده (قطع اینترنت)
        part = self.asset.local_dir / "model.bin.part"
        part.parent.mkdir(parents=True, exist_ok=True)
        part.write_bytes(self.payload[: len(self.payload) // 2])
        downloader.download_asset(self.asset.pk)
        self.asset.refresh_from_db()
        self.assertEqual(self.asset.status, ModelAsset.Status.READY, self.asset.error)
        self.assertEqual((self.asset.local_dir / "model.bin").read_bytes(), self.payload)

    def test_corrupt_file_is_not_ready(self):
        self.asset.files[0]["sha256"] = "0" * 64
        self.asset.save()
        downloader.download_asset(self.asset.pk)
        self.asset.refresh_from_db()
        self.assertEqual(self.asset.status, ModelAsset.Status.BROKEN)

    def test_export_import_roundtrip(self):
        downloader.download_asset(self.asset.pk)
        self.asset.refresh_from_db()
        z = downloader.export_zip(self.asset, Path(tempfile.mkdtemp()) / "m.zip")
        downloader.delete_files(self.asset)
        self.assertEqual(downloader.import_zip(z), ["test-asset"])


class HardwareTests(TestCase):
    def test_detect(self):
        hw = hardware.detect()
        self.assertGreaterEqual(hw.cores, 1)
        self.assertIn(hw.tier, ("light", "medium", "strong"))
        self.assertIn(hardware.effective_device()[0], ("cpu", "cuda"))


class CatalogTests(TestCase):
    def test_catalog_entries_are_complete(self):
        from .catalog import load_catalog

        slugs = set()
        for m in load_catalog():
            self.assertNotIn(m["slug"], slugs)
            slugs.add(m["slug"])
            self.assertIn(m["kind"], ("stt", "tts", "g2p"))
            self.assertTrue(m["files"])
            for f in m["files"]:
                self.assertGreater(f["size"], 0)

    def test_admin_pages(self):
        from django.contrib.auth.models import User

        User.objects.create_superuser("admin", "a@a.a", "pass12345")
        self.client.login(username="admin", password="pass12345")
        for name in ("admin:core_modelasset_changelist", "admin:core_hardware", "admin:core_import"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        r = self.client.get(reverse("admin:core_siteconfig_changelist"))
        self.assertEqual(r.status_code, 302)
