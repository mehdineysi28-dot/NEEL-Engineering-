# فهرست ابزارها و پروژه‌های متن‌باز منتخب برای NEEL

> وضعیت این سند: فهرست بازیابی‌شده از گفتگوی انتخاب ابزارها؛ هنوز به معنی تأیید امنیت، سازگاری، مجوز یا انتقال سورس نیست.
> تعداد مورد انتظار در گفتگوی قبلی ۲۸ پروژه اعلام شده بود؛ در حال حاضر ۲۷ نام با اطمینان بازیابی شده و نام مورد بیست‌وهشتم باید از تاریخچه کامل‌تر استخراج شود. نامی حدسی اضافه نشده است.

## هدف
این فهرست برای ارزیابی و ادغام مرحله‌ای قابلیت‌های متن‌باز در پروژه موجود «دستیار مهندسی | NEEL Engineering» است. پروژه جدید ساخته نمی‌شود و هسته NEEL مستقل از هر ابزار و ارائه‌دهنده باقی می‌ماند.

## فهرست بازیابی‌شده

| ردیف | دسته | پروژه | مخزن رسمی / منبع | وضعیت |
|---:|---|---|---|---|
| 1 | عامل توسعه و برنامه‌نویسی | OpenHands | https://github.com/All-Hands-AI/OpenHands | نیازمند ارزیابی |
| 2 | ارکستراسیون عامل‌ها | LangGraph | https://github.com/langchain-ai/langgraph | نیازمند ارزیابی |
| 3 | ارکستراسیون عامل‌ها | CrewAI | https://github.com/crewAIInc/crewAI | نیازمند ارزیابی |
| 4 | عامل‌های سبک | smolagents | https://github.com/huggingface/smolagents | نیازمند ارزیابی |
| 5 | پایگاه داده برداری | Qdrant | https://github.com/qdrant/qdrant | نیازمند ارزیابی |
| 6 | بازیابی و مدیریت دانش | LlamaIndex | https://github.com/run-llama/llama_index | نیازمند ارزیابی |
| 7 | پردازش اسناد | Docling | https://github.com/docling-project/docling | نیازمند ارزیابی |
| 8 | OCR | PaddleOCR | https://github.com/PaddlePaddle/PaddleOCR | نیازمند ارزیابی |
| 9 | تبدیل گفتار به متن | Whisper | https://github.com/openai/whisper | نیازمند ارزیابی |
| 10 | تبدیل گفتار به متن محلی | whisper.cpp | https://github.com/ggml-org/whisper.cpp | نیازمند ارزیابی |
| 11 | گفتار و صوت | sherpa-onnx | https://github.com/k2-fsa/sherpa-onnx | نیازمند ارزیابی |
| 12 | تبدیل متن به گفتار | Piper | https://github.com/rhasspy/piper | نیازمند ارزیابی |
| 13 | اتوماسیون مرورگر | Browser Use | https://github.com/browser-use/browser-use | نیازمند ارزیابی |
| 14 | اتوماسیون مرورگر و تست | Playwright | https://github.com/microsoft/playwright | نیازمند ارزیابی |
| 15 | توسعه اپلیکیشن چندسکویی | Capacitor | https://github.com/ionic-team/capacitor | نیازمند ارزیابی |
| 16 | اجرای مدل محلی | llama.cpp | https://github.com/ggml-org/llama.cpp | نیازمند ارزیابی |
| 17 | اجرای مدل و استنتاج | ONNX Runtime | https://github.com/microsoft/onnxruntime | نیازمند ارزیابی |
| 18 | CAD و مدل‌سازی | FreeCAD | https://github.com/FreeCAD/FreeCAD | نیازمند ارزیابی |
| 19 | داده‌های BIM و IFC | IfcOpenShell | https://github.com/IfcOpenShell/IfcOpenShell | نیازمند ارزیابی |
| 20 | تحلیل سازه | OpenSees | https://github.com/OpenSees/OpenSees | نیازمند ارزیابی |
| 21 | تحلیل اجزای محدود | CalculiX | https://github.com/Dhondtguido/CalculiX | نیازمند ارزیابی |
| 22 | GIS و اطلاعات مکانی | QGIS | https://github.com/qgis/QGIS | نیازمند ارزیابی |
| 23 | اتوماسیون گردش‌کار | n8n | https://github.com/n8n-io/n8n | نیازمند ارزیابی |
| 24 | اجرای گردش‌کار پایدار | Temporal | https://github.com/temporalio/temporal | نیازمند ارزیابی |
| 25 | مشاهده‌پذیری و رصد عامل‌ها | Langfuse | https://github.com/langfuse/langfuse | نیازمند ارزیابی |
| 26 | ایزوله‌سازی اجرای کد | gVisor | https://github.com/google/gvisor | نیازمند ارزیابی |
| 27 | ماشین مجازی سبک ایزوله | Firecracker | https://github.com/firecracker-microvm/firecracker | نیازمند ارزیابی |

## روش ادغام مورد انتظار

برای هر پروژه، پیش از هر انتقال یا نصب باید این موارد بررسی و ثبت شود:

1. مخزن رسمی، مالک، آخرین انتشار و وضعیت نگهداری.
2. مجوز نرم‌افزار و تعهدات توزیع/استفاده تجاری.
3. زبان، سیستم‌عامل، معماری CPU، وابستگی‌ها و اندازه.
4. امکان اجرا روی Android، Linux، سرور یا محیط توسعه GitHub Actions، متناسب با کاربرد.
5. نیاز اینترنت، دانلود مدل، سرویس ابری، API یا Provider و هزینه احتمالی.
6. سطح دسترسی، سطح حمله، مجوزهای فایل/شبکه و تهدیدهای زنجیره تأمین.
7. هم‌پوشانی با قابلیت‌های موجود NEEL؛ از افزودن قابلیت تکراری خودداری شود.
8. آزمون مستقل، شواهد اجرا، محدودیت‌ها و تصمیم پذیرش/رد.

## سیاست انتقال سورس

- «ثبت در فهرست» با «انتقال سورس»، «نصب»، «اتصال» یا «آماده‌به‌کار بودن» یکسان نیست.
- از هر پروژه فقط اجزای لازم و قابل‌استفاده، با رعایت مجوز و وابستگی‌ها، منتقل یا به‌صورت dependency/submodule ارجاع داده شود؛ کپی کامل همه مخازن به‌صورت پیش‌فرض مجاز یا مطلوب فرض نشود.
- نسخه/commit دقیق، checksum، مجوز و منشأ هر کد خارجی ثبت شود.
- هیچ کد خارجی بدون بررسی امنیتی و مجوز وارد مسیر اجرایی حساس نشود.
- ابزارها از طریق adapter/interface به NEEL متصل شوند؛ هسته NEEL به یک ابزار یا Provider قفل نشود.
- برای قابلیت اجرای کد، فقط sandbox واقعی و اثبات‌شده، شبکه غیرفعال، منابع محدود و fail-closed پذیرفته است؛ اجرای کد تولیدشده روی میزبان GitHub Actions ممنوع است.
- هیچ سرویس پولی، API پولی، اشتراک یا هزینه‌ای بدون تأیید صریح مالک فعال نشود.
- هیچ merge، deploy، تغییر main یا اقدام بیرونی حساس بدون تأیید مالک انجام نشود.

## اولویت پیشنهادی بررسی

1. ابتدا ابزارهای لازم برای Runtime امن و توسعه مستقل: OpenHands، LangGraph، smolagents، Playwright، gVisor و Firecracker.
2. سپس لایه مدل محلی، حافظه و دانش: llama.cpp، ONNX Runtime، Qdrant و LlamaIndex.
3. سپس ورودی/خروجی چندرسانه‌ای: Whisper، whisper.cpp، sherpa-onnx، Piper، Docling و PaddleOCR.
4. سپس گردش‌کار و مشاهده‌پذیری: Temporal، n8n و Langfuse.
5. سپس ابزارهای تخصصی عمران: FreeCAD، IfcOpenShell، OpenSees، CalculiX و QGIS.
6. Capacitor برای مسیر اپلیکیشن چندسکویی بررسی شود.

این ترتیب صرفاً اولویت ارزیابی است، نه تصمیم قطعی برای نصب همه موارد. امکان‌سنجی، منابع سخت‌افزاری و امنیت باید پیش از پذیرش هر مورد تأیید شود.

## وضعیت فعلی ثبت
- نام‌های بازیابی‌شده: ۲۷
- تعداد مورد انتظار در گفتگوی قبلی: ۲۸
- نام مورد باقی‌مانده: در انتظار بازیابی؛ عمداً حدس زده نشده
- سورس کامل منتقل‌شده بر اساس این سند: هیچ‌کدام تأیید نشده
- اتصال عملیاتی ابزارها به هسته: هیچ‌کدام با این سند اثبات نمی‌شود
- شاخه ثبت: `feature/neel-independent-developer-runtime-v0.1`
