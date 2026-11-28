# گزارش ثبت کارهای سخت‌سازی NEEL Bridge — 2026-11-28

## محل ذخیره
- مخزن: `mehdineysi28-dot/NEEL-Engineering-`
- شاخه: `hardening/bridge-security-v0.1`
- شاخه مبنا: `feature/neel-core-v0.1`
- Pull Request: [#3 — Harden NEEL Bridge nonce isolation](https://github.com/mehdineysi28-dot/NEEL-Engineering-/pull/3)
- وضعیت PR هنگام ثبت این گزارش: باز، Draft، ادغام‌نشده.
- این گزارش بخشی از مخزن است و برای ثبت ادامه کار در جلسات بعدی نگهداری می‌شود.

## تغییرات کد ثبت‌شده

### `src/neel_core/bridge.py`
- جداسازی nonce بر اساس هویت کلاینت احراز‌شده.
- جداسازی کلیدهای idempotency/request در محدوده کلاینت.
- عدم افشای متن خام استثناها در پاسخ HTTP؛ استفاده از کد خطای عمومی و `error_id`.
- ثبت نوع استثنا و شناسه خطا به‌جای متن خام آن در رویداد شکست Bridge.
- بررسی تعداد ردیف‌های تغییر یافته هنگام تکمیل درخواست؛ رد تکمیل رکوردی که pending نیست.
- اضافه شدن lease پیش‌فرض ۳۰۰ ثانیه برای درخواست‌های pending و امکان بازیابی claimهای منقضی‌شده پس از crash احتمالی.
- محدودیت فعلی: بازیابی lease برای عملیات کوتاه فعلی است. پیش از ارائه عملیات طولانی یا دارای اثر جانبی باید fencing token/heartbeat و جلوگیری از اجرای تکراری اضافه شود.

### `src/neel_core/engine.py`
- حذف متن خام exception از audit event شکست task؛ ثبت نوع exception به‌جای جزئیات احتمالی حساس.

### `tests/test_bridge.py`
آزمون‌های جدید/به‌روزشده:
- nonce یکسان برای دو کلاینت مستقل پذیرفته شود.
- nonce تکراری برای درخواست‌های هم‌زمان یک کلاینت فقط یک بار پذیرفته شود.
- متن خطای داخلی در پاسخ و audit log افشا نشود.
- درخواست pending پس از پایان lease قابل بازیابی باشد و پس از تکمیل replay نتیجه ذخیره‌شده را برگرداند.
- تکمیل درخواست ناموجود یا غیر pending با `BridgeConflict` رد شود.
- انتظارهای تست ورودی نامعتبر با کد عمومی `invalid_request` هم‌راستا شدند.

### `.github/workflows/tests.yml`
- اجرای CI برای push روی شاخه‌های hardening فعال شد.
- اجرای PR به شاخه‌های feature نیز فعال شد.

### مستندات
- `docs/BRIDGE_PROTOCOL.md`: مستندسازی احراز هویت، endpointها، nonce/idempotency، lease، خطاهای عمومی و محدودیت‌های امنیتی.
- `docs/BRIDGE_DEPLOYMENT.md`: مستندسازی WSGI، متغیرهای محیطی، TLS، reverse proxy، محدودیت‌های استقرار و هشدارهای عملیاتی.
- `docs/DEVELOPMENT_STATUS.md`: به‌روزرسانی وضعیت قابلیت‌ها، نتایج تست و کارهای باز.

## تأیید تست
- GitHub Actions run: [46142207841](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46142207841)
- commit کد آزموده‌شده: `36b58cc7004144d11432dce359851bb3ce6afa43`
- نتیجه: **۴۰ آزمون موفق**؛ خروجی runner شامل `Ran 40 tests` و `OK` است.
- دو commit مستنداتی پس از commit کد آزموده‌شده ثبت شدند؛ تغییری در کد اجرایی نداشتند.
- این نتیجه تست واحد/یکپارچگی است و جایگزین تست بار، تست چند worker، تست crash/restart واقعی یا ممیزی مستقل نیست.

## وضعیت Pull Request
- PR شماره ۳ هنوز Draft و ادغام‌نشده است.
- مقایسه شاخه‌ها هنگام آخرین بررسی: شاخه hardening نسبت به `feature/neel-core-v0.1` جلوتر و بدون عقب‌ماندگی بود.
- هیچ تغییری در شاخه مبنا یا main انجام نشده است.
- تا تکمیل بررسی‌های باقی‌مانده، PR نباید merge یا Bridge نباید روی اینترنت عمومی منتشر شود.

## کارهای بعدی به ترتیب
1. ممیزی `WorkspaceGuard` و مسیرهای فایل، به‌ویژه TOCTOU و symlink race؛ بررسی APIهای descriptor-based و ایزوله‌سازی سطح سیستم‌عامل.
2. افزودن تست‌های concurrency واقعی، چند worker و restart/crash برای SQLite store و Bridge.
3. بررسی کامل محدودیت اندازه و headerها، rate limiting و timeoutها در reverse proxy.
4. بررسی least privilege و pin کردن GitHub Actions به commit SHA و ممیزی وابستگی‌ها.
5. تکمیل مدیریت/چرخش secretها و بررسی مسیر تأیید مالک.
6. اجرای استقرار آزمایشی کنترل‌شده و آزمون round-trip واقعی از یک کلاینت مجاز.
7. بازبینی نهایی و سپس تصمیم‌گیری درباره خارج کردن PR از Draft و ادغام.

## قواعد ثبت وضعیت
برای هر قابلیت، وضعیت‌های «طراحی‌شده»، «کدنویسی‌شده»، «تست‌شده»، «منتقل‌شده» و «عملیاتی» جداگانه ثبت شوند. موفقیت تست خودکار به معنی استقرار عملیاتی یا تأیید امنیت کامل نیست.
