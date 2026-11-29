"""تست‌های واحد — پروژهٔ زال"""

from django.test import TestCase
from django.urls import reverse

from .engines import ENGINES, list_engines, normalize_persian
from .models import Transcription


class NormalizePersianTests(TestCase):
    def test_arabic_letters_converted(self):
        self.assertEqual(normalize_persian("علي"), "علی")
        self.assertEqual(normalize_persian("كتاب"), "کتاب")

    def test_digits_converted_to_persian(self):
        self.assertEqual(normalize_persian("سال 1404"), "سال ۱۴۰۴")

    def test_space_before_punctuation_removed(self):
        self.assertEqual(normalize_persian("سلام ، دنیا"), "سلام، دنیا")

    def test_multiple_spaces_collapsed(self):
        self.assertEqual(normalize_persian("سلام    دنیا"), "سلام دنیا")

    def test_empty_input(self):
        self.assertEqual(normalize_persian(""), "")


class EngineRegistryTests(TestCase):
    def test_all_engines_registered(self):
        self.assertIn("whisper", ENGINES)
        self.assertIn("vosk", ENGINES)

    def test_list_engines_structure(self):
        for info in list_engines():
            self.assertIn("name", info)
            self.assertIn("title", info)
            self.assertIn("available", info)
            self.assertIn("install_hint", info)


class SpeechViewTests(TestCase):
    def test_speech_pages(self):
        self.assertEqual(self.client.get(reverse("speech:index")).status_code, 200)
        self.assertEqual(self.client.get(reverse("speech:history")).status_code, 200)

    def test_create_requires_text(self):
        r = self.client.post(reverse("speech:create"), {"text": "", "voice": "x"})
        self.assertEqual(r.status_code, 400)


class ViewTests(TestCase):
    def test_index_page(self):
        response = self.client.get(reverse("transcriber:index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "زال")

    def test_history_page(self):
        response = self.client.get(reverse("transcriber:history"))
        self.assertEqual(response.status_code, 200)

    def test_upload_requires_file(self):
        response = self.client.post(reverse("transcriber:upload"))
        self.assertEqual(response.status_code, 400)

    def test_upload_rejects_bad_extension(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        f = SimpleUploadedFile("evil.exe", b"xx")
        response = self.client.post(reverse("transcriber:upload"), {"audio_file": f})
        self.assertEqual(response.status_code, 400)

    def test_upload_rejects_unknown_model(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        f = SimpleUploadedFile("voice.mp3", b"xx")
        response = self.client.post(
            reverse("transcriber:upload"), {"audio_file": f, "model": "nope"}
        )
        self.assertEqual(response.status_code, 400)

    def test_upload_without_any_model_explains_what_to_do(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from core.models import ModelAsset

        ModelAsset.objects.update(status=ModelAsset.Status.MISSING)
        f = SimpleUploadedFile("voice.mp3", b"xx")
        response = self.client.post(reverse("transcriber:upload"), {"audio_file": f})
        self.assertEqual(response.status_code, 400)
        self.assertIn("پنل مدیریت", response.json()["error"])

    def test_status_endpoint(self):
        obj = Transcription.objects.create(original_name="a.mp3", engine="whisper")
        response = self.client.get(reverse("transcriber:status", args=[obj.pk]))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "pending")


class JalaliDateTests(TestCase):
    def test_gregorian_to_jalali_known_dates(self):
        from .templatetags.zaal_tags import gregorian_to_jalali

        self.assertEqual(gregorian_to_jalali(2026, 3, 21), (1405, 1, 1))   # نوروز
        self.assertEqual(gregorian_to_jalali(2026, 8, 13), (1405, 5, 22))
        self.assertEqual(gregorian_to_jalali(1979, 2, 11), (1357, 11, 22))

    def test_jdate_filter_persian_output(self):
        import datetime

        from .templatetags.zaal_tags import jdate

        d = datetime.datetime(2026, 3, 21, 14, 30)
        out = jdate(d)
        self.assertIn("فروردین", out)
        self.assertIn("۱۴۰۵", out)
        self.assertNotRegex(out, r"[0-9]")  # هیچ رقم انگلیسی نباید باشد

    def test_fa_num(self):
        from .templatetags.zaal_tags import fa_num

        self.assertEqual(fa_num(1404), "۱۴۰۴")
        self.assertEqual(fa_num("12:30"), "۱۲:۳۰")


class ModelTests(TestCase):
    def test_duration_display(self):
        obj = Transcription(original_name="a.mp3", duration=75)
        self.assertEqual(obj.duration_display, "01:15")
        obj.duration = 3700
        self.assertEqual(obj.duration_display, "01:01:40")

    def test_word_count(self):
        obj = Transcription(original_name="a.mp3", text="سلام دنیای زیبا")
        self.assertEqual(obj.word_count, 3)
