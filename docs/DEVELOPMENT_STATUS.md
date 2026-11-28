# وضعیت توسعه دستیار مهندسی | نیل

## وضعیت این شاخه
- شاخه: `hardening/bridge-security-v0.1`
- شاخه مبنا: `feature/neel-core-v0.1`
- Pull Request: [#3 — Harden NEEL Bridge nonce isolation](https://github.com/mehdineysi28-dot/NEEL-Engineering-/pull/3)
- وضعیت PR: باز و Draft؛ هنوز merge نشده است.
- آخرین اجرای تأییدشده GitHub Actions: ۴۰ آزمون موفق در commit فعلی شاخه؛ تست‌ها با `unittest discover` اجرا شده‌اند.

## قابلیت‌های پیاده‌سازی‌شده
- مدل وظیفه، طبقه‌بندی ریسک، ثبت رویداد JSONL و موتور اجرای محدود
- تأیید مالک با HMAC-SHA256، انقضا و مصرف اتمیک nonce برای جلوگیری از replay هم‌زمان
- محافظ مسیر workspace با API descriptor-based به نام `open_file()` با `dir_fd` و `O_NOFOLLOW` برای رد symlink در همه اجزای مسیر، و `ensure_parent()` برای ایجاد پوشه والد با descriptor. API روی پلتفرم فاقد قابلیت‌های لازم fail-closed است. ثبت audit اکنون در حالت factory از همین محافظ استفاده می‌کند و تست رد symlink برای فایل audit اضافه شده؛ سایر مسیرهای فایل‌محور و SQLite هنوز به این API منتقل نشده‌اند و race-test واقعی/OS sandbox باقی است.
- NEEL Bridge به‌صورت WSGI MVP:
  - احراز هویت HMAC-SHA256 با پنجره زمانی ۶۰ ثانیه و امضای وابسته به شناسه کلاینت
  - سقف اندازه بدنه ۶۴ کیلوبایت
  - nonce و idempotency store مبتنی بر SQLite و scoped per client
  - جلوگیری از اجرای مجدد درخواست تکمیل‌شده
  - بازیابی claimهای pending پس از انقضای lease پیش‌فرض ۳۰۰ ثانیه
  - بررسی rowcount هنگام تکمیل درخواست و رد وضعیت نامعتبر
  - حذف متن خام exception از پاسخ Bridge و ثبت نوع خطا/شناسه رخداد به‌جای جزئیات حساس
  - endpoint سلامت، task و برنامه‌ریزی تخصصی
  - عملیات task محدود به محاسبه ساده و شمارش متن؛ بدون shell یا اجرای کد دلخواه
  - رد ورودی‌های عددی غیرمتناهی و فیلدهای ناشناخته
  - پاسخ HTTP ناموفق برای taskهای شکست‌خورده
- factory ساخت برنامه از متغیرهای محیطی و نقطه ورود WSGI برای Gunicorn
- راهنمای پروتکل و استقرار با الزام TLS، شبکه خصوصی، rate limiting در proxy و محدودیت‌های lease
- موتور ارجاع تخصصی قواعد‌محور به شش نقش؛ درخواست مبهم سؤال روشن‌کننده می‌گیرد و درخواست چندتخصصی به گام‌های وابسته تقسیم می‌شود.

## نتایج تست
- GitHub Actions در commit `36b58cc7004144d11432dce359851bb3ce6afa43`: **۴۰ آزمون موفق**.
- آخرین GitHub Actions در commit `1ad053ab8372ae7842d7ec95f18e1bbd0c040278`: **۵۶ آزمون موفق**؛ شامل رد کلیدهای تکراری JSON، رد NaN/Infinity در parser و آزمون‌های ثبت audit محافظت‌شده. [گزارش اجرا](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46150562514).
- آزمون‌ها شامل هسته، تأیید مالک، Bridge، nonce و idempotency، جداسازی کلاینت‌ها، خطای redaction، بازیابی pending، تکمیل درخواست و مسیریابی متخصص‌ها هستند.
- این نتیجه تست واحد/یکپارچگی است؛ تست بار، تست استقرار واقعی و ممیزی مستقل محسوب نمی‌شود.

## محدودیت‌ها و کارهای باز
- Bridge هنوز روی سرور یا دستگاه مالک نصب و اجرا نشده؛ اتصال واقعی ChatGPT به آن برقرار نیست.
- استقرار production، TLS، reverse proxy، secret manager، پایش و backup/restore هنوز انجام نشده‌اند.
- بازیابی lease برای عملیات کوتاه فعلی طراحی شده است. پیش از افزودن عملیات طولانی یا دارای اثر جانبی باید fencing token/heartbeat و جلوگیری از اجرای تکراری تقویت شود.
- تست چند worker، تست بار و تست crash/restart واقعی هنوز انجام نشده‌اند.
- API descriptor-based اولیه به WorkspaceGuard اضافه شده، اما باید همه مسیرهای فایل‌محور حساس به آن منتقل شوند و race-test واقعی، بررسی پلتفرم‌ها و ایزوله‌سازی OS تکمیل شود؛ تا آن زمان اجرای عملیات filesystem پرخطر در محیط غیرقابل اعتماد مجاز نیست.
- rate limiting و محدودیت headerها باید در reverse proxy اعمال و تست شوند.
- workflow اصلی GitHub Actions با `contents: read`، timeout، concurrency و pin کردن checkout/setup-python به commit SHA سخت‌سازی شده است؛ این تغییر نیازمند بازبینی دوره‌ای نسخه actionها و اجرای CI است.
- مدیریت/چرخش کلیدها و اتصال تأیید مالک از UI/کانال احراز هویت‌شده به Bridge کامل نشده است.
- sandbox اجرای کد، صف پایدار، احراز هویت کاربران، رابط فارسی/صوتی و ماژول‌های مهندسی عمران هنوز تکمیل نشده‌اند.

## هشدار امنیتی
این شاخه یک MVP توسعه‌ای است، نه سرویس آماده انتشار عمومی. آن را بدون TLS، محدودسازی شبکه، secret management، پایش، تست concurrency/recovery و بازبینی امنیتی مستقل روی اینترنت منتشر نکنید. Bridge هیچ shell یا اجرای کد دلخواهی ارائه نمی‌دهد.

## موتور ارجاع تخصصی (مرحله برنامه‌ریزی)
- ماژول `neel_core.orchestrator` برای مسیریابی قواعد‌محور درخواست‌ها به شش نقش تخصصی اضافه شده است.
- درخواست‌های چندتخصصی به گام‌های مرتب و وابستگی‌های روشن تبدیل می‌شوند.
- درخواست مبهم به‌جای ارجاع حدسی، سؤال روشن‌کننده دریافت می‌کند.
- این موتور فعلاً فقط برنامه می‌سازد؛ هیچ عامل تخصصی را اجرا نمی‌کند و `execution_ready=false` باقی می‌ماند.


## ادامه سخت‌سازی در 2026-11-28
- `JsonlAuditLog` اکنون حالت اختیاری `WorkspaceGuard` دارد؛ در این حالت فایل لاگ با descriptor امن و مجوز `0600` باز می‌شود و symlink نهایی رد می‌شود.
- `build_bridge_from_environment()` از WorkspaceGuard برای پوشه state استفاده می‌کند و audit log را از مسیر نسبی داخل همان workspace می‌سازد.
- تست‌های جدید: ثبت audit داخل workspace، رد symlink فایل audit، و رد مسیر audit خارج از workspace.
- Workflow اصلی: دسترسی `contents: read`، timeout و concurrency محدود؛ actionهای checkout و setup-python به SHA ثابت pin شدند.
- اجرای CI برای commitهای این مرحله در حال انجام/نیازمند نتیجه نهایی است؛ تا زمان مشاهده conclusion نهایی، موفقیت این تغییرات ادعا نمی‌شود.
- محدودیت باقیمانده: مسیر SQLite در BridgeStore هنوز از API descriptor-based استفاده نمی‌کند؛ سایر مسیرهای فایل‌محور نیز باید بررسی شوند.


## نتیجه نهایی دور فعلی CI
- Commit: `1ad053ab8372ae7842d7ec95f18e1bbd0c040278`
- GitHub Actions run: `46150562514`
- نتیجه: **success — 56 tests passed**.
- در همین دور، یک شکست CI به‌علت انتظار قدیمی تست NaN (انتظار `invalid_request` به‌جای `invalid_json`) مشاهده شد؛ تست با رفتار صحیح parser سخت‌گیر اصلاح شد و اجرای بعدی ۵۶ تست را با موفقیت گذراند.
