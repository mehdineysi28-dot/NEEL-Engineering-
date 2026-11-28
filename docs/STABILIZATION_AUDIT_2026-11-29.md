# گزارش ممیزی و تثبیت فنی دستیار مهندسی | نیل

تاریخ: 2026-11-29  
شاخه بررسی‌شده: `fix/neel-orchestrator-guard-v1.4`  
HEAD بررسی‌شده: `4bda1b7c44f980cc3866821b61b41f1402e872ca`  
PR جاری: [#34](https://github.com/mehdineysi28-dot/NEEL-Engineering-/pull/34) — باز و Draft

## 1. شواهد قابل تأیید

آخرین CI کامل روی HEAD بالا، run [46191897260](https://github.com/mehdineysi28-dot/NEEL-Engineering-/actions/runs/46191897260) است:

- سه job با نتیجه success: `python-tests`، `pwa-static-checks` و `deployment-config-checks`.
- Python: **309 تست موفق، 1 تست Skip**.
- `compileall` و `git diff --check` موفق.
- ساخت و اجرای کانتینرهای آزمایشی API و Worker موفق.
- جداسازی شبکه Worker، volume صف و متغیرهای محیطی حساس بررسی شد.
- مسیر امضاشده Bridge → Queue → Worker → status موفق.
- مسیر PWA login → session → CSRF → Task API → Worker → task list موفق.
- Gateway احراز هویت‌شده در حالت Sandbox خاموش، پاسخ fail-closed مورد انتظار را برگرداند.
- اعتبارسنجی Caddy موفق.

**محدودیت مهم CI:** یک تست واقعی Bubblewrap به دلیل ممنوع بودن user namespace در میزبان GitHub Actions Skip است. بنابراین موفقیت CI به معنی اثبات containment سیستم‌عامل روی میزبان مقصد نیست.

## 2. تغییرات انجام‌شده در این دور

دو commit فقط روی شاخه کاری ثبت شدند:

1. `661fd6bd6f98d6d4aa9b4fffd4229a749b804f92` — ارتقای actionهای CI به نسخه‌های pin‌شده سازگار با Node 24:
   - `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1` (v7.0.1)
   - `actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` (v7.1.0)
2. `4bda1b7c44f980cc3866821b61b41f1402e872ca` — افزودن الگوهای `fix/**` و `security/**` به triggerهای push و pull_request تا شاخه‌های اصلاحی نیز CI را اجرا کنند.

این دو commit در `main` ادغام نشده‌اند.

## 3. وضعیت امنیت و پایداری

### موجود و تست‌شده در CI
- Worker جدا از API، با `network_mode: none`، root filesystem فقط‌خواندنی، حذف capabilityها و `no-new-privileges`.
- جداسازی volume صف از state و عدم دسترسی Worker به کلیدهای Bridge، Provider و رمز مالک.
- BubblewrapSandbox با allowlist اجرایی، workspace موقت، namespaceهای جداشده، محدودیت‌های prlimit و عدم fallback ناایمن.
- preflight در زمان startup، در صورت فعال‌سازی Sandbox.
- لغو وظیفه و توقف process group هنگام timeout/cancellation.
- backup SQLite با Online Backup API، manifest مبتنی بر SHA-256، رمزگذاری age و restore غیرمخرب به staging.
- چرخش audit log با سقف 10 MiB و حداکثر پنج segment قدیمی.

### عمداً غیرفعال یا نیازمند میزبان واقعی
- `NEEL_ENABLE_SANDBOX_PYTHON=0` و `NEEL_REQUIRE_BUBBLEWRAP=0` باید تا آزمون کامل میزبان حفظ شوند.
- اجرای واقعی Bubblewrap، آزمون عدم دسترسی به فایل‌های میزبان، شبکه و فرایندها باید روی Linux سازگار و بدون Skip انجام شود.
- seccomp/cgroups و محدودیت‌های عملیاتی میزبان هنوز باید بررسی و مستند شوند.
- restore واقعی روی مقصد مستقل و برنامه زمان‌بندی/retention خارج از میزبان هنوز انجام نشده است.

## 4. نقشه PRها و انتشار

- `main` روی commit `b09f267aa63be4e76a6a9953015bf4d1571a04a7` قرار دارد و در مقایسه با شاخه کاری، 496 commit عقب است؛ محتوای فعلی آن اسکلت مستنداتی است.
- PR #18 ادغام شده است.
- PR #19 باز و Draft است و شاخه Sandbox را نسبت به قرارداد Development Core ارائه می‌کند.
- PR #34 باز و Draft است و به‌عنوان لایه بعدی روی شاخه `feature/sandboxed-python-worker-v0.1` قرار گرفته است.
- PR #23 بسته و ادغام‌نشده است؛ پیش از هر تصمیم باید تغییرات آن با #34 مقایسه شوند، نه اینکه دوباره کورکورانه ادغام شود.
- متن PR #34 می‌گوید هدف آن integration candidate است، اما base ثبت‌شده GitHub برابر `feature/sandboxed-python-worker-v0.1` است؛ این ناهماهنگی باید پیش از release اصلاح شود.
- API فهرست شاخه‌ها `protected=false` گزارش کرده و endpoint قواعد Rulesets آرایه خالی برگردانده است. دسترسی اتصال فعلی به endpoint جزئیات branch protection رد شد؛ بنابراین وضعیت نهایی حفاظت شاخه‌ها باید از تنظیمات GitHub مالک تأیید شود.

**ممنوعیت‌های انتشار:** هیچ Merge به main، حذف داده اصلی، فعال‌سازی Sandbox روی میزبان واقعی یا استقرار Production در این دور انجام نشده است.

## 5. کارهای مسدودکننده بعدی

1. تأیید دستی Branch Protection برای `main` و شاخه‌های release؛ الزام PR review و status checks.
2. تعیین زنجیره نهایی PR #19 و #34 و مقایسه دقیق PR #23؛ سپس ساخت release candidate مستقل بدون ادغام خودکار به main.
3. آزمون Bubblewrap روی میزبان Linux سازگار، با تست‌های filesystem/network/process escape و ثبت kernel/configuration.
4. بازبینی کد Backup برای raceهای فایل‌سیستم و اجرای restore drill واقعی؛ تنظیم age identity، زمان‌بندی میزبان و off-host retention.
5. آزمون Android واقعی، TLS/DNS، provider round-trip با secretهای مالک و مانیتورینگ.
6. تکمیل NEEL AI Development Core از قرارداد فعلی به runtime واقعی چرخه inspect → patch → sandbox test → diff → owner approval.
7. تکمیل Agent Runtime و ابزارهای مهندسی؛ فعلاً تنها محاسبه مهندسی end-to-end موجود، حجم هندسی منشور مستطیلی بتن است.

## 6. معیار صدور گواهی آمادگی

هیچ قابلیت یا نسخه‌ای صرفاً به دلیل CI سبز «عملیاتی» اعلام نشود. هر مورد باید یکی از این وضعیت‌ها را داشته باشد: طراحی‌شده، کدنویسی‌شده، تست‌شده در CI، تست‌شده روی میزبان واقعی، عملیاتی. انتشار فقط پس از عبور از gateهای امنیتی، آزمون میزبان، بازیابی داده و تأیید مالک مجاز است.
