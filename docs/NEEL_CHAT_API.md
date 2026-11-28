# NEEL authenticated Chat API

This module implements a single-owner, same-origin WSGI chat API. It is not a public multi-tenant identity system.

## Environment configuration
- `NEEL_OWNER_USERNAME`: owner login name.
- `NEEL_OWNER_PASSWORD_PBKDF2`: password verifier in `salt_hex$digest_hex` format.
- `NEEL_PUBLIC_ORIGIN`: exact HTTPS origin, e.g. `https://neel.example.test`, no trailing slash.
- Provider variables: see `NEEL_MODEL_PROVIDER.md`.
- Use a private, permission-restricted persistent path for the SQLite database.

Generate a password verifier offline:
```bash
python -c 'from getpass import getpass; from neel_core.chat_api import hash_password; print(hash_password(getpass("New password: ")))'
```
Keep the generated verifier in a server secret manager. The plaintext password is never stored.

## Routes
- `POST /api/v1/login` — JSON username/password; exact Origin required; issues Secure, HttpOnly, SameSite=Strict `__Host-neel_session` cookie and a CSRF token.
- `GET /api/v1/session` — validates session and rotates/returns CSRF token.
- `POST /api/v1/chat` — requires valid session, exact Origin, CSRF header, and rate-limit allowance. JSON body: `{"message":"...","conversation_id":null}`.
- `POST /api/v1/logout` — requires session, exact Origin and CSRF; revokes session and clears cookie.

## Security scope and limitations
- Password verifier uses PBKDF2-HMAC-SHA256 (310k rounds); login attempts limited to 5 per IP hash per 15 minutes.
- Sessions are random opaque tokens stored hashed server-side, expire after 12 hours and are revocable.
- Chat is limited to 20 requests/minute/session; messages max 8000 chars; body max 16 KiB.
- Conversations and messages are stored server-side and owner-scoped. Recent context is bounded.
- Provider key remains server-side. No CORS is enabled. Deploy only behind TLS and a trusted reverse proxy.
- This is a single-owner MVP, not suitable as a multi-user identity system without per-user accounts, recovery, MFA, audit/retention policy, stronger operational rate limiting, and independent review.
- Configure trusted proxy headers carefully; never trust client-supplied forwarded IP headers.
- File upload, secure file processing, attachment scanning, and ChatGPT-to-NEEL bridge integration are not implemented by this module.
- Add monitoring, encrypted backups, restore drills, secret rotation, lockout alerts and independent security review before public exposure.

 
## ادامه توسعه یکپارچه — 2026-11-28 (Chat API / Provider)
 
### کدنویسی‌شده در شاخه `hardening/bridge-security-v0.1`
- `src/neel_core/providers.py`: adapter سروری API سازگار با OpenAI، HTTPS اجباری، اعتبارسنجی endpoint، timeout، سقف اندازه پاسخ/ورودی/خروجی و خطاهای sanitize‌شده.
- `src/neel_core/chat_api.py`: API تک‌مالک با PBKDF2-HMAC-SHA256، نشست تصادفی opaque با hash سمت سرور، کوکی `__Host-` با Secure/HttpOnly/SameSite=Strict، بررسی دقیق Origin، CSRF، strict JSON، محدودیت تلاش ورود، سهمیه چت در سطح مالک، مکالمه SQLite و مالکیت مکالمه.
- `tests/test_providers.py` و `tests/test_chat_api.py`: آزمون‌های adapter، ورود، CSRF، logout، محدودیت درخواست، جداسازی مکالمه و خطاهای provider.
- `docs/NEEL_MODEL_PROVIDER.md` و `docs/NEEL_CHAT_API.md`: مستندات پیکربندی و مرزهای امنیتی.
- API به‌عنوان single-owner MVP تعریف شده؛ multi-user، MFA، بازیابی حساب و فایل آپلود امن هنوز موجود نیست.
 
### کدنویسی‌شده در شاخه `feature/neel-core-v0.1`
- فرم ورود مالک، نشست same-origin، دریافت CSRF، ارسال مکالمه همراه conversation ID و خروج امن به PWA افزوده شد.
- CSRF token فقط در حافظه JavaScript نگهداری می‌شود؛ کوکی نشست HttpOnly است.
- پوسته آفلاین PWA به نسخه v9 ارتقا یافت.
- تاریخچه محلی دستگاه همچنان جدا از تاریخچه سمت سرور است.
 
### وضعیت تست و استقرار
- Commitهای جدید ثبت شده‌اند، اما GitHub Actions برای headهای اخیر هنوز run/status قابل مشاهده‌ای برنگردانده است؛ بنابراین آزمون‌های تازه را پاس‌شده اعلام نمی‌کنیم.
- Provider test از transport ساختگی استفاده می‌کند؛ اتصال واقعی به ارائه‌دهنده مدل و هزینه API هنوز پیکربندی نشده.
- Chat API هنوز روی میزبان نصب نشده؛ HTTPS واقعی و تست اندروید انجام نشده.
- فایل‌های PDF/تصویر هنوز فقط محلی‌اند؛ upload امن، quarantine/scanning و پردازش سمت سرور باقی است.
- Sandbox واقعی، seccomp/cgroups، reverse-proxy rate limiting، backup/restore، monitoring و ممیزی مستقل باز هستند.
 
### دروازه‌های بعدی
1. اجرای CI کامل و رفع تمام شکست‌ها؛ skip شدن Bubblewrap باید شفاف بماند.
2. بازبینی مستقل Chat API، session/CSRF، reverse proxy و provider configuration.
3. پیاده‌سازی File API امن با مالکیت فایل، quarantine و اسکن؛ هیچ فایل بدون رضایت صریح کاربر به provider ارسال نشود.
4. اتصال PWA به File API و تفکیک تاریخچه محلی/سروری.
5. استقرار آزمایشی فقط روی HTTPS و شبکه خصوصی؛ round-trip واقعی provider و Android acceptance.
6. اجرای Bubblewrap روی میزبان سازگار و تکمیل seccomp/cgroups.
 
**قاعده گزارش:** کدنویسی‌شده، تست‌شده، مستقرشده و عملیاتی چهار وضعیت مستقل‌اند. این بسته هنوز production-ready نیست و PRها Draft باقی می‌مانند.


## File API (quarantine only)
- `POST /api/v1/files`: authenticated multipart upload with exact Origin and CSRF; exactly one part named `file`.
- `GET /api/v1/files`: owner-scoped metadata listing.
- `GET /api/v1/files/{32-hex-id}`: owner-scoped download as attachment/octet-stream, with integrity verification.
- `DELETE /api/v1/files/{32-hex-id}`: owner-scoped deletion with CSRF.
- Content type is detected from file magic bytes; client filename, extension and MIME are not trusted.
- Limits: 20 MiB per file, 50 files and 100 MiB per owner, 5 upload attempts per 15 minutes.
- All new files are `quarantined`; they are not sent to the model. Malware scanning, isolated parsing and user-consented analysis are future gates.
