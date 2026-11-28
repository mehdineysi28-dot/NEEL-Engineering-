# ممیزی یکپارچه و برنامه تکمیل دستیار مهندسی | نیل

> تاریخ ممیزی: 2026-11-28
> شاخه مبنای این کار: `security/chat-bridge-hardening-v0.2`
> شاخه کاری: `work/end-to-end-completion-v0.3`
> هدف: تکمیل هماهنگ محصول موجود؛ نه ایجاد پروژه‌ای تازه.

## 1. وضعیت قطعی فعلی

این سند وضعیت کد را از ادعای عملیاتی‌بودن جدا می‌کند. «وجود کد»، «تست خودکار»، «تست روی میزبان واقعی» و «استقرار قابل استفاده» چهار سطح متفاوت‌اند.

| بخش | وضعیت قابل اثبات | کار باقی‌مانده برای تکمیل |
|---|---|---|
| NEEL Core | مدل Task، طبقه‌بندی ریسک، approval gate و audit وجود دارد | اتصال lifecycle سرتاسری، cancellation و گزارش وضعیت |
| NEEL Bridge | HMAC، timestamp، nonce، idempotency، quota و endpointهای محدود وجود دارند؛ در PR #6 مسیرهای HMAC task/status به صف وصل شده‌اند | اجرای Bridge→Queue در شاخه کاری تست شده؛ تغییر هنوز در شاخه مبنا merge نشده و آزمون استقرار واقعی باقی است |
| Chat API | ورود تک‌مالک، session، CSRF، quota، مکالمه و provider adapter پیاده شده‌اند | round-trip واقعی provider و آزمون استقرار |
| PWA | رابط فارسی RTL، ذخیره محلی، گفتار به متن مرورگر و فرم جداگانه وظایف سرور وجود دارد | فرم برنامه‌ریز عمومی local-only است؛ فرم ابزارهای سرور به صف متصل است؛ آزمون Android واقعی باقی است |
| Persistent Queue | صف SQLite، owner/project scope، idempotent enqueue، claim، lease، fencing، retry و recovery وجود دارد | تست end-to-end API→Queue→Worker انجام شده؛ crash/power-loss و عملیات جانبی idempotent هنوز نیازمند آزمون‌اند |
| Worker Runtime | handler allowlist، heartbeat زمان اجرا و cancellation cooperative وجود دارد | cancellation به همکاری handler وابسته است؛ crash/recovery کامل و تست میزبان باقی است |
| Process Supervisor | pool فرایند، restart/backoff و توقف کنترل‌شده وجود دارد | سرویس اجرایی مستقل در Compose، health/metrics و آزمون عملیاتی |
| Sandbox | سیاست Bubblewrap و محدودیت منابع پیاده شده است | اجرای واقعی روی Linux سازگار؛ اتصال به Worker و تأیید containment |
| Specialist Registry | manifestهای deny-by-default و نقش‌های تخصصی ثبت می‌شوند | عامل‌های واقعی، قرارداد اجرایی، validator و ارزیابی کیفیت |
| Orchestrator | مسیریابی واژه‌نامه‌ای و ساخت plan وجود دارد | مدل‌محور شدن کنترل‌شده و اتصال plan به صف/عامل‌ها؛ بدون فعال‌سازی خودکار side effect |
| File Intelligence | دریافت فایل و استخراج محدود متن PDF وجود دارد | OCR، تشخیص نقشه/تصویر، DWG و اسکن بدافزار؛ این‌ها قابلیت‌های جداگانه و هنوز انجام‌نشده‌اند |
| Engineering Calculations | یک محاسبه deterministic حجم هندسی بتن برای منشور مستطیلی، با واحد متر و اعتبارسنجی ورودی، به PWA/API/Bridge/Worker متصل شده است | سایر محاسبات، اشکال غیرمستطیلی، بازشوها، پرت، benchmark مهندسی و بازبینی حرفه‌ای هنوز انجام‌نشده‌اند |
| NEEL AI Development Core | قراردادها و معماری اولیه تعریف شده‌اند | حلقه توسعه واقعی: تحلیل، patch، sandbox، تست، diff و تأیید مالک |
| OSS Intake | بررسی ایستای OpenHands، Cline، OpenCode و Goose ثبت شده است | SBOM/اسکن کامل وابستگی و PoC ایزوله OpenHands هنوز انجام نشده‌اند |

## 2. شواهد CI موجود

روی head شاخه امنیتی `d4065f6b86cbbfdc5874ada4768c7a53dc928164`، اجرای GitHub Actions شماره [46168484313](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46168484313) گزارش کرده است:

- 208 آزمون موفق؛
- یک آزمون Skip شده؛
- بررسی‌های ایستای PWA موفق؛
- بررسی پیکربندی deployment، Compose، ساخت Docker image و اعتبارسنجی Caddy موفق.

آزمون واقعی Bubblewrap به دلیل محدودیت user namespace میزبان CI اجرا نشده است. بنابراین این نتیجه، تأیید containment در میزبان واقعی یا آمادگی production نیست.

## 3. معماری هدف و زنجیره پذیرش

زنجیره‌ای که باید با آزمون یکپارچه اثبات شود:

`Android PWA → same-origin Chat API → authenticated task submission → PersistentTaskQueue → WorkerRuntime → allowlisted handler → validated result → owner-scoped status API → PWA`

کنترل‌های عرضی:

- احراز هویت مالک و CSRF در لایه API؛
- اعتبارسنجی schema و سقف اندازه در ورودی؛
- مالکیت وظیفه و پروژه در تمام read/writeها؛
- idempotency برای ثبت وظیفه و عملیات مقصد؛
- lease، heartbeat، fencing و cancellation؛
- audit بدون ثبت متن حساس، کلید یا فایل خام؛
- Sandbox سیستم‌عامل برای هر اجرای غیرقابل اعتماد؛
- خروجی ساختاریافته همراه با خطا، منبع، واحد و سطح اطمینان؛
- تأیید مالک برای نوشتن، حذف، ارسال خارجی، استقرار یا هر side effect.

Bridge HMAC خصوصی باید برای کلاینت‌های سرویس‌به‌سرویس باقی بماند؛ مرورگر نباید کلید HMAC دریافت کند. مسیر مرورگر باید از نشست same-origin و CSRF استفاده کند.

## 4. بسته‌های کاری و معیار پایان

### A. اتصال سرتاسری API و صف
- افزودن API مالک‌محور برای ایجاد و مشاهده وظایف؛
- ذخیره owner/project و idempotency key در صف؛
- جلوگیری از مشاهده یا تغییر وظیفه متعلق به مالک/پروژه دیگر؛
- پاسخ 202 برای ثبت موفق و وضعیت پایدار برای polling؛
- اتصال Bridge داخلی به همان سرویس صف، بدون اجرای مستقیم و ناخواسته در request thread؛
- تست‌های API، replay، هم‌زمانی، جداسازی مالک و بازیابی.

**پایان کار:** یک درخواست مجاز از PWA ثبت شود، Worker آن را اجرا کند و نتیجه از API به همان مالک برگردد؛ همه مراحل با test trace قابل ردیابی باشند.

### B. Worker و چرخه عمر
- heartbeat زمان‌بندی‌شده مستقل از handler؛
- cancellation cooperative و timeout؛
- ثبت heartbeat و lease renewal با fencing token؛
- تشخیص crash، recovery و جلوگیری از ثبت نتیجه stale؛
- idempotency مقصد برای side effectها؛
- سرویس Worker مستقل با shutdown و health check.

**پایان کار:** تست‌های process واقعی، kill وسط کار، restart، lease expiry، stale completion و retry بدون تکرار side effect موفق شوند.

### C. Sandbox و استقرار
- اجرای Bubblewrap روی میزبان Linux سازگار؛
- بررسی namespace، filesystem، network، syscall، CPU/RAM/PID و خروجی؛
- اجرای Workerهای غیرقابل اعتماد فقط داخل sandbox؛
- جداکردن سرویس API و Worker در Compose؛
- بررسی Caddy trusted proxy، IP واقعی، rate limit، TLS، secret rotation و firewall؛
- backup/restore واقعی SQLite و فایل‌ها.

**پایان کار:** آزمون containment بدون skip روی میزبان هدف، تست restore موفق و گزارش تنظیمات محیط ثبت شود.

### D. Provider و Android
- پیکربندی provider با secretهای واقعی فقط روی میزبان؛
- آزمون round-trip، timeout، quota، خطا و عدم افشای secret؛
- آزمون PWA نصب‌شده روی Android، ورود/خروج، نشست، CSRF، chat، فایل، پروژه و دسترس‌پذیری RTL؛
- تفکیک قابلیت‌های local-only از server-synced در UI.

**پایان کار:** چک‌لیست Android با دستگاه، نسخه سیستم‌عامل، مرورگر، commit و نتیجه هر آزمون تکمیل شود.

### E. NEEL AI Development Core
- ایجاد چرخه توسعه با مراحل plan → inspect → patch → sandbox test → diff review → owner approval؛
- فقط workspace موقت و شاخه اختصاصی؛
- محدودیت مسیر، شبکه، ابزار، زمان، حافظه و هزینه؛
- هیچ push به شاخه محافظت‌شده، merge یا deployment بدون مجوز جداگانه؛
- ذخیره تاریخچه تغییرات و قابلیت rollback.

**پایان کار:** یک issue کوچک را از تحلیل تا patch و تست در شاخه موقت انجام دهد و diff/گزارش قابل بازبینی ارائه کند.

### F. عامل‌های تخصصی مهندسی
- تعریف manifest و قرارداد مستقل هر نقش؛
- شروع با آموزش عمران و استخراج/فهرست‌سازی نقشه، نه طراحی سازه خودکار؛
- خروجی با منبع، صفحه/جزئیات، واحد، فرضیات، عدم‌قطعیت و نیاز به بازبینی انسانی؛
- محاسبات فقط در ماژول‌های deterministic دارای تست مرجع؛
- تأیید مهندس واجد صلاحیت برای تصمیم‌های حساس.

**پایان کار:** benchmark مرجع و آزمون خطاهای ابعادی، واحد، تناقض نقشه و prompt injection موفق شوند.

### G. ارزیابی پروژه‌های متن‌باز GitHub
برای هر پروژه: مجوز، منشأ، commit ثابت، فعالیت نگهداری، وابستگی‌ها، آسیب‌پذیری‌ها، رفتار شبکه، sandbox، کیفیت تست، هزینه عملیاتی و سازگاری API ثبت شود.

نامزدها: OpenHands، Cline، OpenCode، Goose و ابزارهای تخصصی مرتبط. هیچ کد یا setup script خارجی روی میزبان اصلی اجرا نشود.

**پایان کار:** برای هر نامزد تصمیم مستند «استفاده»، «استفاده محدود»، «PoC بیشتر» یا «رد» ثبت شود.

### H. مستندات و انتشار
- همگام‌سازی DEVELOPMENT_STATUS، Architecture، README و Runbook با واقعیت کد؛
- ثبت SHA و CI برای هر ادعای تست؛
- نگهداری PRها به‌صورت Draft تا پایان gateهای لازم؛
- انتشار نسخه فقط بعد از آزمون استقرار و تأیید مالک.

## 5. ترتیب اجرای وابستگی‌ها

1. تثبیت وضعیت شاخه‌ها و ممیزی مسیرهای واقعی API؛
2. اتصال API مالک‌محور به صف و Worker؛
3. heartbeat، cancellation، recovery و idempotency؛
4. سرویس Worker مستقل و اتصال sandbox؛
5. امنیت deployment، proxy، secrets و backup/restore؛
6. provider round-trip و Android acceptance؛
7. NEEL AI Development Core؛
8. ارزیابی OSS و PoC؛
9. عامل‌های تخصصی و ابزارهای مهندسی؛
10. بازبینی نهایی، همگام‌سازی مستندات و تصمیم انتشار.

## 6. محدودیت‌های محیطی و مرز ادعا

موارد زیر صرفاً با تغییر کد GitHub قابل اثبات نیستند و به محیط واقعی و دسترسی مالک نیاز دارند:

- اجرای Bubblewrap روی Linux میزبان سازگار؛
- DNS، دامنه، TLS، firewall و reverse proxy واقعی؛
- کلید معتبر provider و round-trip واقعی؛
- تست روی دستگاه Android واقعی؛
- backup/restore در میزبان هدف؛
- ممیزی امنیتی مستقل و تأیید حرفه‌ای محاسبات مهندسی.

هیچ secret واقعی، رمز عبور، کلید provider یا داده شخصی نباید در GitHub commit یا issue قرار گیرد.

## 7. سیاست تغییرات

- همه تغییرات این مرحله در شاخه کاری و PR مستقل نگهداری می‌شوند.
- `main` و شاخه‌های قبلی بدون تغییر می‌مانند.
- PRهای موجود #1، #3، #4 و #5 به‌صورت خودکار merge یا retarget نمی‌شوند.
- هیچ استقرار production یا عملیات دارای اثر جانبی بدون تأیید صریح مالک انجام نمی‌شود.
- وضعیت هر قابلیت باید یکی از این‌ها باشد: طراحی‌شده، کدنویسی‌شده، تست‌شده در CI، تست‌شده روی میزبان واقعی، عملیاتی.


---

## 8. پیشرفت اجرایی ثبت‌شده در PR #6 — 2026-11-28

شاخه کاری `work/end-to-end-completion-v0.3` اکنون علاوه بر اسناد، یک مسیر واقعی ثبت و اجرای وظیفه را اضافه کرده است.

### پیاده‌سازی‌های افزوده‌شده
- صف پایدار اکنون `owner_id` و `project_id` را ذخیره می‌کند؛ migration برای DBهای قبلی در نظر گرفته شده است.
- API مرورگر `POST /api/v1/tasks` با نشست مالک، Origin، CSRF و quota مشترک مالک، وظیفه را با پاسخ `202 Accepted` در صف قرار می‌دهد.
- `GET /api/v1/tasks` فقط وظایف مالک واردشده را فهرست می‌کند؛ `GET /api/v1/tasks/{id}` وضعیت همان مالک را می‌دهد و `POST /api/v1/tasks/{id}/cancel` لغو را انجام می‌دهد.
- PWA اکنون فرم جداگانه ابزارهای اجرایی سرور دارد و تاریخچه وظایف را از API سرور می‌خواند؛ فرم برنامه‌ریز محلی قدیمی همچنان local-only است.
- سرویس مستقل `neel_core.worker_service` در Compose افزوده شده است؛ فقط `calculate` و `analyze_text` را از allowlist اجرا می‌کند.
- Worker Runtime هنگام اجرای handler heartbeat زمان‌بندی‌شده می‌فرستد؛ در صورت لغو/از دست‌رفتن lease، `cancel_event` را برای handlerهای تعاونی فعال می‌کند و نتیجه stale را commit نمی‌کند.
- سرویس Worker در شبکه خصوصی، بدون پورت عمومی، با read-only root filesystem و محدودیت منابع اجرا پیکربندی شده است.

### شواهد CI
- Head آزموده‌شده: `1ad170e7d9bf310c944b54ab1124c157240bff87`
- GitHub Actions: [run 46172302764](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46172302764)
- Python tests: **222 passed, 1 skipped**.
- PWA static checks: موفق.
- Compose validation، Docker build و Caddy validation: موفق.
- تست Bubblewrap واقعی همچنان به علت محدودیت user namespace میزبان CI Skip شده است.

### مواردی که هنوز انجام نشده‌اند
- در شاخه کاری PR #6، مسیر HMAC در Bridge یعنی `/v1/tasks` اکنون وظایف مجاز را به صف پایدار می‌فرستد و `/v1/tasks/status` وضعیت را با همان client scope برمی‌گرداند؛ این تغییر هنوز در شاخه امنیتی مبنا ادغام نشده است.
- Worker فعلی عمداً فقط عملیات محاسبه ساده و تحلیل متن را اجرا می‌کند؛ عامل‌های هوشمند و عملیات فایل/کد در این سرویس فعال نیستند.
- cancellation برای handlerهای طولانی تعاونی است؛ handler باید `context.cancel_event` را بررسی کند. عملیات دارای side effect همچنان ممنوع‌اند.
- Bubblewrap هنوز به Worker متصل نشده و اجرای واقعی sandbox روی میزبان سازگار اثبات نشده است.
- ProcessSupervisor اکنون فرایند والد سرویس Worker است و restart محدودشده فرایندهای فرزند را مدیریت می‌کند؛ health/metrics و آزمون عملیاتی روی میزبان هدف باقی است.
- تست Android، provider round-trip، TLS/DNS واقعی، backup/restore و production deployment هنوز انجام نشده‌اند.

این مرحله اتصال واقعی PWA → Task API → Queue → Worker → Task status را در سطح تست خودکار اثبات می‌کند؛ اما به معنی تأیید عملیاتی روی دستگاه یا میزبان تولید نیست.


## پیشرفت تکمیلی PR #6 — اتصال Bridge و ارزیابی OSS

- مسیر HMAC سرویس‌به‌سرویس `POST /v1/tasks` در صورت تزریق صف، عملیات allowlist شده را به PersistentTaskQueue می‌سپارد و پاسخ `202 Accepted` می‌دهد.
- شناسه وظیفه برای هر Bridge client به‌صورت hash مشتق می‌شود؛ owner scope نیز با شناسه client جداست.
- مسیر `POST /v1/tasks/status` با HMAC و nonce وضعیت همان client را برمی‌گرداند.
- replay/idempotency درخواست Bridge حفظ شده و تست‌های صف/وضعیت/تکرار اضافه شده‌اند.
- CI روی head `524d62dc3e03d60edc40bbe9db5e487eee0fbbde`، run [46172656806](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46172656806): **224 passed, 1 skipped**؛ PWA، Compose، Docker build و Caddy checks موفق.
- بررسی ایستای چهار پروژه OpenHands، Cline، OpenCode و Goose ثبت شد. تصمیم فعلی: OpenHands اولویت PoC، Cline گزینه دوم، OpenCode فقط در محیط ایزوله و Goose تا بلوغ oi-kit به تعویق افتد. هیچ پروژه خارجی نصب یا اجرا نشده است.
- Bubblewrap همچنان به Worker وصل نشده و آزمون واقعی آن روی میزبان سازگار باقی است.


## 9. نخستین محاسبه مهندسی متصل به صف — 2026-11-28

- عملیات `concrete_volume` فقط حجم هندسی منشور مستطیلی را از طول، عرض و ضخامت بر حسب متر محاسبه می‌کند.
- مسیر اجرایی: PWA → Task API یا Bridge HMAC → Queue → Worker → owner/client-scoped status.
- ورودی‌ها باید مثبت، finite و حداکثر ۱۰۰۰ متر باشند؛ فیلدهای اضافی و مقادیر نامعتبر رد می‌شوند.
- خروجی شامل مترمکعب، لیتر، ابعاد، فرضیات و برچسب نیاز به بازبینی مهندسی است.
- این محاسبه، متره نهایی یا طراحی سازه نیست؛ بازشوها، پرت، تغییر مقطع و ضوابط طراحی را لحاظ نمی‌کند.
- CI روی head `ae9d7034fe820056fb9fe1a5bbd0e5ae7a466fcc`، run [46173852475](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46173852475): **233 passed, 1 skipped**؛ تست PWA، Compose، Docker build و Caddy نیز موفق.
- تست Bridge امضاشده تا صف، اجرای Worker و دریافت نتیجه نیز اضافه و در CI موفق شد.


## 10. تفکیک پایگاه‌داده Worker از Bridge — 2026-11-28

- `BridgeStore` و `PersistentTaskQueue` در production اکنون دو فایل SQLite مستقل دارند.
- Worker فقط `neel_task_queue/worker.sqlite3` را mount می‌کند؛ فایل nonce/idempotency و جدول‌های Bridge در volume خصوصی state باقی می‌مانند.
- ProcessSupervisor childها از `QueueStore` استفاده می‌کنند و دیگر BridgeStore را در container Worker باز نمی‌کنند.
- CI روی run [46174373415](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46174373415) موفق شد: **234 تست موفق، 1 تست Skip**؛ تست‌های factory و queue نبود جدول‌های `used_nonces`، `requests` و `client_attempts` در DB صف را تأیید می‌کنند.
- برای استقرارهای قدیمی، backup و مهاجرت داده از volume مشترک قبلی الزامی است؛ هیچ مهاجرت خودکاری اجرا نمی‌شود.


- **QueueStore-only enforcement:** `PersistentTaskQueue` rejects `BridgeStore` at runtime. CI run [46174690723](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46174690723) passed with **235 passed, 1 skipped**, including the negative test that verifies this rejection.


- **QueueStore filesystem hardening:** CI run [46174877977](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46174877977) passed with **238 passed, 1 skipped**. Queue DB mode is checked as `0600`; outside-workspace and symlink paths are rejected. Compose CI enforces read-only root filesystems, dropped capabilities, no-new-privileges, Worker no-network, PID/CPU limits and noexec/nosuid tmpfs.


- **Runtime smoke:** GitHub Actions run [46175187321](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46175187321) started the API and Worker containers with disposable placeholder credentials. API health, Worker running state, `network_mode=none`, sole queue-volume mount, absence of Bridge/provider secrets in Worker env, and separation of Bridge/queue SQLite tables all passed. The job then removed its temporary containers and volumes. No production deployment or real provider call occurred.


- **Signed Bridge-to-Worker runtime proof:** run [46175407007](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46175407007) submitted a real HMAC-signed concrete-volume task to the live API container, received `202 Accepted`, observed the network-isolated Worker complete it, and retrieved the result through a separately signed Bridge status request: `4.0 m³ / 4000 L`. The job then cleaned up its temporary containers and volumes.


- **PWA runtime acceptance:** run [46175975431](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46175975431) verified login, session cookie, CSRF-protected task submission, isolated Worker execution and owner-scoped task listing. The PWA receives the completed `4.0 m³ / 4000 L` result; the Bridge-owned task is not visible in the PWA owner's list. PWA output is now Persian-formatted and cache version is `v14`.


- آخرین اجرای CI روی head مستندات: [46175975431](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46175975431)، شامل assertion صریح که فهرست وظایف PWA فقط وظیفه همان مالک را نشان می‌دهد.


- **CI hygiene:** latest full run [46176464848](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46176464848) also passed `git diff --check` against the PR base and `python -m compileall -q src tests`, in addition to the 238-test suite and live container checks.


## 11. بسته امنیت، پایداری Worker و همگام‌سازی PWA — 2026-11-29

این بخش وضعیت تغییرات شاخه کاندید PR #23 را ثبت می‌کند؛ تا زمان تأیید CI روی آخرین head و بازبینی نهایی، این موارد بخشی از نسخه منتشرشده یا `main` محسوب نمی‌شوند.

- Provider درخواست‌های دارای توکن را به Redirect دنبال نمی‌کند؛ قالب و اندازه پاسخ نیز اعتبارسنجی می‌شوند.
- اجرای `sandbox_python` در API و Worker به‌صورت پیش‌فرض خاموش است. Gateway در حالت خاموش پاسخ `503 sandbox_disabled` می‌دهد.
- Bridge قالب HMAC را پیش از مقایسه ثابت‌زمانی اعتبارسنجی می‌کند؛ nonce و idempotency همچنان در محدوده client نگه داشته می‌شوند.
- Worker هنگام shutdown، handler تعاونی را لغو می‌کند و وظیفه مالکیت‌شده را به صف بازمی‌گرداند؛ نتیجه بعد از shutdown commit نمی‌شود.
- Sandbox از process group برای توقف پردازش اصلی و فرزندان هنگام لغو یا timeout استفاده می‌کند؛ اجرای واقعی Bubblewrap روی میزبان سازگار همچنان نیازمند آزمون است.
- ProjectMemoryStore اکنون نام، نوع، توضیحات، وضعیت و زمان به‌روزرسانی پروژه را ذخیره می‌کند و برای DBهای قدیمی migration سازگار دارد.
- API پروژه، ساخت و به‌روزرسانی metadata را با مالکیت و CSRF کنترل می‌کند؛ PWA همگام‌سازی دستی metadata پروژه‌های فعال و بایگانی‌شده را انجام می‌دهد.
- README و متن رابط PWA با قابلیت‌های واقعی API هماهنگ شدند؛ وابستگی Google Fonts از CSS حذف شد تا با CSP فعلی تعارض نداشته باشد و cache shell به v15 ارتقا یافت.
- وضعیت CI این بسته پس از تغییرات metadata و PWA باید روی head جدید دوباره بررسی شود. اجرای واقعی Bubblewrap همچنان ممکن است در CI به علت محدودیت namespace به‌صورت Skip باقی بماند.


## 12. پشتیبان‌گیری رمزگذاری‌شده و بازیابی امن — 2026-11-29

- ماژول `neel_core.backup` اضافه شد؛ برای SQLite از Online Backup API استفاده می‌کند و فایل‌های خصوصی قرنطینه و audit را نیز در آرشیو قرار می‌دهد.
- آرشیو دارای manifest با SHA-256 است و خروجی عملیاتی فقط از طریق age و کلید عمومی recipient رمزگذاری می‌شود.
- ابزار restore ابتدا decrypt، مسیرهای آرشیو را ایمن‌سازی، hashها را بررسی و `PRAGMA quick_check` را روی DBها اجرا می‌کند.
- Restore فقط به پوشه staging خالی انجام می‌شود و هیچ مسیر یا volume زنده را بازنویسی نمی‌کند؛ انتقال نهایی باید با توقف سرویس و حفظ نسخه قبلی توسط اپراتور انجام شود.
- دستورهای backup و restore، مدیریت کلید age، volume mountها و زمان‌بندی میزبان در `docs/DEPLOYMENT_RELEASE_RUNBOOK.md` ثبت شده‌اند.
- این ابزار زمان‌بندی خودکار ایجاد نمی‌کند؛ systemd timer یا cron میزبان باید جداگانه تنظیم شود. کلید خصوصی age و volumeهای Caddy نیز خارج از این آرشیو هستند.
- تست‌های snapshot، بازیابی staging، بررسی دستکاری، رد symlink و جلوگیری از path traversal افزوده شده‌اند؛ CI روی head جدید باید اجرا شود.


## 14. چرخش و نگهداری محدود Audit Log — 2026-11-29

- Audit JSONL اکنون به‌صورت پیش‌فرض در ۱۰ MiB چرخش می‌کند و حداکثر پنج بخش قدیمی را نگه می‌دارد.
- در حالت WorkspaceGuard، جابه‌جایی فایل‌ها با directory descriptor و بدون دنبال‌کردن symlink انجام می‌شود؛ فایل فعال و بخش‌های چرخیده با مجوز خصوصی نگه داشته می‌شوند.
- Backup رمزگذاری‌شده اکنون فایل فعال و پنج بخش چرخیده audit را هم وارد آرشیو می‌کند.
- این کار رشد نامحدود فایل را کنترل می‌کند، اما به‌تنهایی audit tamper-proof، ارسال خارج از میزبان یا retention قانونی ایجاد نمی‌کند.
- تست‌های rotation، retention، مجوز فایل و rename descriptor-safe اضافه شده‌اند؛ CI روی head جدید باید اجرا شود.


## 15. کاهش خطای ارجاع Orchestrator فارسی — 2026-11-29

- واژه کوتاه «پی» دیگر به‌صورت substring جست‌وجو نمی‌شود؛ تطبیق آن با مرز واژه انجام می‌شود.
- درخواست‌هایی مانند «پیام من را خلاصه کن» نباید به عامل سازه ارجاع شوند، درحالی‌که «پی ساختمان را بررسی کن» همچنان به عامل سازه می‌رسد.
- این تغییر false-positive ساده را کاهش می‌دهد، اما Orchestrator همچنان keyword-based است و تفسیر معنایی کامل یا Agent Runtime اجرایی محسوب نمی‌شود.
- تست‌های مثبت و منفی فارسی افزوده شده‌اند؛ CI روی head جدید باید اجرا شود.
