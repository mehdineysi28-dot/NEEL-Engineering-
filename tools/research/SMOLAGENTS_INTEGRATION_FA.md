# انتقال smolagents به NEEL

## مشخصات منبع
- پروژه: Hugging Face smolagents
- نسخه ثابت‌شده: `v1.26.0`
- commit upstream: `12c1bc820eca50ace6f80a21d90426d41d74f845`
- منبع: https://github.com/huggingface/smolagents
- مجوز اعلام‌شده در مخزن upstream: Apache-2.0
- مسیر کد منتقل‌شده پس از اجرای GitHub Actions: `vendor/smolagents/src/smolagents/`
- فایل‌های همراه: LICENSE، README.md، SECURITY.md، pyproject.toml و manifest منشأ

## روش انتقال
Workflow با نام `Vendor smolagents source`، commit دقیق نسخه v1.26.0 را از مخزن رسمی دریافت می‌کند، SHA را بررسی می‌کند و سورس پکیج را به مسیر vendor در همین شاخه منتقل می‌کند. کپی به‌صورت خودکار و فقط روی همین شاخه انجام می‌شود.

## اتصال به هسته NEEL
آداپتور NEEL در `src/neel_core/smolagents_adapter.py` قرار دارد. آداپتور فقط `ToolCallingAgent` را به‌صورت lazy بارگذاری می‌کند و مدل و ابزارهای مجاز را از خود NEEL دریافت می‌کند. انتخاب Provider، دسترسی به کلیدها و اجرای Agent خودکار نیست.

## مرز امنیتی مهم
- `CodeAgent` و `LocalPythonExecutor` از آداپتور NEEL در دسترس قرار نگرفته‌اند.
- مستندات رسمی smolagents هشدار می‌دهد LocalPythonExecutor مرز امنیتی یا sandbox قابل اتکا نیست.
- هیچ کد تولیدشده‌ای در GitHub Actions اجرا نمی‌شود.
- Workflow فقط سورس ثابت‌شده را دریافت، کپی و از نظر syntax با compileall بررسی می‌کند.
- نصب وابستگی‌ها، اتصال Provider، اجرای عامل و آزمون end-to-end هنوز انجام نشده است.
- برای اجرای وظایف واقعی، فقط ابزارهای allowlist شده و مسیر sandbox مستقل NEEL باید استفاده شوند.

## وضعیت
این انتقال شامل سورس واقعی پکیج است، اما تا پایان موفق GitHub Actions و بررسی فایل‌های خروجی، انتقال را «تأییدشده» تلقی نکنید. این تغییر به معنی فعال شدن قابلیت مستقل برنامه‌نویسی نیل نیست.
