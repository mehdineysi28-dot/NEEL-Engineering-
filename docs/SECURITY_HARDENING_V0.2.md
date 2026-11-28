# گزارش سخت‌سازی امنیتی NEEL v0.2

## محدوده این تغییر
این تغییر روی شاخه مستقل `security/chat-bridge-hardening-v0.2` و بر مبنای شاخه یکپارچه `integration/neel-v0.1` ساخته شده است. این تغییرات هنوز merge نشده‌اند و استقرار production محسوب نمی‌شوند.

## اصلاحات انجام‌شده

### Chat API
- ثبت تلاش‌های ناموفق ورود اکنون با تراکنش `BEGIN IMMEDIATE` و بررسی سقف در همان تراکنش انجام می‌شود؛ تلاش‌های ورود موفق سهمیه شکست را مصرف نمی‌کنند.
- چرخش CSRF مقدار قبلی را به‌صورت hash و فقط برای حداکثر ۶۰ ثانیه نگه می‌دارد تا درخواست‌های هم‌زمان/تب‌های باز در فاصله refresh ناخواسته باطل نشوند؛ پس از آن توکن قبلی رد می‌شود.
- جدول sessions در نصب‌های قبلی با ستون nullable جدید به‌صورت migration سازگار به‌روزرسانی می‌شود.
- مسیرهای JSON فقط `application/json` را می‌پذیرند.

### NEEL Bridge
- برای هر claim درخواست یک fencing token تصادفی صادر می‌شود.
- بازیابی lease منقضی token جدیدی می‌سازد؛ ثبت نتیجه فقط با token مالک فعلی مجاز است. worker قدیمی پس از بازیابی نمی‌تواند نتیجه را overwrite کند.
- جدول requests به‌صورت migration با ستون‌های `owner_token` و `client_id` توسعه می‌یابد.
- پاسخ‌های idempotency تکمیل‌شده پس از ۳۰ روز پاک‌سازی می‌شوند؛ این پنجره فقط برای عملیات فعلیِ بدون اثر جانبی است و برای عملیات تغییردهنده وضعیت باید سیاست ماندگاری جداگانه تعریف شود.
- سهمیه هر کلاینت به ۶۰ درخواست احراز هویت‌شده در ۶۰ ثانیه محدود شده است.
- تعداد درخواست‌های pending هر کلاینت به ۱۰ محدود شده است.
- برای شمارش درخواست‌های pending ایندکس `(client_id, state)` اضافه شده است.
- مسیرهای POST فقط `application/json` می‌پذیرند.
- factory مستقل Chat API نیز قبل از ساخت storeها پوشه state را با مجوز خصوصی ۷۰۰ ایجاد/سخت‌سازی می‌کند؛ دیگر به اجرای قبلی Bridge factory وابسته نیست.
- ChatStore و ProjectMemoryStore نیز parent directory پایگاه‌داده را با WorkspaceGuard به ۷۰۰ محدود و فایل DB را با دسترسی descriptor-safe و مجوز ۶۰۰ ایجاد/باز می‌کنند؛ نوع فایل از روی descriptor بازشده بررسی می‌شود.

### Workspace، Sandbox و FileStore
- `WorkspaceGuard.ensure_directory` و `unlink_file` با directory descriptor و `O_NOFOLLOW` مسیرهای ساخت/حذف پوشه و فایل را بدون دنبال‌کردن symlink انجام می‌دهند.
- پوشه `.sandbox-work` با API descriptor-safe ساخته و مجوز ۷۰۰ می‌گیرد؛ symlink نهایی رد می‌شود.
- ورودی Sandbox حداکثر ۸ فایل، حداکثر ۲۰ MiB برای هر فایل و حداکثر ۴۰ MiB در مجموع می‌پذیرد.
- ذخیره، خواندن و حذف فایل‌های قرنطینه از مسیر descriptor-safe در پوشه objects عبور می‌کند.

### هسته تأیید مالک
- امضای تأیید اکنون به fingerprint canonical از `task_id`، عنوان، عملیات، payload و `requested_by` متصل است؛ تغییر محتوا با همان task ID تأیید قبلی را معتبر نمی‌کند.
- `ApprovalNonceStore` مصرف nonceها را در SQLite با `BEGIN IMMEDIATE` و قید یکتایی ذخیره می‌کند؛ replay protection بین restart و workerهای مختلف مشترک است.
- Factory مربوط به Bridge، پایگاه‌داده `approval-nonces.sqlite3` را داخل WorkspaceGuard می‌سازد؛ فایل با مجوز ۶۰۰ و پوشه state با مجوز ۷۰۰ محافظت می‌شود.
- Factory اصلی WSGI این ذخیره‌ساز پایدار را به `ApprovalAuthority` تزریق می‌کند؛ fallback حافظه‌ای فقط برای استفاده مستقل/تست باقی مانده و در مسیر production factory استفاده نمی‌شود.

## محدودیت و تفسیر امنیتی
- fencing فقط حق ثبت نتیجه را از worker منقضی‌شده می‌گیرد؛ side effect احتمالی را که پیش از fencing رخ داده rollback نمی‌کند. بنابراین عملیات دارای اثر جانبی تا طراحی idempotency در مقصد و آزمون چند worker مجاز نیستند.
- Bridge فعلی فقط عملیات محدود محاسبه و تحلیل متن را expose می‌کند؛ endpoint برنامه‌ریزی نیز فقط plan می‌سازد و `execution_ready=false` باقی می‌ماند.
- مصرف nonce در مسیر production از SQLite مشترک و تراکنشی استفاده می‌کند. اگر توسعه‌دهنده `ApprovalAuthority` را بدون تزریق `ApprovalNonceStore` بسازد، fallback حافظه‌ای فقط درون‌پردازه‌ای خواهد بود؛ این حالت برای production چند worker مناسب نیست.
- محدودیت نرخ داخل برنامه است و جایگزین محدودیت شبکه، firewall یا reverse proxy نیست.
- حفظ یک نسل CSRF برای سازگاری چند تب، فقط ۶۰ ثانیه بازه پذیرش token قبلی ایجاد می‌کند؛ توکن همچنان تصادفی، hash‌شده و وابسته به نشست است.
- ورود موفق از شمارنده شکست کم نمی‌شود؛ فقط شکست‌ها ثبت می‌شوند. ثبت شکست در برابر درخواست‌های هم‌زمان اتمیک است.

## آزمون‌های افزوده‌شده
- رقابت هم‌زمان ثبت تلاش ورود ناموفق.
- رقابت دو process مستقل در بازیابی lease مربوط به Bridge و رد تکمیل توسط fencing token قدیمی.
- پذیرش token قبلی CSRF پس از refresh نشست و رد آن پس از پایان پنجره ۶۰ ثانیه‌ای.
- رد Content-Type نامعتبر در Chat API و Bridge.
- رد تکمیل درخواست با fencing token قدیمی پس از بازیابی lease.
- سهمیه نرخ کلاینت و سقف درخواست‌های pending به‌صورت مستقل برای هر کلاینت.
- رد استفاده مجدد از تأیید مالک برای task دارای همان ID ولی payload/عملیات متفاوت.
- پایداری مصرف nonce تأیید مالک پس از restart، رقابت چند thread، دو نمونه Authority و چند process مستقل.
- سخت‌سازی مستقل parent directory و مجوز پایگاه‌داده ChatStore و ProjectMemoryStore.
- رد symlink در پوشه Sandbox و پوشه objects فایل‌ها، سقف مجموع فایل‌های ورودی و سخت‌سازی مستقل factory مربوط به Chat API.
- پاک‌سازی رکوردهای idempotency تکمیل‌شده منقضی.

## موارد باز برای پیش از انتشار
1. اجرای CI کامل روی commit دقیق head همین PR؛ پیش از پذیرش نتیجه، SHA اجرا باید با SHA فعلی PR یکسان باشد و همه jobها به پایان رسیده باشند.
2. تست واقعی چند worker/process روی SQLite و میزبان لینوکس.
3. تست crash/restart هنگام اجرای task و بررسی بازیابی lease.
4. بازبینی race در سطح SQLite و مسیرهای اتصال پس از بازشدن پایگاه‌داده در ChatStore و ProjectMemoryStore؛ ایجاد فایل و محدودسازی parent directory اکنون descriptor-safe است، اما خود SQLite همچنان از مسیر فایل اتصال برقرار می‌کند.
5. آزمون Bubblewrap روی میزبان سازگار؛ CI فعلی ممکن است آن را به دلیل محدودیت user namespace رد یا skip کند.
6. تنظیم rate limit در reverse proxy/firewall و محدودیت اتصال/بدنه.
7. تست TLS واقعی، backup/restore، پایش و چرخش secretها.
8. بازبینی مستقل امنیتی پیش از merge یا استفاده با داده واقعی.

## سیاست تغییر
این شاخه جدا از `main` و PR یکپارچه نگه داشته می‌شود. هیچ merge یا تغییر مستقیم در `main` انجام نشده است.
