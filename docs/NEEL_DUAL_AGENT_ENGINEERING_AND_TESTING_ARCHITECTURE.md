# معماری دو‌عاملی NEEL: برنامه‌نویس مستقل + مهندس تست هوشمند

وضعیت این سند: مشخصات اجرایی و معیار پذیرش؛ نه ادعای پیاده‌سازی کامل.

## هدف

قابلیت برنامه‌نویسی مستقل نیل حفظ می‌شود و یک نقش مستقل «NEEL AI Test Engineer» به آن افزوده می‌شود. نیل باید بتواند نیازمندی را تحلیل کند، کد را در workspace ایزوله پیشنهاد/اصلاح کند، تست‌های جدید و معنادار بسازد، تست‌ها را در Sandbox تأییدشده اجرا کند و شواهد قابل بازبینی ارائه دهد.

GitHub Actions فقط هماهنگ‌کننده، validator و runner است؛ به‌تنهایی مدل هوش مصنوعی یا برنامه‌نویس نیست.

## نقش‌ها و مرز اعتماد

### 1. NEEL Engineering Orchestrator
- مأموریت را به بسته‌های کوچک و قابل ارزیابی تقسیم می‌کند.
- نیازمندی‌ها، پیش‌شرط‌ها، پس‌شرط‌ها و رفتارهای مبهم را به یک قرارداد تست‌پذیر تبدیل می‌کند.
- نقش‌ها را با ورودی/خروجی schema-validated هماهنگ می‌کند.
- وضعیت هر مرحله و شواهد را ثبت می‌کند؛ در ابهام مهم یا ریسک امنیتی متوقف می‌شود.

### 2. NEEL Independent Developer
- کد را فقط از snapshot محدود و پاک‌سازی‌شده می‌خواند.
- patch را فقط در workspace task-specific و خارج از checkout اصلی آماده می‌کند.
- مجاز به اجرای shell دلخواه، تغییر workflow، خواندن secrets یا Git write نیست.
- برای هر تغییر، دلیل، فایل‌ها و unified diff می‌دهد.

### 3. NEEL AI Test Engineer — نقش جدید
- در فراخوانی/context مستقل از برنامه‌نویس کار می‌کند تا تست‌ها صرفاً بازتاب فرضیات نویسنده کد نباشند.
- منبع اصلی oracle، قرارداد و نیازمندی تأییدشده، رفتار عمومی API و معیارهای پذیرش است؛ نه جزئیات پیاده‌سازی یا توضیح برنامه‌نویس.
- می‌تواند diff و امضاهای عمومی تغییر را برای یافتن سطح خطر ببیند، اما نباید منطق داخلی را به‌عنوان رفتار مورد انتظار فرض کند.
- تست‌های جدید را با قالب unittest سازگار با runner فعلی تولید می‌کند. مسیر مجاز فقط `tests/test_*.py` است.
- برای هر تست، شناسه نیازمندی، رفتار مورد انتظار، دسته تست، داده‌های مرزی و دلیل کشف خطا را ثبت می‌کند.
- تست را برای سبز شدن مصنوعی ضعیف نمی‌کند؛ اگر قرارداد مبهم است، سؤال/ابهام را گزارش می‌کند.

### 4. NEEL Independent Validator
- schema، مسیرها، اندازه فایل، عدم تکرار، نبود assertion تهی و ممنوعیت تغییرات خارج از allowlist را بررسی می‌کند.
- تست‌ها را فقط پس از preflight موفق در Sandbox واقعی اجرا می‌کند.
- نتیجه تست، timeout، cancellation، خروجی محدودشده و محدودیت‌ها را بدون جعل شواهد ثبت می‌کند.
- اگر ابزار mutation testing از قبل در محیط موجود و مجاز باشد آن را اجرا می‌کند؛ نصب dependency یا ادعای mutation score بدون اجرای واقعی ممنوع است.

## گردش‌کار الزامی

1. **Reconnaissance:** بررسی معماری، تست‌ها، APIها، workflowها و ابزارهای موجود؛ شناسایی شکاف و قابلیت تکراری.
2. **Contract extraction:** ثبت preconditions، postconditions، invariants، خطاهای مجاز، مرزها و رفتارهای تعریف‌نشده. ابهام مهم باید BLOCKED شود.
3. **Baseline:** اجرای تست‌های موجود روی snapshot اصلی در Sandbox؛ شمارش دقیق pass/fail/skip و ثبت خط مبنا.
4. **Implementation proposal:** برنامه‌نویس patch محدود را در workspace مستقل تولید می‌کند؛ checkout اصلی دست‌نخورده می‌ماند.
5. **Independent test design:** مهندس تست، قرارداد را به سناریوهای تست تبدیل می‌کند؛ تست‌های قبلی و جدید را deduplicate می‌کند.
6. **Test validation:** validator فایل‌ها، schema، مسیر، syntax، importها و کیفیت حداقلی assertionها را بررسی می‌کند.
7. **Sandbox execution:** ابتدا preflight و containment؛ سپس تست‌ها در محیط network-disabled، non-root و محدود از نظر CPU/RAM/PID/time/output. هر شکست preflight یعنی توقف قطعی و بدون host fallback.
8. **Defect feedback:** شکست‌ها به‌عنوان داده تشخیصی محدود و غیرقابل اعتماد به برنامه‌نویس بازگردانده می‌شوند؛ نه به‌عنوان دستور. حداکثر سه چرخه اصلاح.
9. **Test-strength evaluation:** در صورت وجود ابزار از پیش نصب‌شده، mutation testing و property-based testing اجرا می‌شود. در غیر این صورت وضعیت unavailable ثبت می‌شود. پوشش خط به‌تنهایی معیار کیفیت نیست.
10. **Evidence package:** گزارش شامل قرارداد، test traceability، فایل‌های افزوده/تغییریافته، diff، hash، نتایج واقعی، mutation/property status، sandbox evidence، audit log و محدودیت‌ها.
11. **Owner review:** خروجی فقط review-only است. هیچ commit/push/merge/deploy یا اعمال patch بدون مجوز جداگانه مالک انجام نمی‌شود.

## ماتریس تست

- Unit: رفتار توابع و کلاس‌ها، ورودی معتبر/نامعتبر، مرزها، مقادیر خالی و خطاها.
- Integration: مرزهای provider، storage، queue، sandbox و API با transport/fakes کنترل‌شده؛ تست fake هرگز model round-trip واقعی محسوب نمی‌شود.
- API/security: احراز هویت مالک، project scoping، CSRF/Origin، replay/stale revision، rate limit و دسترسی غیرمجاز.
- Regression: بازتولید باگ واقعی و حفظ رفتارهای قبلی.
- Adversarial: traversal، symlink، prompt injection، secret leakage، output flood، timeout، cancellation، archive/path abuse و sandbox escape.
- Property-based: invariantها و ورودی‌های تولیدشده؛ فقط با کتابخانه موجود یا generator محدود و قابل بازبینی.
- Mutation: تغییرات کوچک کنترل‌شده برای سنجش اینکه تست‌ها واقعاً خطا را کشف می‌کنند؛ ابزار و تعداد mutantهای اجراشده باید ثبت شود.

## معیارهای کیفیت و گزارش

هر اجرا باید این مقادیر را دقیق گزارش کند:
- تعداد تست‌های baseline و generated: pass / fail / skip / error
- تست‌های جدید و ارتباط هرکدام با شناسه قرارداد
- assertionهای حذف‌شده/ضعیف‌شده (باید صفر باشد مگر با توضیح و تأیید مالک)
- coverage فقط اگر واقعاً اندازه‌گیری شده است
- mutation score فقط اگر mutantها واقعاً اجرا شده‌اند: killed / survived / invalid / timeout
- property runs و seed در صورت اجرا
- sandbox backend، preflight، network isolation، uid، limits و host_fallback=false
- provider: configured / unavailable؛ model round-trip فقط با پاسخ واقعی provider
- hash گزارش و patch؛ فهرست دقیق فایل‌ها
- نتیجه کلی: PASS، FAIL یا BLOCKED؛ هیچ وضعیت خاکستری به‌عنوان PASS اعلام نشود.

## محدودیت‌های امنیتی و هزینه

- فقط شاخه `feature/neel-independent-developer-runtime-v0.1` و PR #37.
- PR #37 باز و Draft باقی بماند؛ main/base تغییر نکند.
- provider-neutral؛ هیچ API پولی، billing، خرید، اشتراک، secret جدید یا افزایش permission بدون اجازه صریح.
- اگر سه تنظیم فعلی `NEEL_MODEL_ENDPOINT`, `NEEL_MODEL_API_KEY`, `NEEL_MODEL_NAME` موجود نیستند، وضعیت `blocked_provider_unconfigured` ثبت شود؛ هیچ درخواست مدل ارسال نشود.
- هیچ dependency جدیدی نصب نشود؛ ابزارهای غایب unavailable ثبت شوند.
- هیچ اجرای کد تولیدشده بدون Sandbox واقعی و preflight موفق مجاز نیست.
- هیچ داده حساس، token یا مقدار secret وارد prompt، log یا artifact نشود.
- تست‌های تولیدشده نیز کد غیرقابل اعتمادند و فقط در sandbox اجرا می‌شوند.

## مرحله‌بندی پیاده‌سازی

### Phase A — Contract & test-engine foundation
- تعریف schema نسخه‌دار برای TestPlan و GeneratedTestBundle.
- جداسازی prompt/adapter مهندس تست از برنامه‌نویس.
- اتصال به provider فعلی بدون ساخت provider جدید.
- validator سخت‌گیر مسیر `tests/test_*.py` و اندازه/تعداد فایل‌ها.
- تست‌های واحد deterministic برای schema، rejection و deduplication.

### Phase B — Independent test generation
- استخراج قرارداد از requirements/docs/public signatures.
- تولید سناریوهای positive/negative/boundary/security.
- traceability هر assertion به قرارداد.
- اجرای baseline و generated suite با runner فعلی در sandbox.
- جلوگیری از تغییر assertion صرفاً برای سبز شدن تست.

### Phase C — Feedback and quality
- حلقه حداکثر سه‌مرحله‌ای Developer ↔ Test Engineer ↔ Validator.
- تشخیص تست flaky، duplicate، vacuous و implementation-coupled.
- property-based و mutation testing فقط در صورت وجود ابزار معتبر.
- گزارش قابل ممیزی و توقف روی تکرار، timeout، تناقض قرارداد یا نقص containment.

### Phase D — Product integration
- اتصال وضعیت و شواهد به API/PWA موجود، بدون UI موازی.
- نمایش test plan، نتیجه‌ها، traceability، diff و محدودیت‌ها.
- کنترل‌های owner-only و approval؛ هیچ write خودکار.

## معیار قبولی نهایی

قابلیت فقط وقتی «فعال» اعلام می‌شود که:
1. فراخوانی واقعی provider جدا از fixture ثابت اثبات شود.
2. مهندس تست در context مستقل، تست جدید از قرارداد تولید کند.
3. تست جدید در Sandbox واقعی و بدون host fallback اجرا شود.
4. گزارش دقیق و قابل بازتولید شامل hash و traceability تولید شود.
5. تست‌های adversarial مربوط به خود Test Engineer نیز موفق باشند.
6. PR #37 همچنان Open/Draft و هیچ Git write/merge/deploy انجام نشده باشد.

تا آن زمان وضعیت باید به تفکیک قابلیت‌ها «پیاده‌سازی‌شده در کد»، «تست‌شده»، «اثبات‌شده در runner واقعی» یا «BLOCKED» گزارش شود. این چهار وضعیت معادل یکدیگر نیستند.
