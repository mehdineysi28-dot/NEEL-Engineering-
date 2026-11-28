# راهنمای پیکربندی و استقرار NEEL Bridge

## متغیرهای محیطی
- `NEEL_OWNER_ID`: شناسه مالک مورد اعتماد.
- `NEEL_APPROVAL_SECRET_HEX`: حداقل ۳۲ بایت کلید تصادفی به صورت hex.
- `NEEL_BRIDGE_CLIENT_KEYS`: شیء JSON شامل شناسه کلاینت و کلید hex؛ نمونه:
  `{"chatgpt-bridge":"<64-or-more-hex-characters>"}`
- `NEEL_STATE_DIR`: مسیر پوشه داده، پیش‌فرض `./neel-state`.
- `NEEL_BRIDGE_DB`: مسیر SQLite مخصوص nonce، idempotency و احراز هویت Bridge؛ پیش‌فرض `<state-dir>/bridge.sqlite3`.
- `NEEL_QUEUE_DB`: مسیر SQLite مستقل صف Worker؛ پیش‌فرض `<state-dir>/queue/worker.sqlite3`. این فایل فقط داده‌های صف را نگه می‌دارد و نباید با BridgeStore مشترک باشد.
- در Compose، API هر دو volume را mount می‌کند؛ Worker فقط volume صف را با `NEEL_STATE_DIR=/var/lib/neel/queue` و `NEEL_QUEUE_DB=worker.sqlite3` می‌بیند. Worker نباید `NEEL_BRIDGE_DB`، `neel_state` یا کلیدهای Bridge را دریافت کند.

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
- rate limiting، محدودیت headerها و timeoutهای reverse proxy را فعال کنید.
- قبل از استفاده عملیاتی، تست هم‌زمانی، بازیابی پس از crash، و بازبینی امنیتی مستقل انجام دهید.

## هشدار
این نسخه برای توسعه و آزمایش کنترل‌شده است. هنوز محصول production-ready یا اتصال زنده ChatGPT نیست. endpoint تأیید مالک برای عملیات حساس و رابط مدیریت کلیدها هنوز پیاده‌سازی نشده‌اند.

## اجرای WSGI با Gunicorn (Linux)
نصب وابستگی سرور:
```bash
python -m pip install -e ".[server]"
```

پس از تنظیم متغیرهای محیطی و تولید کلیدهای تصادفی مستقل:
```bash
gunicorn --workers 1 --threads 4 --timeout 30 --bind 127.0.0.1:8765 neel_core.wsgi:application
```

این فرمان فقط سرویس را روی loopback در دسترس قرار می‌دهد. برای دسترسی بیرونی، reverse proxy دارای TLS و allowlist شبکه لازم است. از بازکردن مستقیم پورت 8765 به اینترنت خودداری کنید. در مرحله MVP از یک worker استفاده کنید؛ افزایش workerها باید بعد از آزمون هم‌زمانی و بازیابی انجام شود.

Bridge فعلی فقط عملیات کوتاه و محدود محاسبه و تحلیل متن را expose می‌کند. lease بازیابی درخواست pending به‌طور پیش‌فرض ۳۰۰ ثانیه است؛ عملیات طولانی یا دارای اثر جانبی نباید پیش از افزودن fencing token/heartbeat به این سطح API اضافه شوند.

نمونه health check محلی:
```bash
curl --fail http://127.0.0.1:8765/health
```

فرمان بالا صرفاً سلامت process را نشان می‌دهد و جایگزین تست احراز هویت و درخواست امضاشده نیست.
