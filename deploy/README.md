# استقرار آزمایشی یکپارچه NEEL v0.1

این بسته برای یک میزبان Linux با Docker Compose و یک دامنه عمومی طراحی شده است. این فایل‌ها فقط الگوی استقرار هستند؛ سرویس هنوز روی هیچ میزبانی نصب نشده است.

## پیش‌نیازها
- دامنه‌ای که رکوردهای A/AAAA آن به سرور اشاره کنند.
- باز بودن پورت‌های 80 و 443 در firewall.
- Docker Engine و Docker Compose plugin.
- انتخاب provider سازگار با API و بودجه مصرف مشخص.
- امکان نگهداری secretها و volumeهای پایدار روی میزبان.

## راه‌اندازی
1. از دامنه و DNS مطمئن شو؛ سپس `.env.example` را به `.env` کپی کن.
2. مقدار `NEEL_DOMAIN` و `NEEL_PUBLIC_ORIGIN` را با دامنه واقعی جایگزین کن.
3. کلیدهای مستقل و تصادفی Bridge و Approval تولید کن؛ placeholderها را استفاده نکن.
4. رمز مالک را با دستور زیر به PBKDF2 verifier تبدیل کن و فقط verifier را در `.env` قرار بده:
   ```bash
   python -c 'from getpass import getpass; from neel_core.chat_api import hash_password; print(hash_password(getpass("New password: ")))'
   ```
5. endpoint، API key و نام مدل معتبر را از provider انتخابی تنظیم کن؛ کلید فقط در `.env` روی سرور بماند.
6. اجرا:
   ```bash
   docker compose up --build -d
   docker compose ps
   docker compose logs -f neel caddy
   ```
7. پس از صدور گواهی TLS توسط Caddy، دامنه را در Android Chrome باز و PWA را نصب کن.

## مرزهای شبکه
- پورت برنامه NEEL در Compose منتشر نشده است؛ فقط Caddy پورت‌های 80/443 را منتشر می‌کند.
- مسیرهای `/v1/*` و `/health` از اینترنت عمومی 404 می‌گیرند؛ Bridge فقط داخل شبکه Docker قابل دسترسی است.
- فقط `/api/*` به Chat API عبور داده می‌شود.
- برنامه به شبکه خروجی نیاز دارد تا به provider HTTPS متصل شود؛ هیچ port mapping مستقیمی برای backend وجود ندارد.
- firewall سرور را به 80/443 محدود کن و SSH را جداگانه با کلید و allowlist مدیریت کن.

## حفاظت داده
- volume `neel_state` شامل مکالمات، فایل‌های قرنطینه‌شده، SQLite و audit است؛ آن را حذف نکن.
- برای volumeها backup رمزگذاری‌شده و آزمون restore برنامه‌ریزی کن. ماژول `neel_core.backup` از SQLite online backup، manifest با SHA-256 و رمزگذاری age پشتیبانی می‌کند؛ راهنمای کامل در `docs/DEPLOYMENT_RELEASE_RUNBOOK.md` بخش ۴ است.
- بازیابی فقط به یک پوشه staging خالی انجام می‌شود؛ این ابزار هیچ‌وقت volume زنده را بازنویسی نمی‌کند. پس از restore drill موفق، اپراتور باید با توقف سرویس‌ها و حفظ نسخه قبلی، داده را به‌صورت کنترل‌شده برگرداند.
- `.env`، کلید خصوصی age، backupها و logهای حساس را در مخزن یا پوشه عمومی قرار نده. کلید خصوصی بازیابی باید آفلاین و جدا از مقصد backup نگهداری شود.
- فایل‌های آپلودی در وضعیت قرنطینه می‌مانند و هنوز اسکن/تحلیل نمی‌شوند.
- برای بازیابی، rollback و rotation secretها runbook مستقل تهیه کن.

## محدودیت‌ها
- این یک الگوی استقرار اولیه است؛ پیش از داده واقعی، باید روی میزبان واقعی آزمون نفوذ، backup/restore، محدودیت منابع و مانیتورینگ انجام شود.
- اجرای Python در Sandbox به‌صورت پیش‌فرض خاموش است. `NEEL_ENABLE_SANDBOX_PYTHON=0` و `NEEL_REQUIRE_BUBBLEWRAP=0` را حفظ کن تا زمانی که تست‌های واقعی containment روی میزبان انجام شوند.
- پس از تأیید میزبان، فقط با تنظیم هر دو متغیر روی `1`، Worker پیش از شروع صف `BubblewrapSandbox.verify_runtime()` را اجرا می‌کند؛ اگر namespace واقعی ساخته نشود، Worker بالا نمی‌آید و هیچ fallback ناایمنی ندارد.
- این preflight فقط قابلیت اجرای Bubblewrap را می‌سنجد؛ جایگزین آزمون کامل containment، seccomp/cgroups، بررسی مستقل امنیتی یا تأیید عملیاتی نیست.
- Chat API تک‌مالک است و MFA/بازیابی حساب ندارد.
- اتصال واقعی provider فقط پس از تنظیم credential و کنترل هزینه فعال می‌شود.
- این بسته جایگزین بازبینی مستقل امنیتی نیست.
