# راهنمای پیکربندی و استقرار NEEL Bridge

## متغیرهای محیطی
- `NEEL_OWNER_ID`: شناسه مالک مورد اعتماد.
- `NEEL_APPROVAL_SECRET_HEX`: حداقل ۳۲ بایت کلید تصادفی به صورت hex.
- `NEEL_BRIDGE_CLIENT_KEYS`: شیء JSON شامل شناسه کلاینت و کلید hex؛ نمونه:
  `{"chatgpt-bridge":"<64-or-more-hex-characters>"}`
- `NEEL_STATE_DIR`: مسیر پوشه داده، پیش‌فرض `./neel-state`.
- `NEEL_BRIDGE_DB`: مسیر اختیاری SQLite؛ پیش‌فرض `<state-dir>/bridge.sqlite3`.

هر دو secret باید مستقل، تصادفی و خارج از Git نگهداری شوند. از secret manager سیستم یا متغیرهای محیطی محافظت‌شده استفاده کنید؛ فایل .env را commit نکنید.

## ساخت برنامه
پس از نصب بسته:
```python
from neel_core.app import build_bridge_from_environment

application = build_bridge_from_environment()
```

این شیء یک WSGI application است و می‌تواند به یک WSGI server سازگار تحویل داده شود.

## الزامات استقرار
- از WSGI development server برای انتشار عمومی استفاده نکنید.
- سرویس را پشت reverse proxy با TLS معتبر و محدودسازی شبکه اجرا کنید.
- دسترسی مستقیم اینترنتی را ببندید؛ فقط کلاینت‌های مورد اعتماد اجازه دسترسی داشته باشند.
- کاربر سیستم‌عامل سرویس باید فقط به پوشه state دسترسی لازم داشته باشد.
- از secretها و پایگاه داده backup امن بگیرید؛ secretها را داخل backupهای عمومی قرار ندهید.
- logها را از نظر نشت اطلاعات بررسی کنید.
- قبل از استفاده عملیاتی، تست هم‌زمانی، بازیابی پس از crash، rate limiting در لایه proxy و بازبینی امنیتی مستقل انجام دهید.

## هشدار
این نسخه برای توسعه و آزمایش کنترل‌شده است. هنوز یک محصول production-ready یا یک اتصال زنده ChatGPT نیست. endpoint تأیید مالک برای عملیات حساس و رابط کاربری مدیریت کلیدها هنوز پیاده‌سازی نشده‌اند.
