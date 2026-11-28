# بسته یکپارچه تکمیل NEEL v0.1 — معماری، امنیت و معیار تحویل

تاریخ ثبت: 2026-11-28

## هدف
این سند بسته واحد تحویل MVP را تعریف می‌کند. «یکپارچه» یعنی ماژول‌ها در یک نقشه تحویل هماهنگ توسعه می‌یابند؛ نه اینکه دروازه‌های تست، امنیت و پذیرش حذف شوند.

## وضعیت واقعی در زمان ثبت
### کدنویسی‌شده در شاخه feature/neel-core-v0.1
- PWA فارسی با یادداشت‌ها، وظایف محلی، پروژه‌های محلی و ابزارهای پایه.
- ذخیره فایل‌های PDF و تصویر در IndexedDB و پیش‌نمایش محلی.
- رابط گفت‌وگو با مسیر پیشنهادی same-origin `/api/v1/chat`؛ هنوز سرور پاسخ‌گو وجود ندارد.
- تاریخچه محلی مکالمه تا سقف ۵۰۰ پیام.
- گفتار به متن و متن به گفتار مرورگر، در صورت پشتیبانی و اعطای مجوز.
- CI پایتون و بررسی نحوی JavaScript در این Commit.
### کدنویسی‌شده در شاخه hardening/bridge-security-v0.1
- هسته وظایف، طبقه‌بندی ریسک، تأیید مالک، audit log، WSGI Bridge، HMAC، nonce و idempotency.
- صف SQLite پایدار با lease و fencing token، Worker allowlist و Process Supervisor.
- Bubblewrap sandbox اختیاری و fail-closed با RLIMIT و namespace isolation.
- PR شماره ۳ هنوز Draft و ادغام‌نشده است.
### هنوز عملیاتی/تأییدنشده
- هیچ شاخه‌ای به‌معنی نصب یا اجرای سرویس روی سرور عمومی/دستگاه مالک نیست.
- round-trip واقعی از PWA تا Bridge و ارائه‌دهنده مدل هنوز وجود ندارد.
- API احراز هویت کاربر، نشست، مالکیت مکالمه، ذخیره سمت سرور و API آپلود امن فایل هنوز پیاده‌سازی نشده‌اند.
- استقرار HTTPS، secret manager، rate limit، reverse proxy، مانیتورینگ و backup/restore عملیاتی نشده‌اند.
- تست واقعی Bubblewrap در CI میزبان GitHub به دلیل محدودیت user namespace skip شده؛ containment واقعی تأیید نشده است.
- Seccomp و cgroups هنوز به‌عنوان کنترل‌های کامل پیاده‌سازی و اعتبارسنجی نشده‌اند.

## معماری تحویل
1. Android PWA: فقط رابط و فایل‌های محلی؛ هیچ secret سرویس‌دهنده یا HMAC در مرورگر قرار نگیرد.
2. Identity Gateway: ورود کاربر، نشست امن، CSRF/Origin، rate limit، مجوز مالکیت منابع و خروج امن.
3. NEEL Web API: endpointهای versioned برای chat، conversation، upload، project sync و task status.
4. Provider Adapter: رابط قابل‌تعویض برای ارائه‌دهنده مدل؛ کلید فقط در secret manager سرور؛ timeout، سقف token/cost، retry محدود و redaction.
5. Conversation Store: SQLite برای توسعه تک‌نمونه‌ای یا DB مناسب production؛ tenant/user scoping، retention و export/delete policy.
6. File Service: allowlist نوع فایل، تشخیص MIME از محتوا، محدودیت اندازه/تعداد، نام تصادفی، ذخیره خارج از webroot، اسکن/قرنطینه، دسترسی مالک‌محور و انقضای دانلود. PDF و تصویر پیش از تحلیل به‌عنوان داده غیرقابل اعتماد پردازش شوند.
7. Bridge Adapter: فقط backend به backend؛ HMAC secret هرگز به مرورگر ارسال نشود. Gateway با client key مستقل و rotation به Bridge متصل شود.
8. Task/Worker: عملیات allowlist، ورودی schema-validated، lease/fencing، idempotency و owner approval برای عملیات کنترل‌شده/حساس/مخرب.
9. Engineering Tools: محاسبات deterministic و آزمون‌پذیر جدا از پاسخ آزاد مدل؛ خروجی محاسباتی شامل واحد، فرض‌ها، نسخه فرمول و حدود اعتبار.
10. Observability: audit بدون ثبت secret یا داده حساس غیرضروری، شناسه هم‌بستگی، health/readiness تفکیک‌شده و هشدار خطا/هزینه.

## امنیت الزامی
- TLS معتبر و عدم دسترسی مستقیم عمومی به پورت Bridge؛ شبکه خصوصی یا loopback پشت reverse proxy.
- session cookie: HttpOnly, Secure, SameSite مناسب؛ چرخش session ID پس از login؛ CSRF token و بررسی Origin.
- HMAC Bridge فقط server-to-server؛ timestamp، nonce یک‌بارمصرف و idempotency client-scoped.
- secrets از secret manager یا محیط محافظت‌شده؛ عدم commit فایل .env؛ rotation و revocation.
- rate limit per-user/per-IP، محدودیت body/header، timeout، سقف هزینه و quota.
- CORS محدود به originهای دقیق؛ CSP و security headers برای PWA.
- جداسازی داده کاربران و تست دسترسی منفی؛ هیچ شناسه مکالمه یا فایل به‌تنهایی مجوز دسترسی نیست.
- prompt injection در فایل/نقشه و خروجی مدل: محتوا داده غیرقابل اعتماد است؛ مدل اجازه تغییر سیاست یا اجرای مستقیم ابزار ندارد.
- ابزارهای دارای اثر جانبی از allowlist و تأیید صریح مالک عبور می‌کنند؛ عملیات مخرب پیش‌فرض ممنوع.
- Worker با least privilege، sandbox سیستم‌عامل واقعی، seccomp/cgroups و محدودیت شبکه؛ اگر هر کنترل ضروری غایب بود fail-closed.
- backup رمزگذاری‌شده، آزمون restore، retention، حذف داده و incident response.
- dependency pinning/lockfile، اسکن آسیب‌پذیری، CI با حداقل permissions و actions pin شده به SHA.

## معیار پذیرش MVP
### PWA
- نصب روی Android Chrome از HTTPS؛ تست cold start، offline shell و IndexedDB migration.
- پروژه، یادداشت، مکالمه و فایل پس از بستن/بازکردن باقی بمانند.
- فایل بزرگ/نوع جعلی/فایل خراب رد شود؛ پیش‌نمایش با URL موقت و revoke صحیح.
- میکروفون فقط با رضایت کاربر؛ fallback متنی؛ به کاربر گفته شود سرویس گفتار مرورگر ممکن است وابسته به پیاده‌سازی مرورگر باشد.
### Identity و Chat
- unauthenticated/expired session رد شود؛ logout واقعاً نشست را باطل کند.
- پیام با conversation متعلق به کاربر دیگر رد شود.
- round-trip واقعی و ثبت نتیجه؛ خطای provider، timeout، quota و rate limit پوشش داده شوند.
- کلید provider و HMAC در bundle، localStorage، IndexedDB و network response مرورگر ظاهر نشود.
- تاریخچه محلی از تاریخچه سرور تفکیک و وضعیت همگام‌سازی روشن باشد.
### Files
- upload مجاز فقط پس از احراز هویت؛ محدودیت اندازه و تعداد؛ MIME sniffing؛ مالکیت؛ قرنطینه و دسترسی کنترل‌شده.
- فایل‌ها به‌صورت خودکار بدون تأیید کاربر برای provider ارسال نشوند؛ نمایش مقصد/سیاست پردازش و ثبت رضایت لازم است.
### Bridge/Worker/Sandbox
- HMAC invalid/replay/stale timestamp و cross-client access رد شود.
- concurrency، crash/restart، lease expiration و fencing با چند process واقعی تست شوند.
- Bubblewrap واقعی روی میزبان سازگار بدون skip اجرا شود؛ تلاش خروج از namespace و دسترسی به host secret شکست بخورد.
- seccomp و cgroups روی میزبان واقعی آزموده شوند؛ RLIMIT به‌تنهایی containment کامل نیست.
- عملیات حساس بدون approval معتبر رد شود؛ عملیات تکراری side-effect ایجاد نکند.
### Release
- تمام CIها سبز؛ هیچ تست امنیتی مهمی به‌صورت ناخواسته skip نشود.
- backup/restore، monitoring، rollback و runbook استقرار تست شوند.
- بازبینی مستقل امنیتی پیش از دسترسی عمومی.

## مرزهای نسخه اول
- تحلیل PDF/نقشه می‌تواند ابتدا استخراج متن/تصویر و کمک توضیحی باشد؛ تشخیص سازه‌ای یا تأیید طراحی خودکار، تأیید مهندس مسئول را جایگزین نمی‌کند.
- دستیارهای معماری/سازه و سایر نقش‌ها تا زمان وجود ابزارهای تخصصی و آزمون مستقل، عامل‌های برنامه‌ریز/کمک‌یار هستند، نه مهندس مسئول.
- اتصال ChatGPT از طریق اشتراک ChatGPT به‌طور خودکار فراهم نمی‌شود؛ API یا provider مجاز و بودجه مستقل لازم است.
- صوت مرورگر معادل voice pipeline کامل و قابل اتکای server-side نیست.

## گزارش وضعیت و تغییرات
وضعیت هر قابلیت باید جداگانه با یکی از برچسب‌های طراحی‌شده، کدنویسی‌شده، تست‌شده، مستقرشده و عملیاتی ثبت شود. هرگز «کدنویسی‌شده» یا «CI سبز» را «مستقر/عملیاتی/امنیت کامل» گزارش نکنید.
