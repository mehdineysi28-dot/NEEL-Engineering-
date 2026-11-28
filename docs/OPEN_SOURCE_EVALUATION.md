# ارزیابی پروژه‌های متن‌باز برای دستیار مهندسی | نیل

> تاریخ بررسی: 2026-11-28  
> روش: بررسی metadata، README، مجوز، manifest وابستگی و اسناد امنیتی/نمونه‌های رسمی در GitHub.  
> وضعیت: بررسی ایستا؛ هیچ پروژه‌ای نصب، build یا اجرا نشده و هیچ کدی وارد مخزن نیل نشده است.

## هدف و قواعد

هدف، استفاده از موتورهای آماده برای ساخت NEEL AI Development Core است؛ بدون واگذاری کنترل امنیت، مالکیت پروژه، تأیید عملیات و تاریخچه تغییرات به عامل خارجی.

برای هر نامزد باید این موارد بررسی شوند:
- هویت مخزن canonical، commit ثابت و وضعیت نگهداری؛
- مجوز پروژه و مجوز وابستگی‌های transitively installed؛
- معماری، زبان، API و هزینه ادغام؛
- ابزارهای shell/file/network و مدل تأیید عملیات؛
- sandbox واقعی در برابر تأیید صرفاً رابط کاربری؛
- نحوه مدیریت secret، prompt injection، MCP و telemetry؛
- امکان اجرای isolated و بازگرداندن diff بدون دسترسی به main یا اسرار نیل.

## خلاصه تصمیم

| پروژه | مجوز | زبان/شکل اصلی | تناسب با نیل | تصمیم |
|---|---|---|---|---|
| OpenHands Software Agent SDK | MIT | Python SDK + Agent Server | بالا؛ نزدیک‌ترین گزینه برای موتور عامل توسعه و workspace راه‌دور | **اولویت اول برای PoC ایزوله** |
| Cline | Apache-2.0 | TypeScript/Bun؛ SDK، CLI، IDE و Desktop | بالا برای ابزار توسعه و human-in-the-loop؛ هزینه ادغام TS در هسته Python | **اولویت دوم؛ آداپتور یا ابزار توسعه جداگانه** |
| OpenCode | MIT | TypeScript/Bun؛ CLI و Desktop | ابزار قدرتمند توسعه، اما خود پروژه صریحاً sandbox ندارد | **عدم استفاده به‌عنوان موتور اجرای امن؛ فقط ابزار اختیاری در VM/Container** |
| Goose / oi-kit | Apache-2.0 | Rust؛ CLI/Desktop و runtime قابل‌توسعه | معماری runtime جذاب و ACP/MCP؛ oi-kit هنوز Alpha و bindingهای Python محدودند | **تعویق؛ بازبینی مجدد پس از بلوغ API** |

## 1. OpenHands Software Agent SDK

- مخزن: https://github.com/OpenHands/software-agent-sdk
- commit بررسی‌شده در بازبینی اولیه: `4a2b9508e31c90e59145d1dd39368022465ceb6b`؛ بازبینی manifestها در `9a7967c029ced122953677112815438975011a86` (2026-11-28 18:00 UTC)
- مجوز: MIT
- نسخه بسته‌های SDK/Tools/Agent Server در manifest بررسی‌شده: `1.64.1`
- Python موردنیاز: `>=3.12`؛ با نسخه Python فعلی CI نیل سازگار است.
- رابط‌ها: Python، TypeScript client و REST/WebSocket Agent Server.
- workspace: محلی یا remote؛ نمونه رسمی DockerWorkspace و API/Kubernetes sandboxed workspace موجود است.

### شواهد فنی
- SDK اجزای Agent، Conversation، Tool و Workspace را جدا می‌کند.
- Agent Server API راه‌دور و مدیریت session/workspace را عرضه می‌کند.
- نمونه رسمی Docker sandbox و API sandboxed server وجود دارد.
- امنیت داخلی شامل SecurityRisk، SecurityAnalyzer، ConfirmationPolicy و redaction اسرار است؛ ابزارها می‌توانند قبل از اجرا در حالت WAITING_FOR_CONFIRMATION متوقف شوند.
- workflow امنیتی مخزن بررسی‌های supply-chain و dependency را انجام می‌دهد؛ این موضوع جای ممیزی مستقل کد را نمی‌گیرد.

### ریسک‌ها و هزینه ادغام
- وابستگی‌ها گسترده‌اند: FastMCP، LiteLLM، Pydantic، Tree-sitter، WebSockets و ابزارهای متعدد.
- Agent Server به Docker و اجزای زیرساختی جدا نیاز دارد.
- تأیید داخلی OpenHands نباید جای ApprovalAuthority و approval gate نیل را بگیرد.
- نباید Docker socket میزبان یا دسترسی به workspace اصلی به عامل داده شود.
- نسخه و image باید به commit ثابت pin شوند؛ استفاده از `latest` ممنوع.

### تصمیم
**نامزد اول برای PoC.** ابتدا SDK و DockerWorkspace در محیط آزمایشی مستقل بررسی شوند؛ نه در سرویس اصلی نیل. آداپتور نیل باید مالکیت Task، تأیید مالک، AuditLog و مسیرهای مجاز را کنترل کند.

### بازبینی تکمیلی manifest و runtime — commit `9a7967c029ced122953677112815438975011a86`

- هر چهار بسته `openhands-sdk`، `openhands-agent-server`، `openhands-tools` و `openhands-workspace` در manifest بررسی‌شده نسخه `1.64.1` و نیازمندی Python `>=3.12` دارند؛ با Python 3.12 فعلی نیل از نظر نسخه پایه سازگارند.
- SDK وابستگی‌های مستقیمی مانند FastMCP، LiteLLM، Pydantic، Tree-sitter و WebSockets دارد.
- Agent Server علاوه بر SDK/Tools به Docker SDK، FastAPI، OpenAI client، SQLAlchemy، Uvicorn و WebSockets وابسته است؛ بنابراین صرفاً یک کتابخانه سبک قابل‌افزودن به Worker فعلی نیست.
- Workspace package به Agent Server وابسته است و پشتیبانی Kubernetes Agent Sandbox را به‌صورت optional extra ارائه می‌کند.
- Tools package شامل ابزارهایی مانند browser-use، libtmux، psutil و Tree-sitter است؛ باید فقط مجموعه ابزارهای موردنیاز فعال شود و بقیه سطح حمله بررسی شوند.
- مجوز مخزن در فایل LICENSE برابر MIT است.
- پیکربندی ریشه از `uv` workspace، محدودیت نسخه و `exclude-newer = 7 days` استفاده می‌کند؛ این‌ها کنترل زنجیره تأمین مفیدی‌اند اما جای SBOM کامل، اسکن OSV/CVE و ممیزی وابستگی‌های transitive را نمی‌گیرند.

**نتیجه معماری:** Agent Server باید روی محیط جداگانه با runtime کانتینری خودش اجرا شود. نصب آن در image اصلی NEEL یا دادن Docker socket به Worker فعلی توصیه نمی‌شود. برای PoC، dependency lock و image digest باید ثابت و سطح ابزارها حداقلی شود.


## 2. Cline

- مخزن: https://github.com/cline/cline
- commit بررسی‌شده: `d92f9393acec3f7f6d8b2bdf59f2c7e1d23ccb87`
- مجوز: Apache-2.0
- شکل محصول: SDK، CLI، VS Code extension، Desktop و JetBrains plugin.
- stack اصلی: TypeScript و Bun؛ manifest ریشه Bun `1.4.2` و Node.js `>=22` را مشخص می‌کند.
- قابلیت‌های مستندشده: اجرای command، ویرایش فایل، مرور وب، MCP و human-in-the-loop approval.

### ریسک‌ها و هزینه ادغام
- وابستگی به stack جداگانه TypeScript/Bun، مدیریت مدل و UI.
- مجوز ابزار و approval باید به‌صورت دقیق در CLI/SDK و حالت‌های auto-approve بررسی شود.
- وجود approval در رابط به‌تنهایی containment سیستم‌عامل را اثبات نمی‌کند.
- سیاست امنیتی Cline اعلام می‌کند پشتیبانی امنیتی فعال عمدتاً روی آخرین minor release متمرکز است.

### تصمیم
**اولویت دوم.** برای مقایسه SDK و ACP و احتمالاً استفاده به‌عنوان ابزار توسعه اختیاری مناسب است؛ فعلاً موتور اصلی NEEL AI Development Core نشود. PoC باید با دسترسی محدود و محیط جدا اجرا شود.

## 3. OpenCode

- مخزن: https://github.com/anomalyco/opencode
- branch/commit بررسی‌شده: `dev` / `cc0677159ed1b2b5014d35a88bf51748fcc373b1`
- مجوز: MIT
- نسخه package manifest بررسی‌شده: `2.4.1`
- stack: TypeScript/Bun؛ CLI، Desktop، agentها و subagentها.

### نکته امنیتی تعیین‌کننده
فایل رسمی SECURITY.md صریحاً می‌گوید:
- OpenCode agent را sandbox نمی‌کند.
- permission system فقط برای آگاه‌سازی و درخواست تأیید کاربر است، نه isolation امنیتی.
- برای isolation واقعی باید OpenCode داخل Docker یا VM اجرا شود.
- Server mode بدون تنظیم رمز عبور، unauthenticated اجرا می‌شود.

### تصمیم
**رد به‌عنوان runtime اصلی یا اجرای مستقیم روی میزبان نیل.** فقط می‌توان آن را در یک VM/Container یک‌بارمصرف و با داده غیرحساس به‌عنوان ابزار کمکی توسعه آزمایش کرد. اگر چنین محیطی در دسترس نباشد، هیچ PoC اجرایی انجام نشود.

## 4. Goose و oi-kit

- مخزن canonical فعلی: https://github.com/aaif-goose/goose
- مخزن قدیمی `block/goose` به مخزن AAIF منتقل شده است؛ از این پس فقط canonical repository بالا بررسی شود.
- commit بررسی‌شده: `c546eaa1cd02696e4cd628e203df51429e158175`
- مجوز: Apache-2.0
- Rust toolchain اعلام‌شده در Cargo workspace: `1.95.0`
- معماری: oi-kit اجزای Rust برای ساخت agent runtime؛ Goose برنامه کامل CLI/Desktop بر پایه آن است.
- پروتکل‌ها و ابزارها: MCP و ACP.
- وضعیت اعلام‌شده: oi-kit در Alpha است؛ bindingهای Python و Kotlin فعلاً پوشش محدودتری نسبت به runtime کامل Rust دارند.

### ریسک‌ها و هزینه ادغام
- پیوند دادن Rust runtime به هسته Python نیل به adapter/FFI یا ACP نیاز دارد.
- SECURITY.md خود پروژه خطر prompt injection و اجرای اقدامات محلی را برجسته می‌کند و VM/Container، محدودسازی privilege، تأیید انسانی و بازبینی MCP را توصیه می‌کند.
- بلوغ Alpha و تغییرات سریع API باید در هزینه نگهداری لحاظ شوند.

### تصمیم
**فعلاً تعویق.** پس از تثبیت API و adapterهای ACP، مقایسه مجدد انجام شود. برای PoC احتمالی، فقط از طریق ACP و sandbox مستقل.

## معماری پیشنهادی برای ادغام با نیل

هیچ‌یک از این پروژه‌ها نباید مالک policy یا workspace اصلی نیل شوند. الگوی پیشنهادی:

`NEEL TaskEngine → NEEL ApprovalAuthority → isolated agent adapter → ephemeral workspace → tests → diff → NEEL AuditLog → owner approval`

قواعد:
1. عامل خارجی فقط یک workspace موقت با snapshot محدود دریافت کند.
2. هیچ secret اصلی، توکن GitHub، کلید provider یا Docker socket به agent داده نشود.
3. شبکه به‌صورت deny-by-default باشد؛ فقط endpointهای ضروری allowlist شوند.
4. MCP serverها و toolها پیش از فعال‌سازی بررسی و allowlist شوند.
5. عملیات write/delete/push/merge/deploy از مسیر approval مستقل نیل عبور کنند.
6. نتیجه عامل ابتدا diff و test report باشد؛ نه commit یا merge خودکار.
7. همه نسخه‌ها و container imageها به digest/commit ثابت pin شوند.
8. آزمون prompt injection، path traversal، symlink، exfiltration، command escape، timeout و resource exhaustion لازم است.

## PoC مرحله بعد: OpenHands

### گام صفر — بدون اجرای کد خارجی
- pin کردن commit و image؛
- استخراج SBOM و مجوزهای transitive؛
- اسکن CVE/OSV و بررسی زنجیره تأمین؛
- بررسی تنظیمات network، filesystem، secret و user privileges؛
- بازبینی Dockerfile و Agent Server entrypoint.

### گام یک — آزمایش ایزوله
- محیط جدا از Docker daemon سرویس اصلی نیل؛
- workspace یک‌بارمصرف با fixture غیرحساس؛
- فقط خواندن پروژه نمونه و تولید گزارش؛
- سپس ایجاد patch در workspace آزمایشی؛
- اجرای تست و دریافت diff؛
- آزمون عدم دسترسی به host، فایل‌های دیگر و شبکه غیرمجاز.

### گام دو — آداپتور
- تعریف interface مستقل `AgentBackend`؛
- نگاشت Task/Events/Result به NEEL Core؛
- حفظ مالکیت، approval و audit در نیل؛
- عدم فعال‌سازی ابزارهای side-effect تا تکمیل آزمون‌های امنیتی.

### معیار پذیرش
PoC تنها وقتی پذیرفته شود که همه آزمون‌های isolation، ownership، approval، audit، idempotency، timeout و cleanup موفق شوند و وابستگی اجباری به سرویس پولی خاص ایجاد نکند.

## وضعیت نهایی

- **OpenHands:** اولویت PoC؛ هنوز اجرا یا ادغام نشده.
- **Cline:** نامزد جایگزین/مکمل برای مقایسه SDK و ACP.
- **OpenCode:** فقط ابزار اختیاری داخل محیط ایزوله؛ نه sandbox و نه runtime اصلی.
- **Goose:** تعویق به دلیل Alpha بودن oi-kit و هزینه adapter Rust/Python.

این بررسی ایستا است، نه ممیزی امنیتی مستقل. هیچ کد خارجی در مخزن نیل کپی یا اجرا نشده و هیچ اتصال یا نصب انجام نشده است.


---

## تصمیم معماری تکمیلی برای OpenHands در کنار Worker امن نیل — 2026-11-28

### چرا OpenHands نباید داخل Worker فعلی نصب شود؟
Worker فعلی عمداً `network_mode: none` دارد، فقط volume صف را می‌بیند و هیچ `.env` یا کلید provider دریافت نمی‌کند. این محدودیت باید حفظ شود. OpenHands SDK/Agent Server برای اجرای عامل و ارتباط با مدل به runtime/workspace و در بسیاری از سناریوها دسترسی کنترل‌شده به provider نیاز دارد؛ بنابراین قراردادن آن در همان Worker یا بازکردن شبکه Worker، مرز امنیتی فعلی را تضعیف می‌کند.

### معماری پیشنهادی
`NEEL TaskEngine + ApprovalAuthority → NEEL Development Dispatcher → authenticated private gateway → isolated OpenHands Agent Server → disposable Docker/Kubernetes workspace`

- Worker فعلی فقط عملیات deterministic و allowlist شده را نگه می‌دارد.
- Agent Server در محیط/ماشین جدا اجرا می‌شود؛ Docker socket میزبان اصلی نیل به آن یا به Worker داده نمی‌شود.
- ارتباط نیل با Agent Server از gateway داخلی با احراز هویت سرویس‌به‌سرویس و مجوز محدود انجام می‌شود.
- دسترسی Agent Server به مدل از مسیر egress کنترل‌شده و مقصدهای allowlist شده تأمین می‌شود؛ workspace عامل نباید به کلید provider دسترسی داشته باشد.
- هر مأموریت در workspace یک‌بارمصرف و با snapshot حداقلی از فایل‌های مجاز اجرا می‌شود.
- خروجی عامل فقط گزارش، تست و diff است؛ ذخیره/اعمال patch در مخزن اصلی، push، merge و deploy از اختیار عامل خارج است.
- نتیجه به NEEL برمی‌گردد تا schema، مالکیت پروژه، تست‌ها و approval مستقل نیل را طی کند.

### توالی PoC و معیار توقف
1. **Static intake:** تثبیت commit و image digest، استخراج SBOM، بررسی مجوز وابستگی‌ها و اسکن CVE/OSV؛ بدون اجرای setup script خارجی.
2. **Read-only trial:** fixture غیرحساس، workspace موقت و فقط خواندن/گزارش؛ بدون دسترسی به repository اصلی.
3. **Patch trial:** تولید patch در workspace دورریختنی، اجرای تست و بازگرداندن diff؛ بدون push یا merge.
4. **Adapter trial:** اتصال از طریق gateway محدود و ثبت eventها در NEEL AuditLog؛ تأیید مالک برای هر تغییر قابل اعمال.
5. **Acceptance:** تست ownership، prompt injection، path traversal، symlink، network egress، secret exfiltration، timeout، cancellation، resource exhaustion و cleanup باید موفق شوند.

**تصمیم فعلی:** OpenHands همچنان نامزد اول PoC است، اما تا آماده‌شدن محیط Agent Server جدا و gateway محدود، هیچ نصب یا اجرای آن در سرویس فعلی نیل انجام نمی‌شود. این تصمیم مانع از بازکردن شبکه یا دادن اسرار به Worker می‌شود.
