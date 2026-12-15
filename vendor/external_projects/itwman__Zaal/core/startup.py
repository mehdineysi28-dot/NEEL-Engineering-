"""
کارهای شروع سرور — پروژهٔ زال

اگر سرور وسط یک پردازش بسته شود، رکوردهای «در حال پردازش» برای همیشه در همان
وضعیت می‌مانند. هنگام بالا آمدن *سرور* (نه هر دستور مدیریتی دیگری مثل shell یا
zaal_models که ممکن است هم‌زمان با سرور اجرا شود) آن‌ها را «خطا» می‌کنیم.
"""

import os
import sys
import warnings


def is_server_process() -> bool:
    argv = " ".join(sys.argv).lower()
    if "runserver" in argv:
        # در runserver با reloader، فقط پردازهٔ فرزند (RUN_MAIN) سرور واقعی است
        return os.environ.get("RUN_MAIN") == "true" or "--noreload" in argv
    return os.environ.get("ZAAL_SERVER") == "1"


def mark_interrupted_jobs():
    from speech.models import SpeechJob
    from transcriber.models import Transcription

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        try:
            Transcription.objects.filter(
                status__in=[Transcription.Status.PENDING, Transcription.Status.PROCESSING]
            ).update(status=Transcription.Status.FAILED,
                     error_message="سرور هنگام پردازش این فایل متوقف شد. لطفاً فایل را دوباره آپلود کنید.")
            SpeechJob.objects.filter(
                status__in=[SpeechJob.Status.PENDING, SpeechJob.Status.PROCESSING]
            ).update(status=SpeechJob.Status.FAILED,
                     error_message="سرور هنگام ساخت این صدا متوقف شد. دوباره امتحان کنید.")
        except Exception:  # noqa: BLE001
            pass   # قبل از migrate جدول‌ها وجود ندارند
