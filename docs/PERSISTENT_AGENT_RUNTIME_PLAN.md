# طرح پیاده‌سازی عامل اجرایی پایدار NEEL

تاریخ: 2026-11-29  
وضعیت: طرح معماری بر پایه ممیزی مخزن؛ هنوز پیاده‌سازی یا استقرار نشده است.

## 1. هدف و مرز این طرح

هدف، اجرای مأموریت‌های چندمرحله‌ای توسعه در میزبان روشن و پایدار است؛ به‌گونه‌ای که قطع ارتباط گوشی یا بسته‌شدن ChatGPT باعث از دست رفتن صف و نقطه پیشرفت نشود. این طرح تضمین نمی‌کند که یک نشست ChatGPT هشت ساعت باز بماند؛ اجرای ادامه‌دار بر عهده سرویس NEEL روی میزبان است.

محدوده نسخه نخست: ممیزی مخزن، تولید patch در workspace اختصاصی، اجرای تست‌های allowlist‌شده، ساخت diff و گزارش، و توقف برای تأیید مالک پیش از هر اثر جانبی بیرونی. Merge به main، حذف داده اصلی و استقرار production خارج از محدوده‌اند.

## 2. دارایی‌های موجود که باید دوباره استفاده شوند

بررسی شاخه `fix/neel-orchestrator-guard-v1.4` و PR #34 نشان می‌دهد:

- `PersistentTaskQueue` در `worker_queue.py`: صف SQLite پایدار، lease، heartbeat، fencing token، retry محدود، مالک/پروژه، لغو و وضعیت task را فراهم می‌کند. تحویل آن at-least-once است؛ بنابراین هر handler دارای اثر جانبی باید idempotent باشد.
- `WorkerRuntime` و `ProcessSupervisor`: اجرای handlerهای allowlist‌شده، تمدید lease، cancellation و restart محدود را فراهم می‌کنند.
- `development_core.py`: چرخه دامنه‌ای inspect → patch → test → diff → owner decision را تعریف می‌کند؛ خودش عمداً اجرا، ذخیره‌سازی یا اعمال patch انجام نمی‌دهد.
- `agent_registry.py`: manifest عامل‌ها را با ابزارهای deny-by-default اعتبارسنجی می‌کند؛ اجرای عامل یا مدل را انجام نمی‌دهد.
- `orchestrator.py`: در وضعیت فعلی فقط برنامه پیشنهادی واژگانی تولید می‌کند و `execution_ready=false` باقی می‌ماند.
- `BubblewrapSandbox`: آداپتر اجرای Python محدود را دارد، اما اجرای واقعی namespace روی میزبان مقصد هنوز اثبات نشده و پرچم‌های sandbox باید خاموش بمانند.
- `docker-compose.yml`: سرویس‌های neel، worker و caddy با restart policy و volumeهای پایدار تعریف شده‌اند؛ Worker از شبکه جداست و فقط صف را mount می‌کند.

نتیجه: زیرساخت پایه صف/Worker موجود است؛ شکاف اصلی، runtime هماهنگ‌کننده توسعه، persistence چرخه توسعه، آداپتور مدل/ابزار با مجوز محدود، و محیط میزبان دائمی است.

## 3. معماری پیشنهادی

### A. Mission Manager (جدید)
- API مأموریت: ثبت درخواست، مالک، پروژه، محدوده مجاز، سقف زمان/تلاش/هزینه و معیار پایان.
- تبدیل مأموریت به گام‌های کوچک و وابستگی‌دار؛ هر گام یک شناسه پایدار و idempotency key دارد.
- استفاده از صف پایدار موجود برای dispatch؛ از ساخت صف موازی دوم خودداری شود.
- ثبت checkpoint بعد از هر گام و بازیابی مأموریت‌های queued/running پس از restart.
- وضعیت مأموریت: `queued`, `planning`, `running`, `checkpointed`, `awaiting_owner`, `completed`, `failed`, `cancelled`, `blocked`.

### B. Development Runtime (جدید، متصل به قرارداد موجود)
- چرخه واقعی: inspect → plan → patch → test → diff → await_owner.
- ابتدا فقط یک workspace موقت و اختصاصی برای هر مأموریت/گام؛ هیچ نوشتن مستقیم در checkout اصلی یا شاخه main.
- هر artifact با مسیر نسبی نرمال‌شده، SHA-256، اندازه، commit مبنا و شناسه task ثبت شود.
- قبل از اجرای تست، patch و مسیرهای تغییرکرده اعتبارسنجی شوند.
- در شکست تست: حداکثر retry محدود و بودجه‌دار؛ پس از اتمام بودجه، توقف با گزارش.
- approval فعلی فقط تصمیم مالک را در مدل دامنه ثبت می‌کند و patch را خودکار اعمال/commit/push نمی‌کند. این مرز باید حفظ شود تا workflow جداگانه و audit‌شده تصویب شود.

### C. Model/Tool Gateway (جدید)
- تماس با Provider فقط از سرویس هماهنگ‌کننده دارای egress محدود و secret اختصاصی انجام شود؛ نه از sandbox اجرای کد.
- کلید Provider در env/secret store میزبان بماند و هرگز به prompt، workspace، Worker بدون نیاز یا log وارد نشود.
- ابزارها با schema و allowlist ثابت ارائه شوند: read-only repo inspection، patch generation، test profileهای از پیش تعریف‌شده، diff/report.
- shell آزاد، نصب dependency دلخواه، دسترسی شبکه آزاد و دسترسی به secretها در نسخه اول ممنوع.
- بودجه token/هزینه، timeout، سقف خروجی و نرخ درخواست برای هر مأموریت اجباری باشد.

### D. Execution Sandbox
- اجرای کد/تست در کانتینر یا VM محدود و جدا از Coordinator؛ شبکه خاموش، root filesystem read-only، workspace موقت، بدون secret و بدون mount داده‌های مالک.
- Bubblewrap به‌تنهایی گواهی containment کامل نیست. روی میزبان واقعی باید namespace، filesystem، network، process، CPU، memory، PID، timeout و محدودیت syscall (seccomp یا معادل) آزمایش شوند.
- اگر پیش‌نیاز sandbox فراهم نیست، task باید fail-closed شود؛ هرگز به اجرای unsandboxed fallback نکند.
- Worker فعلی network_mode:none باقی بماند. اگر Coordinator نیاز به Provider دارد، سرویس جدا با egress محدود طراحی شود؛ به Worker اجرای کد شبکه داده نشود.

### E. Supervisor و Recovery
- اجرای سرویس مستقل `neel-agent-runtime` با restart policy توسط systemd یا Docker Compose.
- graceful shutdown، heartbeat، lease renewal، bounded restart/backoff، cancellation و dead-letter/final failure.
- در startup، reconcile صف و checkpointها؛ task دارای lease منقضی‌شده فقط با fencing token جدید قابل ادامه باشد.
- health/readiness جداگانه: process alive کافی نیست؛ اتصال DB، queue lag، workspace و provider readiness جدا گزارش شوند.
- لاگ ساختاریافته و بدون متن محرمانه، به‌علاوه audit trail برای تصمیم‌ها و ابزارها.

## 4. شناسایی میزبان؛ چون وضعیت زیرساخت مالک نامشخص است

پیش از هر استقرار، فقط discovery غیرمخرب اجرا شود و خروجی آن ثبت گردد:
1. آیا میزبان Linux دائماً روشن و قابل دسترس وجود دارد؟
2. معماری CPU، نسخه kernel، حافظه آزاد، فضای دیسک و Docker/Compose یا systemd چیست؟
3. آیا سرویس می‌تواند restart خودکار، volume پایدار و پشتیبان‌گیری خارج از میزبان داشته باشد؟
4. آیا outbound HTTPS برای Provider مجاز است و secret manager یا فایل env با مجوز محدود وجود دارد؟
5. آیا میزبان اجازه user namespace/Bubblewrap و کنترل‌های لازم را می‌دهد؟

گزینه‌ها:
- **VPS Linux مدیریت‌شده توسط مالک:** گزینه پیشنهادی برای سرویس دائمی، مشروط به دسترسی SSH، firewall، volume و backup.
- **کامپیوتر شخصی روشن:** مناسب PoC؛ وابسته به برق، اینترنت و sleep settings و برای سرویس قابل اتکا ضعیف‌تر.
- **GitHub Actions hosted runners:** فقط برای CI و jobهای محدود؛ runnerها موقتی‌اند و جایگزین daemon دائمی یا میزبان stateful نیستند.
- **پلتفرم میزبانی فعلی/Floot:** فقط پس از بررسی محدودیت process lifetime، persistent storage، outbound networking، secrets و امکان اجرای Docker/worker؛ بدون این شواهد به‌عنوان میزبان دائمی فرض نشود.

هیچ VPS یا سرویس پولی بدون تأیید جداگانه مالک خریداری یا فعال نشود.

## 5. مراحل تحویل

### مرحله 0 — Host discovery و baseline
- بررسی دسترسی‌های موجود و مستندات استقرار.
- ثبت commit مبنا، نسخه Python/Docker، منابع و محدودیت‌های میزبان.
- خروجی: `HOST_READINESS_REPORT.md`.
- Gate: میزبان واقعی یا تصمیم صریح برای انتخاب میزبان.

### مرحله 1 — Persistent mission state
- افزودن Mission Manager و ذخیره state/checkpoint با migration سازگار.
- تست crash/restart، duplicate enqueue، lease expiry، fencing، cancellation و owner/project isolation.
- هنوز هیچ اجرای کد مدل‌تولیدشده‌ای فعال نشود.

### مرحله 2 — Read-only development agent
- Provider adapter با egress محدود و بودجه.
- عامل فقط مخزن را بخواند، برنامه و گزارش تولید کند؛ هیچ patch یا اجرای کد نداشته باشد.
- تست prompt injection، داده نامطمئن و افشای secret.

### مرحله 3 — Patch workspace
- ایجاد patch در workspace موقت؛ path guard و hash artifact.
- هیچ نوشتن در working tree اصلی یا push خودکار.
- بازبینی diff و schema validation.

### مرحله 4 — Sandboxed tests
- test profileهای ثابت و محدود؛ اجرای تست فقط روی میزبان staging سازگار.
- تست escape برای فایل/شبکه/process و resource exhaustion.
- اگر هر کنترل شکست خورد، sandbox غیرفعال بماند.

### مرحله 5 — Owner review و Git workflow
- نمایش diff، گزارش تست و منشأ تغییرات.
- تأیید مالک به‌صورت رویداد امضاشده/قابل audit.
- در نسخه نخست، خروجی patch قابل دریافت/بازبینی باشد؛ commit/push فقط پس از طراحی مجوز جداگانه و محدود به branch اختصاصی.
- Merge به main و deploy همچنان نیازمند تأیید جداگانه و خارج از agent loop است.

### مرحله 6 — Operational hardening
- backup زمان‌بندی‌شده و restore drill واقعی، off-host retention، monitoring، alerting، TLS و Android acceptance.
- تست قطع برق/شبکه، پرشدن دیسک، provider timeout و restart مکرر.
- اعلام «پایدار» فقط پس از شواهد میزبان واقعی؛ CI سبز به‌تنهایی کافی نیست.

## 6. پیش‌فرض‌های امن نسخه اول

- یک مأموریت فعال در هر زمان؛ concurrency بیشتر بعد از آزمون منابع.
- سقف زمانی و بودجه هزینه برای هر مأموریت؛ سقف کلی روزانه.
- حداکثر 2 retry برای گام‌های idempotent، سپس توقف.
- شبکه برای sandbox صفر؛ Provider egress فقط در Gateway مجزا.
- ابزارهای deny-by-default و پروژه/مالک scoped.
- هیچ credential مربوط به GitHub با دسترسی admin یا repo-wide در runtime قرار نگیرد.
- هیچ حذف، merge، release، deployment، پرداخت یا تغییر production خودکار انجام نشود.
- همه خروجی‌های عامل و فایل‌های مخزن داده نامطمئن محسوب شوند؛ prompt یا فایل نمی‌تواند مجوز ابزار ایجاد کند.

## 7. معیار پذیرش

نسخه اول زمانی پذیرفته می‌شود که:
1. مأموریت پس از restart میزبان از آخرین checkpoint ادامه یابد و task تکراری اثر دوگانه نداشته باشد.
2. قطع گوشی/کلاینت اجرای سرویس میزبان را متوقف نکند.
3. cancellation و timeout واقعاً processهای فرزند را متوقف کنند.
4. sandbox نتواند به شبکه، secretها، فایل‌های میزبان یا داده پروژه‌های دیگر دسترسی یابد.
5. هر patch به commit مبنا، task، agent/model version، test report و SHA artifact قابل ردیابی باشد.
6. تا قبل از approval هیچ side effect خارجی رخ ندهد.
7. backup از میزبان جدا و restore drill موفق باشد.
8. health/alert مشخص کند سرویس زنده است، صف پیش می‌رود و مأموریت stuck نشده است.

## 8. وضعیت فعلی و تصمیم بعدی

این سند طرح پیاده‌سازی است؛ عامل اجرایی دائمی هنوز ساخته یا روی میزبان نصب نشده است. از آنجا که زیرساخت فعلی مالک نامشخص است، قدم بعدی درست، discovery غیرمخرب میزبان و انتخاب محل اجراست؛ نه فعال‌سازی sandbox یا provider به‌صورت حدسی.

تا زمان عبور از gateهای میزبان و امنیت، پرچم‌های `NEEL_ENABLE_SANDBOX_PYTHON` و `NEEL_REQUIRE_BUBBLEWRAP` باید صفر بمانند.
