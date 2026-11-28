# وضعیت توسعه دستیار مهندسی | نیل

## وضعیت این شاخه
- شاخه: `hardening/bridge-security-v0.1`
- شاخه مبنا: `feature/neel-core-v0.1`
- Pull Request: [#3 — Harden NEEL Bridge nonce isolation](https://github.com/mehdineysi28-dot/NEEL-Engineering-/pull/3)
- وضعیت PR: باز و Draft؛ هنوز merge نشده است.
- آخرین اجرای تأییدشده GitHub Actions: **۶۰ آزمون موفق** در commit `ce52a8a240e02d595f1352283c2e436e944760fe`؛ تست‌ها با `unittest discover` اجرا شده‌اند.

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
- GitHub Actions در commit `1ad053ab8372ae7842d7ec95f18e1bbd0c040278`: **۵۶ آزمون موفق**؛ شامل رد کلیدهای تکراری JSON و NaN/Infinity.
- آخرین GitHub Actions در commit `ce52a8a240e02d595f1352283c2e436e944760fe`: **۶۰ آزمون موفق**؛ شامل آزمون محل پایگاه داده در Workspace محافظت‌شده، رد مسیر خارج از Workspace، رد Symlink و بازیابی نتیجه پس از بازگشایی SQLite. [گزارش اجرا](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46150803941).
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


## سخت‌سازی پایگاه داده SQLite — 2026-11-28
- `BridgeStore` اکنون اتصال‌های SQLite را در تمام مسیرهای claim/complete با `contextlib.closing` می‌بندد؛ context manager خود sqlite3 به‌تنهایی اتصال را نمی‌بست.
- حالت WorkspaceGuard: مسیر DB باید نسبی یا داخل workspace باشد؛ فایل DB با `O_NOFOLLOW` از طریق WorkspaceGuard ایجاد/باز و مجوز فایل روی `0600` تنظیم می‌شود.
- `WorkspaceGuard` ریشه workspace را با مجوز `0700` محدود می‌کند تا فایل‌های SQLite و sidecarهای WAL/SHM در پوشه خصوصی قرار گیرند.
- factory برنامه اکنون SQLite را داخل همان state workspace می‌سازد و متغیر `NEEL_BRIDGE_DB` دیگر مسیر خارج از workspace را نمی‌تواند تحمیل کند.
- چهار تست جدید برای مجوز فایل و پوشه، مسیر خارج از workspace، symlink و دوام claim/completion پس از بازگشایی Store افزوده شد.
- CI روی commit `ce52a8a240e02d595f1352283c2e436e944760fe`: **۶۰ تست موفق**.
- محدودیت مهم: SQLite همچنان فایل را از طریق pathname خودش باز می‌کند و sidecarهای WAL/SHM را مدیریت می‌کند؛ خصوصی‌سازی directory مرز دفاعی را بهتر می‌کند اما جایگزین بررسی SQLite VFS یا sandbox سیستم‌عامل نیست. تست multi-process، crash/restart واقعی، backup/restore و رقابت فایل‌سیستم هنوز لازم‌اند.


## هسته صف وظایف و Worker — 2026-11-28
- ماژول جدید `neel_core.worker_queue.PersistentTaskQueue` بر پایه همان SQLite محافظت‌شده Bridge اضافه شد.
- enqueue پایدار و idempotent است: شناسه تکراری با payload یکسان همان وظیفه را برمی‌گرداند؛ payload متفاوت با همان شناسه رد می‌شود.
- claim با تراکنش `BEGIN IMMEDIATE` انجام می‌شود تا چند Worker نتوانند یک وظیفه را هم‌زمان تصاحب کنند.
- Lease دارای زمان انقضا و fencing token افزایشی است؛ تصاحب مجدد پس از انقضا token را افزایش می‌دهد.
- heartbeat، complete و fail فقط برای Worker مالک با fencing token فعلی و Lease معتبر پذیرفته می‌شوند.
- retry محدود است؛ وظیفه پس از عبور از max_attempts به failed می‌رود، از جمله Lease منقضی‌شده در آخرین تلاش.
- صف بعد از بازگشایی Store از همان پایگاه داده بازیابی می‌شود.
- API عمومی `PersistentTaskQueue` و `QueueConflict` از پکیج صادر شده است.
- این پیاده‌سازی تحویل at-least-once می‌دهد، نه exactly-once. عملیات جانبی Worker باید idempotent باشد و سامانه مقصد برای جلوگیری از اثر Worker قدیمی، fencing token را بررسی کند.
- هنوز Worker loop اجرایی، heartbeat زمان‌بندی‌شده، sandbox، چندپردازشی واقعی و اتصال صف به Bridge endpoint ساخته نشده‌اند.
- تست‌های جدید در `tests/test_worker_queue.py`: enqueue/idempotency، رقابت claim، fencing، heartbeat، retry limit، بازیابی Lease و دوام پس از بازگشایی DB.


## نتیجه CI صف Worker — 2026-11-28
- Commit نهایی این دور: `14a8d00244bb67083d611cc97b0a3bfafb3be589`.
- GitHub Actions run `46151066796`: **success — 70 tests passed**.
- آزمون‌ها شامل claim هم‌زمان هشت Worker، fencing token پس از انقضای Lease، رد heartbeat/complete از Worker قدیمی، heartbeat معتبر، محدودیت retry و بازیابی صف پس از بازگشایی SQLite هستند.
- این نتیجه، تست خودکار CI است و هنوز جایگزین تست چندپردازشی واقعی، crash injection یا تست اثرات جانبی خارجی نیست.


## اجرای واقعی Worker — 2026-11-28
- ماژول `neel_core.worker_runtime.WorkerRuntime` اضافه شد؛ Worker یک وظیفه را از صف claim می‌کند و آن را فقط به handler ثبت‌شده در allowlist می‌سپارد.
- payload باید envelope دقیق `operation` و `payload` داشته باشد؛ نام عملیات از ورودی کاربر به import یا اجرای پویا تبدیل نمی‌شود.
- handler فقط می‌تواند نتیجه از نوع object برگرداند؛ خطاهای داخلی به کد عمومی `handler_failed` تبدیل می‌شوند و متن exception به خروجی Worker نشت نمی‌کند.
- عملیات ثبت‌نشده با `unsupported_operation` به‌صورت غیرقابل retry شکست می‌خورد.
- `run_forever(stop_event)` برای polling و توقف کنترل‌شده بین وظایف اضافه شد؛ وظیفه جاری اجازه تکمیل دارد.
- `WorkerContext` شامل task_id، worker_id، fencing_token، attempt و lease_until است و API عمومی پکیج آن را export می‌کند.
- تست چندپردازه‌ای واقعی با ۶ process مستقل و SQLite مشترک اضافه شد؛ فقط یک process موفق به claim یک وظیفه می‌شود.
- تست‌های runtime: اجرای handler مجاز، رد عملیات ثبت‌نشده، sanitization خطا، envelope نامعتبر، نتیجه نامعتبر، صف خالی، اعتبارسنجی تنظیمات و رقابت چندپردازه‌ای.
- GitHub Actions run `46151382326` روی commit `14780c5eb6793af0913542dd22c9b405865acdf2`: **success — 78 tests passed**.
- محدودیت مهم: Worker Runtime فعلاً synchronous و مناسب handlerهای کوتاه و قابل محدودسازی است؛ heartbeat زمان اجرا، cancellation داخل handler، process supervisor، sandbox سیستم‌عامل، محدودیت CPU/RAM و مدیریت kill/restart هنوز پیاده‌سازی نشده‌اند. Worker نباید برای کد یا عملیات غیرقابل اعتماد استفاده شود.


## Process Supervisor — 2026-11-28
- ماژول `neel_core.process_supervisor.ProcessSupervisor` برای راه‌اندازی pool ثابت Workerها با روش multiprocessing `spawn` اضافه شد.
- هر Worker در فرایند مستقل اجرا می‌شود و از همان WorkspaceGuard و SQLite صف وظایف استفاده می‌کند.
- Supervisor مرگ process را تشخیص می‌دهد، restart را با backoff زمان‌بندی می‌کند و تعداد restartها را در پنجره زمانی محدود می‌سازد؛ پس از عبور از بودجه، slot را exhausted علامت می‌زند.
- توقف graceful ابتدا stop event را فعال و به Workerها فرصت خروج می‌دهد؛ پس از timeout، terminate و در صورت نیاز kill انجام می‌شود.
- handlerها باید در محیط spawn قابل pickle/import باشند؛ ورودی handler از payload به import پویا یا shell تبدیل نمی‌شود.
- یک خطای تست اولیه نشان داد سیاست backoff باید مقدار صفر را هم برای restart فوری پشتیبانی کند؛ اعتبارسنجی اصلاح شد و اجرای نهایی CI موفق شد.
- تست‌های جدید: start/stop واقعی process، زمان‌بندی restart/backoff، محدودیت تعداد restart و اعتبارسنجی تنظیمات.
- GitHub Actions run `46151727011` روی commit `c488c21dd5eac900fc8a1cfc86a18f7dba59d23e`: **success — 82 tests passed**.
- این Supervisor یک process lifecycle manager است، نه sandbox امنیتی. هنوز محدودیت CPU/RAM، جداسازی کاربر سیستم‌عامل، network isolation، heartbeat درون handler، cancellation cooperative، health check معنایی و تست crash-injection/بازیابی اثرات جانبی لازم است.


## Execution Sandbox — 2026-11-28
- ماژول opt-in به نام `neel_core.sandbox.BubblewrapSandbox` و سیاست immutable به نام `SandboxPolicy` اضافه شد.
- اجرا فقط برای executableهای صریحاً allowlistشده و واقع در `/usr` پذیرفته می‌شود؛ هیچ shell یا import پویا از payload ساخته نمی‌شود.
- اگر Linux، bubblewrap یا prlimit در دسترس نباشد، اجرا fail-closed متوقف می‌شود و fallback بدون sandbox وجود ندارد.
- فرمان از namespaceهای جداشده با `--unshare-all` استفاده می‌کند؛ root namespace از tmpfs تازه ساخته می‌شود و فقط مسیرهای runtime منتخب مانند `/usr` و libraryهای سیستم read-only mount می‌شوند.
- هر اجرا یک پوشه موقت اختصاصی داخل `.sandbox-work` می‌گیرد؛ فقط همان پوشه به `/workspace` bind و writable می‌شود. کل workspace اصلی، فایل‌های state، SQLite و audit log به sandbox bind نمی‌شوند.
- محدودیت‌های اولیه شامل timeout، RLIMIT_AS، CPU time، file size، تعداد process و open files است؛ stdout/stderr به فایل موقت هدایت و اندازه خروجی محدود می‌شود.
- تست‌ها شامل fail-closed نبودن ابزارها، رد executable خارج از allowlist، بررسی command namespace/mount، اعتبارسنجی ورودی و env، محدودیت خروجی و timeout هستند.
- در CI یک شکست به‌علت fixture تستی قدیمی (executable آزمایشی خارج از `/usr`) شناسایی شد؛ fixture به `/usr/bin/true` تغییر کرد. اجرای نهایی GitHub Actions run `46152184578` روی commit `40e6abd118a914461dd1318f3b58c75894c08ce4`: **success — 89 tests passed**.
- این نتیجه، تست واحد و ساخت command است؛ هنوز اجرای واقعی bubblewrap روی runner و target deployment، بررسی user namespaces، syscall/seccomp policy، cgroup CPU/RAM/PID quotas، و آزمون نفوذ مستقل انجام نشده است.
- تا تکمیل تست‌های سیستم‌عامل و سخت‌سازی بیشتر، Sandbox فقط برای executableهای trusted و allowlistشده در نظر گرفته شود؛ اجرای کد ناشناخته/دلخواه کاربر یا ابزارهای مهندسی حساس مجاز نیست.


## Sandbox integration validation — 2026-11-28
- CI اکنون bubblewrap و util-linux را نصب می‌کند و یک تست integration واقعی را فعال می‌سازد؛ تست تلاش می‌کند یک executable مجاز را داخل namespace اجرا کند و بررسی کند فایل خارج از workspace میزبان از داخل sandbox قابل مشاهده نباشد.
- اولین اجرای واقعی روی GitHub-hosted runner شکست خورد: `bwrap: Creating new namespace failed: Resource temporarily unavailable`. بررسی نشان داد runner ایجاد user namespace غیرممتاز را مسدود می‌کند؛ این شکست، محدودیت محیط میزبان است و نباید به‌عنوان موفقیت sandbox تفسیر شود.
- تست integration اصلاح شد تا فقط در صورت همین خطای مشخصِ نبود قابلیت namespace، به‌صورت صریح skip شود؛ هر خطای اجرایی دیگر همچنان باعث شکست CI می‌شود.
- آخرین CI run `46152488682` روی commit `5bb1314f6523e38b37002730c0e0d36f4a549532`: **success — 90 tests, 1 skipped**.
- نتیجه دقیق: 89 تست واحد/سیاستی اجرا و موفق شدند؛ تست integration واقعی به علت محدودیت user namespace در runner اجرا نشد. بنابراین اجرای واقعی Bubblewrap و جداسازی filesystem هنوز روی میزبان هدف تأیید نشده است.
- شرط استقرار: روی میزبان لینوکسی اختصاصی که user namespace را پشتیبانی می‌کند، تست integration باید بدون skip اجرا و موفق شود. اگر میزبان این قابلیت را ندارد، اجرای sandbox باید fail-closed باقی بماند؛ هیچ fallback بدون جداسازی مجاز نیست.

 
## ادامه توسعه یکپارچه — 2026-11-28 (Chat API / Provider)
 
### کدنویسی‌شده در شاخه `hardening/bridge-security-v0.1`
- `src/neel_core/providers.py`: adapter سروری API سازگار با OpenAI، HTTPS اجباری، اعتبارسنجی endpoint، timeout، سقف اندازه پاسخ/ورودی/خروجی و خطاهای sanitize‌شده.
- `src/neel_core/chat_api.py`: API تک‌مالک با PBKDF2-HMAC-SHA256، نشست تصادفی opaque با hash سمت سرور، کوکی `__Host-` با Secure/HttpOnly/SameSite=Strict، بررسی دقیق Origin، CSRF، strict JSON، محدودیت تلاش ورود، سهمیه چت در سطح مالک، مکالمه SQLite و مالکیت مکالمه.
- `tests/test_providers.py` و `tests/test_chat_api.py`: آزمون‌های adapter، ورود، CSRF، logout، محدودیت درخواست، جداسازی مکالمه و خطاهای provider.
- `docs/NEEL_MODEL_PROVIDER.md` و `docs/NEEL_CHAT_API.md`: مستندات پیکربندی و مرزهای امنیتی.
- API به‌عنوان single-owner MVP تعریف شده؛ multi-user، MFA، بازیابی حساب و فایل آپلود امن هنوز موجود نیست.
 
### کدنویسی‌شده در شاخه `feature/neel-core-v0.1`
- فرم ورود مالک، نشست same-origin، دریافت CSRF، ارسال مکالمه همراه conversation ID و خروج امن به PWA افزوده شد.
- CSRF token فقط در حافظه JavaScript نگهداری می‌شود؛ کوکی نشست HttpOnly است.
- پوسته آفلاین PWA به نسخه v9 ارتقا یافت.
- تاریخچه محلی دستگاه همچنان جدا از تاریخچه سمت سرور است.
 
### وضعیت تست و استقرار
- Commitهای جدید ثبت شده‌اند، اما GitHub Actions برای headهای اخیر هنوز run/status قابل مشاهده‌ای برنگردانده است؛ بنابراین آزمون‌های تازه را پاس‌شده اعلام نمی‌کنیم.
- Provider test از transport ساختگی استفاده می‌کند؛ اتصال واقعی به ارائه‌دهنده مدل و هزینه API هنوز پیکربندی نشده.
- Chat API هنوز روی میزبان نصب نشده؛ HTTPS واقعی و تست اندروید انجام نشده.
- فایل‌های PDF/تصویر هنوز فقط محلی‌اند؛ upload امن، quarantine/scanning و پردازش سمت سرور باقی است.
- Sandbox واقعی، seccomp/cgroups، reverse-proxy rate limiting، backup/restore، monitoring و ممیزی مستقل باز هستند.
 
### دروازه‌های بعدی
1. اجرای CI کامل و رفع تمام شکست‌ها؛ skip شدن Bubblewrap باید شفاف بماند.
2. بازبینی مستقل Chat API، session/CSRF، reverse proxy و provider configuration.
3. پیاده‌سازی File API امن با مالکیت فایل، quarantine و اسکن؛ هیچ فایل بدون رضایت صریح کاربر به provider ارسال نشود.
4. اتصال PWA به File API و تفکیک تاریخچه محلی/سروری.
5. استقرار آزمایشی فقط روی HTTPS و شبکه خصوصی؛ round-trip واقعی provider و Android acceptance.
6. اجرای Bubblewrap روی میزبان سازگار و تکمیل seccomp/cgroups.
 
**قاعده گزارش:** کدنویسی‌شده، تست‌شده، مستقرشده و عملیاتی چهار وضعیت مستقل‌اند. این بسته هنوز production-ready نیست و PRها Draft باقی می‌مانند.


## یکپارچه‌سازی PWA + Chat API + Bridge — 2026-11-28

### شاخه مرجع تجمیع
- `integration/neel-v0.1` از آخرین `feature/neel-core-v0.1` ساخته شد.
- کدهای Bridge، صف Worker، ProcessSupervisor، Sandbox، Provider Adapter و Chat API روی آن منتقل شدند.
- تداخل قبلی شاخه feature و hardening با ایجاد شاخه یکپارچه حل شد؛ مقایسه با main در زمان ثبت: ahead، بدون behind.
- PR مرجع تجمیع: #4، Draft و ادغام‌نشده.

### اتصال runtime
- `build_application_from_environment()` در `src/neel_core/app.py` یک WSGI router می‌سازد.
- مسیرهای `/api/v1/*` به Chat API احراز هویت‌شده هدایت می‌شوند.
- مسیرهای `/v1/*` و `/health` به Bridge خصوصی HMAC هدایت می‌شوند.
- `src/neel_core/wsgi.py` اکنون entry point برنامه یکپارچه است.
- پیکربندی Chat API و provider از متغیرهای محیطی سمت سرور خوانده می‌شود؛ هیچ secret در PWA قرار نمی‌گیرد.

### آخرین CI قابل تأیید
- GitHub Actions run: [46156125999](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46156125999)
- Python tests: موفق؛ `Ran 110 tests`, `OK (skipped=1)`.
- PWA static checks: موفق؛ `node --check mobile/pwa/app.js` و بررسی فایل‌های ضروری.
- تنها تست skip‌شده: اجرای واقعی Bubblewrap؛ runner اجازه user namespace بدون امتیاز نمی‌دهد. این skip به معنی اثبات isolation نیست.
- این CI تست provider با transport ساختگی دارد؛ اتصال واقعی provider، تست Android، HTTPS و استقرار هنوز انجام نشده‌اند.

### اصلاح امنیتی PWA
- Service Worker نسخه v10 مسیرهای `/api/*` و `/v1/*` را از cache خارج می‌کند تا پاسخ نشست/CSRF و API در cache آفلاین ذخیره نشوند.
- فرم ورود از same-origin API استفاده می‌کند؛ CSRF token فقط در حافظه runtime نگهداری می‌شود و session cookie از نوع HttpOnly است.

### کارهای باز
1. تست round-trip واقعی provider با credential مجاز و بودجه محدود.
2. تست Android/HTTPS و reverse proxy سخت‌سازی‌شده.
3. File API امن، قرنطینه/اسکن و مالکیت فایل؛ فایل‌ها تا رضایت کاربر نباید به provider ارسال شوند.
4. Bubblewrap روی میزبان سازگار، سپس seccomp و cgroups.
5. backup/restore، monitoring، secret rotation و ممیزی مستقل.
6. بازبینی و ادغام PR #4 فقط پس از تکمیل دروازه‌های انتشار.

**وضعیت در زمان ثبت این یادداشت قدیمی بود؛ برای آخرین وضعیت به بخش‌های پایین همین سند مراجعه کنید.**


## File API یکپارچه — 2026-11-28
- `src/neel_core/files.py`: ذخیره خصوصی خارج از web root، نام opaque، permission محدود، تشخیص نوع با magic bytes، کنترل hash هنگام دانلود، مالکیت فایل، حذف مالک‌محور و وضعیت قرنطینه.
- `POST/GET /api/v1/files` و `GET/DELETE /api/v1/files/{id}` به Chat API افزوده شدند؛ upload نیازمند session، Origin و CSRF معتبر است.
- سقف هر فایل ۲۰ MiB، حداکثر ۵۰ فایل و ۱۰۰ MiB فضای هر مالک؛ نرخ upload حداکثر ۵ تلاش در ۱۵ دقیقه برای مالک.
- PWA اکنون فقط با اقدام صریح کاربر فایل محلی را به سرور می‌فرستد؛ پاسخ سرور قرنطینه است و فایل خودکار به provider ارسال یا تحلیل نمی‌شود.
- Service Worker API routeها را cache نمی‌کند.
- CI run [46156657912](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46156657912): **122 tests passed, 1 skipped**؛ تست PWA static نیز موفق. تنها skip مربوط به اجرای واقعی Bubblewrap در runner ناسازگار با user namespace است.
- این پیاده‌سازی هنوز scanner/parser ایزوله ندارد؛ قرنطینه باید حفظ شود و فایل تا افزودن اسکن و پردازش ایمن به مدل داده نشود.


### آخرین آزمون سهمیه فایل — 2026-11-28
- CI run [46156825565](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46156825565): **122 tests — OK (1 skipped)** و PWA static checks موفق.
- آزمون جدید سقف ۵۰ فایل برای هر مالک و rate limit پنج تلاش بارگذاری در ۱۵ دقیقه را پوشش می‌دهد.


## الگوی استقرار Docker/Caddy — 2026-11-28
- `Dockerfile`: تصویر Python 3.12، اجرای غیر root، فایل‌سیستم فقط‌خواندنی در Compose و محدودیت منابع.
- `docker-compose.yml`: سرویس NEEL بدون port mapping عمومی، state volume پایدار، Caddy به‌عنوان تنها ورودی عمومی.
- `deploy/Caddyfile`: TLS خودکار، CSP و security headers، عبور فقط `/api/*` به Chat API و مسدودکردن عمومی `/v1/*` و `/health`.
- `.env.example` فقط placeholder دارد؛ `.env` و state در gitignore قرار گرفتند.
- CI به‌روزرسانی شد تا Compose config، ساخت image و اعتبارسنجی Caddyfile را بررسی کند.
- این بسته هنوز روی سرور واقعی اجرا نشده؛ DNS، firewall، secretهای واقعی، provider و backup/restore باید توسط مالک میزبان تنظیم شوند.


### اعتبارسنجی بسته استقرار — 2026-11-28
- CI run [46157124183](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46157124183) موفق شد:
  - Python: 122 تست، 1 skip محیطی.
  - PWA static checks: موفق.
  - Compose config: موفق.
  - Docker image build: موفق.
  - Caddyfile validation: موفق.
- این اعتبارسنجی پیکربندی و build است، نه استقرار واقعی یا تست عملیاتی روی دامنه عمومی.


### Hardening تکمیلی File API — 2026-11-28
- محدودیت تلاش بارگذاری اکنون با تراکنش `BEGIN IMMEDIATE` به‌صورت اتمیک اعمال می‌شود تا درخواست‌های هم‌زمان نتوانند سقف مالک را دور بزنند.
- هدر Content-Type چندبخشی قبل از ساخت MIME envelope از نظر نویسه‌های کنترلی و غیر ASCII رد می‌شود.
- آزمون رقابت هم‌زمان ۲۰ درخواست برای سقف پنج تلاش و آزمون تزریق CRLF اضافه شد.
- CI run [46157708362](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46157708362): **124 tests — OK (1 skipped)**؛ Python، PWA static checks، Compose، Docker build و Caddy validation همگی موفق.
- این آزمون‌ها کنترل‌های نرم‌افزاری را پوشش می‌دهند؛ اسکن بدافزار، parser ایزوله و بررسی امنیت مستقل همچنان انجام نشده‌اند.


### سخت‌سازی سهمیه چت — 2026-11-28
- سهمیه درخواست چت برای هر مالک با `BEGIN IMMEDIATE` و ثبت اتمیک اعمال می‌شود؛ ایجاد نشست اضافی یا رقابت درخواست‌ها نمی‌تواند از سقف عبور کند.
- سهمیه پس از اعتبارسنجی پیام و مالکیت مکالمه رزرو می‌شود.
- آزمون رقابت ۶۰ درخواست هم‌زمان برای سقف ۲۰ درخواست اضافه شد.
- CI run [46158520675](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46158520675): **125 tests — OK (1 skipped)**؛ سه job شامل تست Python، بررسی PWA و اعتبارسنجی Compose/Docker/Caddy موفق شدند.
- یک skip همچنان مربوط به محدودیت محیطی sandbox است؛ این CI به‌تنهایی استقرار واقعی یا ممیزی امنیت مستقل نیست.


## Specialist Agent Registry — 2026-11-28

### Implemented in integration/neel-v0.1
- Added `src/neel_core/agent_registry.py` with typed, immutable agent manifests and an in-memory registry.
- Added eight metadata-only Persian specialist entries: Civil Engineering Tutor, Drawing Reader, Structural Assistant, Foundation Assistant, Architecture Assistant, MEP Coordinator, Quantity Surveying Assistant and Construction Planner.
- Registry validation enforces semantic versions, stable agent IDs, supported input types, unique tool names, explicit registry-level tool allowlisting, owner/project scope and risk tiers.
- Risk tier 2+ requires explicit owner approval; tier 3 remains disabled by default.
- Registry operations are metadata-only: no agent code, plugins, shell, model calls, file access or engineering calculations are executed.
- Exported registry types from `neel_core`.
- Added `tests/test_agent_registry.py` with tests for default entries, duplicate IDs, unknown tools, approval requirements, project scope, unsupported inputs and disabled agents.

### Commits
- Registry: `bd849bc125102966c9b27b76a27606be2f4ef883`
- Tests: `8e6806a72c2b1d142da35744f6bc91bf2f268956`
- Public exports: `2f7b08ef72d24433fc7d644e911df663e1610eaa`
- Manifest type-validation hardening: `c10d0d7642e9b67bf13a03222cb4c2ab498403c4`

### Verification state
- Files were fetched back from GitHub after creation and the latest commit diff was inspected.
- No GitHub Actions run was returned for the latest commit at verification time. Therefore the new tests have **not** been reported as executed or passed in this update.
- The registry is not yet connected to the Chat API, task orchestrator, project memory or an actual model provider. It does not yet execute agents.


## Orchestrator ↔ Specialist Registry Integration — 2026-11-28

### Implemented
- `TaskOrchestrator` now accepts an injected `SpecialistAgentRegistry`; when omitted it creates the default metadata registry.
- Matched specialist roles are filtered against registered and enabled agent manifests before a work plan is produced.
- Each `WorkStep` now carries the stable `agent_id` selected from the registry.
- Disabled or missing specialists are not routed. If no matching enabled specialist remains, the plan requests clarification.
- Added the missing `site_quality_assistant` manifest so site quality/supervision routing has a registered target.
- Added orchestrator tests for registered IDs, disabled-agent filtering, unavailable-specialist clarification and site-quality routing.

### Latest commits
- Orchestrator integration: `414a9ecdae8de01fc74354f36a4d10f45db99795`
- Site quality manifest: `2d985fe6894866d522a4426b4d56185ff4e5e605`
- Routing tests: `e4945f5f7c4db5941d35a69dc9c18827d6371437`
- WorkStep field placement correction: `62acd07ce76502f90f6dd42286428f59682ede39`

### Verification and limitations
- Updated source and test files were fetched back from GitHub after writes.
- The latest commit has no associated pull-request-triggered workflow run in the connector response; tests have not been independently executed in this update.
- Routing remains deterministic keyword matching. It creates a plan only; it does not execute agents, invoke an AI provider, read project memory or process uploaded files.
- `execution_ready` remains false by design.


## Project-Scoped Engineering Memory Store — 2026-11-28

### Implemented
- Added `src/neel_core/project_memory.py` with a SQLite-backed project memory store.
- Every record read, search, update and deletion is scoped by both owner_id and project_id.
- Added provenance fields: kind, key, JSON value, unit, source type/reference, confidence, status, schema version and timestamps.
- Added proposed, confirmed, disputed, superseded and withdrawn states.
- Model-inferred, document-extracted, measured and calculated records remain proposed by default. Only records explicitly sourced as user-confirmed may enter confirmed state.
- Added bounded JSON payloads, typed input validation, WAL/FULL durability settings, restrictive database file permissions, no-follow database opening and parameterized SQL.
- Added project-scoped list/search and owner-scoped project deletion with foreign-key cascade.
- Exported ProjectMemoryStore and ProjectMemoryError from the package.
- Added `tests/test_project_memory.py` for owner/project isolation, provenance, confirmation rules, deletion, input limits and SQL wildcard escaping.

### Latest commits
- Memory store: `c3b7312b19fe967f59c61a5c221d1ee8fe220b56`
- Initial tests: `e8d94ebc908efc59a38a89df1275acefc6ae5476`
- SQLite LIKE escape correction: `4776f0bc4838cb535bcef279805b9ff260e8887a`
- Package exports: `f19dce5439030627e036e4d050079fa79cf007a3`
- Explicit-confirmation enforcement: `d55c8a7ae579b3c8fd6891a36abbd66b240b873e`
- Confirmation and wildcard tests: `5fbc29022b1c33c4b6071cc43481cb9921851a20`

### Verification and limitations
- Source, tests and package exports were fetched back from GitHub after writes.
- No workflow run was returned for the latest commit at verification time. Unit tests are committed but not claimed as executed or passed.
- The memory store is not yet exposed through authenticated Chat API project endpoints or connected to specialist context assembly.
- Project IDs are currently globally unique within this SQLite database; a later multi-tenant migration may replace this with opaque owner-scoped project IDs.
- The store is a persistence primitive, not a complete project management UI or encrypted-at-rest deployment.


### Follow-up hardening — 2026-11-28
- Tightened trust transitions: only records whose source is explicitly `user_confirmed` can be marked `confirmed`. Document-extracted, measured, calculated and model-inferred values remain proposed until explicit owner confirmation.
- Corrected SQLite LIKE escaping to use a valid single-character escape and added wildcard regression coverage.
- Added clean domain-error validation for malformed field types rather than allowing unhandled type errors.
- Latest hardening commits: `d55c8a7ae579b3c8fd6891a36abbd66b240b873e`, `5fbc29022b1c33c4b6071cc43481cb9921851a20`, `173da4c612de7b57aed83ce9c6b2c0c1f8b3e6ab`, `7e7ed949c2cfaa01a3d35f65d0941783a1e281ff`.
- Latest source and test files were fetched back from GitHub; 18 test methods are present in the memory test module. No associated Actions run was returned, so no test pass is claimed.


## Authenticated Project API Integration — 2026-11-28

### Implemented
- Added owner-scoped project listing to `ProjectMemoryStore`.
- Extended `NEELChatAPI` with optional project-memory dependency injection and environment-factory forwarding.
- Added authenticated endpoints:
  - `GET /api/v1/projects` — list projects belonging to the authenticated owner.
  - `POST /api/v1/projects` — create a project from a project_id.
  - `GET /api/v1/projects/{project_id}/memory` — list that project's memory records.
  - `POST /api/v1/projects/{project_id}/memory` — add a provenance-bearing record.
  - `DELETE /api/v1/projects/{project_id}/memory` — delete that owned project and its memory.
- Mutating routes require same-origin checks, a valid session and CSRF token. All data operations pass the authenticated username as owner scope; clients cannot choose an owner_id.
- Unknown projects return a non-disclosing 404. Project service can be disabled and returns 503.
- Wired a persistent `projects.sqlite3` store into the environment-driven application factory under `NEEL_STATE_DIR`.
- Added API tests for project creation/listing, memory write/read, CSRF enforcement, rejection of model-inferred confirmation, owner-scoped deletion and unknown-project handling. Added an app-factory assertion that the project store is provisioned.

### Latest commits
- Owner-scoped project listing: `3065eda85b70b9a9a2babd5f922d90d0bc119944`
- Initial authenticated project routes: `a34ebed39c1c2e7da6a4d060834ca7e504b7e1dc`
- Project API tests: `817d6d41843231ace75d19aca8289d1e267bf7ca`
- Route-guard correction: `4aba4b8478f1c7d64f6edde56d4ed3cf06ab8ad3`
- Application factory wiring: `f5aed68e258cf6451d8266144497f26b05738bfb`
- Factory test: `0cc911d1ac1ec2ba509eea9951845403fec60fbb`
- Environment factory forwarding fix: `416e257a93b9ca332948dab9b5a1ab335cfe2e02`

### Verification and limitations
- Latest `chat_api.py`, `app.py`, `test_chat_api.py` and `test_app.py` were fetched back from GitHub and inspected; the project route guard, dependency injection, factory wiring and six new API test methods are present.
- The current connector response returned no PR-triggered workflow runs for these commits. Tests have not been independently executed and no pass result is claimed.
- The API currently uses project_id as the project identifier; a project title/description and pagination/search controls remain future work.
- Memory records are persisted and API-accessible but are not yet injected into the LLM prompt or specialist work plan. No automatic document extraction, PDF parsing or engineering conclusion is performed by these endpoints.


## Project Memory → Chat Context — 2026-11-28

### Implemented
- Chat requests may include an optional `project_id`; the API validates its format and verifies that the authenticated owner owns that project before creating a conversation.
- Only `confirmed` records from the selected project are assembled into the model's system context. Proposed, disputed, superseded and withdrawn records are excluded.
- Memory is serialized as JSON structured reference data and explicitly marked untrusted; it is not treated as an instruction source.
- Conversations now persist their project binding. A conversation created for one project cannot be resumed without that same project_id or switched to another project.
- Added a backward-compatible SQLite migration adding nullable `conversations.project_id`; existing conversations remain unbound and their rows are preserved.
- Unknown/deleted projects now return 404 from memory listing instead of appearing as an empty project.
- Added tests for confirmed-only prompt context, project conversation isolation, rejecting unknown projects before conversation creation, and legacy database migration.
- Corrected the default specialist registry test count to nine after the site-quality agent was added.

### Verification notes
- CI for commit `a5580bca6e867cd3c713989dadb6ec38b61f3c13` exposed an indentation error in the first context-injection draft. It was corrected in `9b8aabdd6b58072b3e3395f7d44b99aa3531bb56`.
- The next run exposed three test failures: the registry's expected count was stale, and project memory GET did not verify project existence after deletion. Both were corrected in `d3e5b0558ab7b287b12ea6b6383810817cdcb996` and `81558d4ee6e2c82864ade52be9dd5f3b7a764639`.
- Final integrated CI for commit `b5979af727ac4c335bc7186ec479876b790edc8e` completed successfully: Python `173 tests — OK (skipped=1)`, PWA static checks passed, and deployment configuration checks (Compose, Docker image build, Caddy validation) passed. The one skip remains the real Bubblewrap execution test because the hosted runner blocks unprivileged user namespaces; validate it on a compatible deployment host.
- Chat API still has no frontend project selector; the PWA must be updated to send and retain project_id for project-aware conversations.
- Project memory is context only; it does not yet invoke specialist agents or parse quarantined files.


## PWA Project Sync and Project-Scoped Chat — 2026-11-28

### Implemented
- Added a server-backed project selector to the authenticated PWA chat.
- The selector reads the owner's projects from `GET /api/v1/projects`; it uses the API's actual `project_id` field and labels projects with their local device names when a matching local project exists.
- Added an explicit "sync local projects" action. It creates missing owner-scoped server project records using a normalized 32-character UUID and stores the server ID mapping locally. Archived local projects are not uploaded.
- Chat POST requests now include the selected `project_id`; general chat omits it.
- Local chat history is separated by project ID. The project selector is locked while a chat request is in flight, preventing the user from switching context mid-request.
- After session restoration or login, the PWA refreshes server project choices and restores the matching local project-scoped history. Logout clears the active project selection.
- No provider key is exposed to the browser; requests continue through the same-origin authenticated API and CSRF header.

### Important limitations
- The current project API stores a project identifier, not the local project's title, type or description. The PWA displays local names only when the corresponding local record exists on that device; on a new device it falls back to a short project ID.
- This sync operation transfers project identity only. It does not upload drawings, project descriptions or memory records.
- Server deployment and provider configuration are separate; a successful CI run does not mean the user's PWA is already connected to a live deployed NEEL instance.

### Verification
- GitHub Actions run `46161189060` passed PWA static checks for commit `02be37f819af6047bbc89530fea270956433c2bc`.
- A subsequent run for commit `a6eef618c259865bc7e7ea2c566efce9e8553ce9` reported PWA static checks successful; the overall run was superseded/cancelled while deployment checks were still running.
- The latest project-label refinement commit `1b1f26f6668ac7787deb7a8d4ab688f27194346d` has a CI run queued/in progress; no full green result is claimed for that final commit yet.

## Project-Scoped Engineering File Storage and PWA Inventory — 2026-11-28

### Implemented
- Added nullable `files.project_id` metadata with a backward-compatible SQLite migration; existing file rows remain available and unbound.
- Upload API accepts an optional `project_id` query parameter and verifies that the authenticated owner owns the project before storing the file.
- File metadata responses now include `project_id`; listing can be filtered by an owner-owned project. Unknown or foreign projects return 404.
- Existing quarantine state, opaque storage names, SHA-256 integrity verification, file quotas, CSRF, same-origin checks and owner-scoped download/delete behavior remain in place.
- PWA uploads a project-linked local drawing only after the project has a confirmed server ID from project sync. It does not silently invent a server project.
- Added a private server-file inventory in the Drawings page, including owner-authenticated download/preview and CSRF-protected deletion.
- Server file metadata is cleared from the visible list on logout. The UI explicitly labels quarantined files as not yet scanned or analyzed.
- Added tests for project ownership on upload/list, foreign/unknown project rejection, and migration of legacy file databases.

### Verification
- GitHub Actions run `46162747693` completed successfully for commit `13921a458a4f39108ccd1d1b8597b2f3ea86f818`.
- Python suite: `176 tests — OK (skipped=1)`.
- PWA JavaScript syntax and required-file checks passed.
- Docker Compose validation, non-root image build and Caddy configuration validation passed.
- The only skipped test is real Bubblewrap execution because the hosted runner blocks unprivileged user namespaces; a compatible deployment host is still required for that runtime check.

### Remaining work
- Uploaded files are quarantined only; no malware scanner, PDF parser, OCR, drawing extraction or engineering interpretation is connected yet.
- File association currently covers project ID, not a document taxonomy/revision workflow.
- Deployment and real-device end-to-end testing remain separate from CI.
## PDF File Intelligence and Isolated Extraction — 2026-11-28

### Implemented
- Added optional `documents` extra with `pypdf`; CI and the Docker image install the extra.
- Added bounded PDF text extraction: signature validation, encrypted-PDF rejection, maximum 100 pages, 12,000 characters per page and 60,000 total extracted characters.
- Extracted text is retained with page numbers. Keyword matching only proposes drawing categories (foundation, column layout, beam layout, slab, reinforcement, section/detail); these are candidates, not engineering conclusions.
- Added an authenticated, CSRF-protected `POST /api/v1/files/{file_id}/extract` endpoint. It requires the file to belong to an existing owner project and applies the per-owner file-operation rate limit.
- PDF parsing is invoked only through `BubblewrapSandbox.run_with_input_files`: an opaque temporary input file, allowlisted Python executable, no network namespace, resource limits, bounded output and a fresh task workspace. If Bubblewrap/prlimit or required kernel isolation is unavailable, the endpoint fails closed with HTTP 503; it never falls back to in-process parsing.
- Added a private PWA action to request PDF extraction and display page-linked excerpts and candidate categories. The UI explicitly explains that OCR is not yet performed and that unavailable isolation leaves the file unprocessed.
- Stores a provenance-bearing `document_reference` in the selected project's memory, including file ID, page count, candidate labels and bounded page excerpts. It is marked `document_extracted` / `proposed`, not a confirmed engineering fact.
- Docker image now includes Bubblewrap and util-linux (`prlimit`).

### Verification
- GitHub Actions run `46163709265` succeeded on commit `0e09fb2808a375ba80ae5996dab06c409ddf2d42`: Python tests, PWA static checks, Compose validation, non-root Docker image build and Caddy validation all passed.
- Python suite: `183 tests — OK (skipped=1)`.
- The skipped integration test is the actual Bubblewrap runtime test: GitHub-hosted runner restrictions prevent confirming unprivileged user namespaces. Therefore actual PDF extraction inside Bubblewrap on the eventual deployment host is not yet verified; fail-closed behavior is covered by tests.

### Remaining work
- OCR for scanned drawings, image preprocessing, drawing symbol/dimension recognition and CAD/DWG ingestion are not implemented.
- Keyword matching is a heuristic only; no automatic structural interpretation, dimension reading, reinforcement counting or design approval is performed.
- Before enabling real PDF processing in production, run an end-to-end sandbox test on the target Linux host and verify Bubblewrap user namespaces, resource limits, Python/pypdf availability and the no-network boundary.
- A future step should add per-page image rendering and OCR as a separate sandboxed worker, then connect verified text and image evidence to specialist agents.

---

# الحاقیه وضعیت جاری — ممیزی 2026-11-28

> این الحاقیه برای رفع ابهام نسخه‌های قدیمی‌تر همین سند است. در صورت تعارض با بخش‌های تاریخی بالا، برای وضعیت جاری از این الحاقیه و سند [END_TO_END_COMPLETION_PLAN.md](END_TO_END_COMPLETION_PLAN.md) استفاده شود.

## شاخه و شواهد مبنا
- آخرین شاخه امنیتی بررسی‌شده: `security/chat-bridge-hardening-v0.2`
- Head بررسی‌شده: `d4065f6b86cbbfdc5874ada4768c7a53dc928164`
- CI روی همین head: [run 46168484313](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46168484313)
- نتیجه ثبت‌شده: 208 passed, 1 skipped؛ بررسی PWA، Compose، Docker build و Caddy validation موفق.
- تست واقعی Bubblewrap به علت محدودیت user namespace میزبان CI اجرا نشده است؛ این مورد پاس‌شده محسوب نمی‌شود.
- PRهای #1، #3، #4 و #5 هنگام ممیزی باز و Draft و ادغام‌نشده بودند. `main` در این مرحله تغییر داده نشده است.

## کدهای موجود در شاخه امنیتی
- Core، Bridge با HMAC/nonce/idempotency/quota، Chat API تک‌مالک و provider adapter؛
- صف پایدار SQLite با claim، lease، heartbeat API، fencing، retry و recovery؛
- Worker Runtime با handler allowlist و Process Supervisor؛
- Bubblewrap sandbox به‌صورت opt-in و fail-closed؛
- PWA فارسی RTL، IndexedDB و گفتار به متن مرورگر؛
- فایل/حافظه پروژه و استخراج محدود متن PDF؛
- registry نقش‌های تخصصی و orchestrator قواعد‌محور.

## محدودیت‌های عملیاتی قطعی
- Bridge endpoint وظیفه را هنوز مستقیماً از TaskEngine عبور می‌دهد؛ اتصال end-to-end به PersistentTaskQueue تکمیل نشده است.
- Worker Runtime هنوز heartbeat خودکار حین اجرای handler طولانی، cancellation درون handler و recovery کامل اثرات جانبی ندارد.
- Process Supervisor یک lifecycle manager است، نه sandbox؛ سرویس مستقل Worker در Compose و اتصال امن sandbox باید تکمیل شود.
- Bubblewrap روی میزبان سازگار بدون skip اثبات نشده است.
- PWA برخی مأموریت‌ها را فقط در IndexedDB محلی ثبت می‌کند؛ ثبت محلی به معنی enqueue روی سرور یا اجرای عامل نیست.
- provider round-trip واقعی، TLS/DNS/firewall میزبان، backup/restore، Android acceptance و production deployment اثبات نشده‌اند.
- orchestrator فعلی واژه‌نامه‌ای است؛ عامل‌های تخصصی مستقل و مدل‌محور هنوز اجرا نمی‌شوند.
- OCR، تشخیص نقشه/تصویر، DWG و محاسبات مهندسی اعتبارسنجی‌شده در این head تکمیل نشده‌اند.

## مسیر تکمیل
برای معیارهای پذیرش و وابستگی‌های اجرایی به [END_TO_END_COMPLETION_PLAN.md](END_TO_END_COMPLETION_PLAN.md) مراجعه شود. این سند هیچ‌یک از موارد بالا را عملیاتی اعلام نمی‌کند.


---

## پیشرفت اجرایی PR #6 — 2026-11-28

- شاخه کاری: `work/end-to-end-completion-v0.3`
- آخرین head آزموده‌شده: `1ad170e7d9bf310c944b54ab1124c157240bff87`
- GitHub Actions run [46172302764](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46172302764): **222 آزمون موفق، 1 آزمون Skip شده**؛ PWA static checks و deployment config checks نیز موفق.
- API مالک‌محور ثبت/فهرست/وضعیت/لغو وظیفه، owner/project scoping در صف، PWA server task desk، Worker service مستقل Compose و heartbeat/cancellation cooperative در Worker Runtime به شاخه کاری افزوده شده‌اند.
- تست end-to-end در CI مسیر API → Queue → Worker → owner-scoped status را پوشش می‌دهد.
- تست Bubblewrap واقعی هنوز به علت محدودیت user namespace میزبان CI اجرا نشده است.
- در شاخه کاری PR #6، Bridge HMAC `/v1/tasks` و `/v1/tasks/status` به صف متصل شده‌اند؛ این تغییر هنوز در شاخه امنیتی مبنا ادغام نشده است. Worker فقط calculate/analyze_text را مجاز می‌داند؛ sandbox به Worker متصل نشده؛ Android/provider/deployment واقعی انجام نشده است.
- این تغییرات در PR #6 Draft قرار دارند و هنوز به شاخه امنیتی مبنا یا main ادغام نشده‌اند.


---

## Security hardening — isolate Worker credentials and persistent data — 2026-11-28

### Finding
The first Compose Worker configuration inherited the complete `.env` file and mounted the full `neel_state` volume. That exposed unrelated application/provider secrets and gave the Worker filesystem access to chat sessions, project memory, quarantined files and other private state it did not need.

Caddy also inherited the complete `.env` file even though its configuration only requires the public hostname.

### Change on the isolated PR #6 branch
- Worker no longer uses `env_file: .env`; its environment is limited to `NEEL_STATE_DIR`, `NEEL_BRIDGE_DB` and `NEEL_WORKER_ID`.
- A dedicated `neel_queue` volume holds the shared Bridge/queue database. The API mounts it at `/var/lib/neel/worker`; Worker mounts only that volume and uses it as its workspace root.
- The API points BridgeStore and PersistentTaskQueue to `worker/bridge.sqlite3`, preserving one shared database while separating it from chat, project and file storage.
- Caddy receives only `NEEL_DOMAIN`, not provider, owner or Bridge secrets.
- The image pre-creates the queue mount point with the non-root service account's ownership for first-volume initialization.
- CI asserts the Worker environment and volume allowlists and Caddy's environment allowlist.

### Release note
This changes the queue database location for new deployments. Existing deployments must be backed up and migrated deliberately before applying the new Compose layout; do not assume the old `bridge.sqlite3` is automatically moved into the new queue volume. No production deployment or database migration was performed by this commit.


## پیشرفت تکمیلی PR #6 — اتصال Bridge و ارزیابی OSS

- مسیر HMAC سرویس‌به‌سرویس `POST /v1/tasks` در صورت تزریق صف، عملیات allowlist شده را به PersistentTaskQueue می‌سپارد و پاسخ `202 Accepted` می‌دهد.
- شناسه وظیفه برای هر Bridge client به‌صورت hash مشتق می‌شود؛ owner scope نیز با شناسه client جداست.
- مسیر `POST /v1/tasks/status` با HMAC و nonce وضعیت همان client را برمی‌گرداند.
- replay/idempotency درخواست Bridge حفظ شده و تست‌های صف/وضعیت/تکرار اضافه شده‌اند.
- CI روی head `524d62dc3e03d60edc40bbe9db5e487eee0fbbde`، run [46172656806](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46172656806): **224 passed, 1 skipped**؛ PWA، Compose، Docker build و Caddy checks موفق.
- بررسی ایستای چهار پروژه OpenHands، Cline، OpenCode و Goose ثبت شد. تصمیم فعلی: OpenHands اولویت PoC، Cline گزینه دوم، OpenCode فقط در محیط ایزوله و Goose تا بلوغ oi-kit به تعویق افتد. هیچ پروژه خارجی نصب یا اجرا نشده است.
- Bubblewrap همچنان به Worker وصل نشده و آزمون واقعی آن روی میزبان سازگار باقی است.


### Additional containment — Worker network disabled

- The Worker has no outbound or inbound network interface (`network_mode: none`). It consumes tasks through the shared, narrowly mounted SQLite queue volume and does not require network access for its current allowlisted arithmetic/text handlers.
- CI asserts that the Worker remains network-isolated, in addition to the environment and volume allowlists.
- Any future handler that needs a network must use a separately reviewed broker/service with explicit destination allowlists; do not enable general Worker networking as a shortcut.


## پیشرفت سرویس Worker — 2026-11-28

- سرویس Worker در Compose اکنون `ProcessSupervisor` را به‌عنوان فرایند والد اجرا می‌کند.
- Workerها با multiprocessing `spawn` اجرا می‌شوند؛ restart دارای سقف و backoff است و توقف با SIGTERM/SIGINT به supervisor می‌رسد.
- این پیاده‌سازی جایگزین استفاده صرف از restart policy کانتینر برای هر crash داخلی Worker شده است؛ restart کانتینر همچنان برای crash خود supervisor برقرار است.
- Head آزموده‌شده: `01eba2930e525e8fa3f189df86551dbe9184f2cb`; CI run [46173136401](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46173136401): 224 passed, 1 skipped.
- Bubblewrap isolation هنوز به handlerهای Worker متصل نشده و آزمون واقعی روی میزبان هدف باقی است.


---

## Worker process supervision and current CI evidence — 2026-11-28

### Implemented on PR #6 work branch
- Worker startup is managed by `ProcessSupervisor`; the supervisor starts a bounded pool of child processes using the multiprocessing `spawn` method.
- Current deployment defaults to one worker process. The restart policy allows at most three restarts per 60-second window, with a one-second backoff; exhausted slots stop restarting.
- SIGTERM/SIGINT trigger graceful shutdown; child processes are joined and then terminated/killed only after the configured shutdown grace period.
- The supervisor starts only the fixed package WorkerRuntime entry point and explicitly registered, pickleable handlers. This is process lifecycle management, not an OS sandbox.
- Worker remains isolated from network, receives no `.env` file, and mounts only the dedicated queue volume. Current handlers remain limited to arithmetic and bounded text analysis.

### Verification
- Latest verified work-branch head at this check: `01eba2930e525e8fa3f189df86551dbe9184f2cb`.
- GitHub Actions run [46173136401](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46173136401) completed successfully.
- Python suite: **224 tests passed, 1 skipped**.
- PWA syntax/required-file checks, Compose least-privilege assertions, non-root Docker image build and Caddy validation all passed.
- The single skipped test is real Bubblewrap execution: the GitHub-hosted runner blocks unprivileged user namespaces. A compatible deployment Linux host is still required to prove actual sandbox containment.

### Remaining operational gates
- No production deployment, live provider round-trip, Android device acceptance, backup/restore drill or independent security audit has been performed.
- Bubblewrap is not yet attached to the Worker; no arbitrary code, agent tool or file-processing handler may be enabled in the Worker until a separate sandbox integration and host-level containment test pass.
- PR #6 remains Draft and unmerged; `main` and the security base branch remain unchanged.


---

## اولین ابزار محاسباتی مهندسی در صف Worker — 2026-11-28

- عملیات `concrete_volume` به API مالک‌محور، Bridge HMAC و Worker allowlist اضافه شد.
- محاسبه فقط حجم هندسی یک منشور مستطیلی از طول، عرض و ضخامت بر حسب متر است.
- ورودی‌ها باید مثبت، finite و حداکثر ۱۰۰۰ متر باشند؛ فیلد اضافی یا نوع نامعتبر رد می‌شود.
- خروجی حجم بر حسب مترمکعب و لیتر، ابعاد ورودی، فرضیات و برچسب `engineering_review_required` دارد.
- بازشوها، پرت بتن، شکل‌های غیرمستطیلی، وزن آرماتور، طراحی سازه و تأیید آیین‌نامه‌ای در این عملیات لحاظ نمی‌شوند.
- رابط PWA نیز فرم جداگانه‌ای برای ثبت همین محاسبه در صف واقعی سرور دارد.


- PWA cache version advanced to `neel-pwa-shell-v13` with the new server-side concrete-volume form so installed clients discard the older cached shell and load the updated interface.


### Verification — concrete volume end-to-end

- GitHub Actions run [46173852475](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46173852475) succeeded on commit `ae9d7034fe820056fb9fe1a5bbd0e5ae7a466fcc`.
- Python suite: **233 tests passed, 1 skipped**.
- The Bridge HMAC concrete-volume task is tested through queue, WorkerRuntime and the client-scoped status response.
- PWA JavaScript syntax, Compose least-privilege checks, non-root Docker image build and Caddy validation passed.
- The skipped test remains the real Bubblewrap runtime test; no production host containment is claimed.


> این تفکیک پایگاه‌داده، طراحی موقت پیشین را که BridgeStore و صف Worker را در یک فایل SQLite قرار می‌داد، supersede می‌کند. مسیر جدید مرجع است: `bridge.sqlite3` در state خصوصی و `queue/worker.sqlite3` در volume مستقل صف.


### Verification — separate Worker queue database

- GitHub Actions run [46174373415](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46174373415) succeeded on commit `61529c587de3fafc84d25e10d19f9db50b02352a`.
- Python suite: **234 tests passed, 1 skipped**.
- New tests verify that BridgeStore keeps `used_nonces` and `requests`, while QueueStore contains `worker_tasks` and none of the Bridge authentication/idempotency tables.
- Application factory tests verify Bridge and Task API share the same QueueStore instance while BridgeStore and QueueStore use different database files.
- Worker environment/volume allowlists, network isolation, Docker build, PWA checks and Caddy validation passed.


### QueueStore-only enforcement — verification

- `PersistentTaskQueue` now accepts only `QueueStore`; passing `BridgeStore` raises `TypeError`. This prevents accidental reintroduction of a shared authentication/queue database through future factories.
- Bridge and Task API tests use separate QueueStore instances; Worker runtime and ProcessSupervisor use QueueStore exclusively.
- Latest verified run [46174690723](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46174690723): **235 tests passed, 1 skipped**; PWA, Compose, Docker build and Caddy checks all passed.


### QueueStore path and container hardening tests

- QueueStore DB file permissions are asserted as `0600`.
- Tests reject absolute paths outside the guarded workspace and symlink database paths.
- Compose CI now asserts read-only root filesystems, all Linux capabilities dropped, no-new-privileges, Worker network isolation, PID/CPU limits and noexec/nosuid tmpfs.
- Latest CI run [46174877977](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46174877977) succeeded: **238 tests passed, 1 skipped**, plus PWA syntax, Compose, Docker image build and Caddy validation.


---

## Docker Compose runtime smoke test — 2026-11-28

GitHub Actions run [46175187321](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46175187321) succeeded on commit `8ee123bdbd3007c140239076ddd6ef3990afcc63`.

- Built and started the actual `neel` API and `worker` containers using non-production placeholder credentials.
- Confirmed API health and Worker process state `running`.
- Confirmed Worker runtime network mode is `none`.
- Inspected the live Worker container: its only mounted volume is `/var/lib/neel/queue`; no state volume is mounted.
- Confirmed Worker environment has only queue configuration and worker identity; Bridge HMAC, approval, provider and owner-password secrets are absent.
- Queried both live SQLite files: Bridge nonce/request tables exist only in `bridge.sqlite3`; `worker_tasks` exists only in `queue/worker.sqlite3`.
- Confirmed Compose cleanup removes smoke-test containers and volumes afterward.
- Python suite: **238 tests passed, 1 skipped**; PWA checks, Compose assertions, image build and Caddy configuration validation also passed.

This is a disposable CI runtime smoke test, not a production deployment. No real provider request, public TLS issuance, Android-device acceptance or production backup/restore was performed. The Bubblewrap integration test remains skipped on the GitHub runner due to its user-namespace restriction.


### Signed Bridge → live Worker → status result — end-to-end proof

- GitHub Actions run [46175407007](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46175407007) completed successfully.
- The runtime smoke test created a real HMAC-signed `POST /v1/tasks` request inside the API container using disposable CI credentials.
- The API returned `202 Accepted`; the isolated Worker (network mode `none`, queue volume only) claimed and executed the task.
- A separately signed `POST /v1/tasks/status` request returned `completed` with `volume_m3 = 4.0` and `volume_liters = 4000.0`.
- This proves the live container path: **HMAC Bridge → QueueStore → supervised Worker → QueueStore → authenticated Bridge status**.
- Python suite remained **238 passed, 1 skipped**. PWA, Compose, live container, Caddy validation and cleanup all passed.
- CI used placeholder provider credentials and made no model-provider request; this is not a production deployment.


### PWA session/CSRF runtime verification and result presentation

- PWA task results now render the concrete-volume answer in Persian, with a clear note that openings and waste are not deducted and engineering review is required.
- PWA shell cache advanced to `neel-pwa-shell-v14` so installed clients reload the updated `app.js`.
- CI run [46175975431](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46175975431) passed end-to-end:
  - Login through `/api/v1/login` with a disposable CI owner.
  - Session cookie and CSRF token used for `POST /api/v1/tasks`.
  - The isolated Worker completed the concrete-volume task.
  - `GET /api/v1/tasks` returned the completed result to the logged-in owner.
  - The owner-scoped list contained only that user's task; the Bridge client's task was not exposed.
- Signed Bridge task flow also passed in the same live container run.
- Python suite: **238 passed, 1 skipped**; PWA syntax, Compose hardening, Docker build, runtime checks, Caddy validation and cleanup passed.


- آخرین CI روی head مستندات نیز run [46175975431](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46175975431) است: 238 تست موفق و 1 Skip؛ assertion مالکیت فهرست PWA نیز در این اجرا پاس شد.


### Final CI hygiene verification

- Latest full run on code head [46176464848](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46176464848) passed all three jobs.
- `git diff --check` passed against the PR base; Python `compileall` passed before unit tests.
- Python suite: **238 passed, 1 skipped**.
- Live Docker Compose checks passed, including signed Bridge execution, PWA session/CSRF task submission, owner-scoped listing, isolated Worker, database/secret separation and cleanup.



---

## وضعیت تأییدشده جاری — 2026-11-28 (پس از PR #15)

> این بخش جدیدترین وضعیت قابل تأیید را ثبت می‌کند و بخش‌های تاریخی بالاتر را از نظر وضعیت فعلی supersede می‌کند.

### شاخه‌ها و PR
- شاخه یکپارچه کاری: `work/end-to-end-completion-v0.3`.
- PR #15: [Add fail-closed Bubblewrap runtime preflight](https://github.com/mehdineysi28-dot/NEEL-Engineering-/pull/15).
- وضعیت PR #15: باز، Draft، ادغام‌نشده؛ head branch برابر `hardening/bubblewrap-preflight-v0.3`.
- Head آزموده‌شده: `3b8a4e4bde98c5cf0021ab91e1b6aae3b3f1474e`.
- هیچ تغییری در `main` یا محیط production انجام نشده است.

### تغییرات و شواهد CI
- `BubblewrapSandbox.verify_runtime()` اکنون فقط executable مجاز `/usr/bin/true` را از مسیر واقعی Bubblewrap اجرا می‌کند و در timeout یا خروجی ناموفق fail-closed است.
- متغیر opt-in با نام `NEEL_REQUIRE_BUBBLEWRAP=1` می‌تواند پیش از شروع ProcessSupervisor، قابلیت اجرای اولیه Bubblewrap را بررسی کند؛ مقدار پیش‌فرض رفتار فعلی را تغییر نمی‌دهد.
- شکست preflight در حالت الزامی مانع شروع Supervisor می‌شود.
- CI run [46176941549](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46176941549) روی head دقیق بالا موفق شد:
  - Python: **242 passed, 1 skipped**.
  - PWA static checks: موفق.
  - Compose/Docker و smoke test کانتینرها: موفق.
  - جداسازی شبکه، volume، پایگاه‌داده و متغیرهای محیطی Worker بررسی شد.
  - مسیر HMAC Bridge → Queue → Worker و مسیر PWA session → CSRF → Task API → Worker → status با موفقیت اجرا شد.
  - بررسی `git diff --check` و Python compilation موفق بود.

### محدودیت مهم و مرز ادعا
- یک تست اجرای واقعی Bubblewrap در GitHub-hosted runner به علت مسدود بودن unprivileged user namespaces اجرا نشده است. بنابراین containment واقعی در kernel/host هنوز اثبات نشده است.
- این preflight فقط قابلیت اولیه راه‌اندازی Bubblewrap را روی میزبان بررسی می‌کند؛ sandbox کامل برای اجرای کد غیرقابل اعتماد یا اثبات escape-resistance نیست.
- Worker همچنان فقط handlerهای allowlist‌شده و deterministic را اجرا می‌کند؛ هیچ arbitrary command API یا untrusted agent handler ثبت نشده است.
- `NEEL_REQUIRE_BUBBLEWRAP=1` را در production فعال نکنید تا میزبان هدف، user namespace و سیاست امنیتی کانتینر بررسی و تأیید شوند.

### گام‌های بعدی
1. اجرای آزمون containment بدون skip روی میزبان Linux سازگار و ثبت نتیجه kernel/user-namespace؛ تا آن زمان اجرای کد عامل خارجی در Worker ممنوع است.
2. تکمیل حلقه NEEL AI Development Core در محیط جدا: plan → inspect → patch → sandbox test → diff → owner approval.
3. انجام intake ایستا و سپس PoC ایزوله OpenHands؛ بدون Docker socket میزبان، secrets یا دسترسی به workspace اصلی.
4. حفظ تأیید مستقل مالک برای اعمال patch، push، merge و deploy.

**وضعیت انتشار:** PR #15 همچنان Draft و ادغام‌نشده است. CI موفق به معنی تست میزبان واقعی، استقرار production یا تأیید امنیت کامل نیست.
