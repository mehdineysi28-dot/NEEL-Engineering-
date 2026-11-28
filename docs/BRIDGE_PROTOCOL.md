# مشخصات پروتکل NEEL Bridge (نسخه طراحی 0.1)

## هدف
ایجاد مرز ارتباطی امن میان کلاینت‌های مجاز و سرویس در حال اجرای NEEL. این سند به معنی فعال بودن endpoint یا اتصال عملیاتی نیست.

## اصول امنیتی
- فقط HTTPS/TLS؛ بدون انتشار مستقیم سرویس روی اینترنت عمومی.
- هویت و کلید مستقل برای هر کلاینت؛ نگهداری کلید در secret manager.
- امضای HMAC-SHA256 روی method، path، زمان، nonce و hash بدنه canonical.
- پنجره زمانی کوتاه، nonce یک‌بارمصرف و ذخیره اتمیک مشترک برای جلوگیری از replay.
- محدودسازی نرخ، اندازه بدنه، timeout و هم‌زمانی.
- هیچ endpoint عمومی برای اجرای shell یا کد دلخواه وجود نداشته باشد.
- عملیات حساس از تأیید مالک احراز هویت‌شده عبور کند.
- اسرار و tokenها در log ثبت نشوند.

## قالب درخواست
```json
{
  "protocol_version": "1",
  "request_id": "UUID",
  "client_id": "registered-client",
  "sent_at": 1795860000,
  "nonce": "random-one-time-value",
  "task": {
    "title": "Describe the task",
    "operation": "calculate",
    "payload": {}
  }
}
```

هدرهای پیشنهادی:
- `Authorization: NEEL-HMAC-SHA256 <hex-signature>`
- `Content-Type: application/json`
- `X-NEEL-Key-Id: <registered-key-id>`

## پاسخ
پاسخ شامل `protocol_version`، `request_id`، `task_id`، `status`، `risk` و در صورت مجاز بودن `output` یا `error` است. خروجی ابزارها داده نامطمئن است.

## endpointهای پیشنهادی
- `GET /health`: سلامت غیرحساس.
- `POST /v1/tasks`: ثبت taskهای allowlist شده.
- `GET /v1/tasks/{task_id}`: وضعیت task.
- `POST /v1/approvals`: ثبت تأیید مالک از کانال احراز هویت‌شده.

## idempotency و صف
- `request_id` یکتا باشد؛ درخواست تکراری دوباره اجرا نشود.
- taskها در storage پایدار ذخیره شوند.
- nonceها و idempotency keyها در storage مشترک با عملیات اتمیک نگهداری شوند.

## مراحل پیاده‌سازی
1. انتخاب runtime و محل استقرار.
2. احراز هویت، nonce store و idempotency store.
3. API، محدودسازی شبکه و ثبت رویداد.
4. اتصال به TaskEngine از طریق registry عملیات مجاز.
5. تست امنیتی و round-trip واقعی از کلاینت مجاز.
6. فعال‌سازی پس از تأیید تست‌ها و تنظیمات استقرار.
