# راه‌اندازی مدل محلی نیل روی Android و Termux

این راهنما مسیر آزمایشی برای گوشی اندرویدی است. نیل هیچ مدلی را خودکار دانلود یا اجرا نمی‌کند. دانلود مدل فقط یک‌بار به اینترنت و حدود ۱٫۱۲ گیگابایت فضای آزاد برای فایل Q4_K_M نیاز دارد؛ پس از آماده‌شدن فایل‌ها، استنتاج می‌تواند محلی باشد.

## مدل آزمایشی پیشنهادی

- مدل: Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF
- فایل: qwen2.5-coder-1.5b-instruct-q4_k_m.gguf
- حجم اعلام‌شده در مخزن رسمی: حدود ۱٫۱۲ GB
- Runtime: llama.cpp با llama-server
- شروع با context برابر 4096 برای کنترل مصرف حافظه

این مدل کوچک برای تست اتصال و مأموریت‌های محدود انتخاب شده است؛ کیفیت آن معادل مدل‌های بزرگ برنامه‌نویسی نیست. اگر گوشی داغ شد، برنامه بسته شد یا حافظه کم آورد، اجرای مدل را متوقف کن و سراغ مدل بزرگ‌تر نرو.

## ۱. آماده‌سازی Termux

Termux را از منبع رسمی پروژه نصب/به‌روز نگه دار. در Termux اجرا کن:

    pkg update && pkg upgrade -y
    pkg install git cmake clang make pkg-config libandroid-spawn curl python -y

## ۲. ساخت llama.cpp

    cd ~
    git clone https://github.com/ggml-org/llama.cpp.git
    cd llama.cpp
    cmake -B build -DCMAKE_BUILD_TYPE=Release
    cmake --build build --config Release -j2 --target llama-server

ساخت روی گوشی ممکن است زمان‌بر و گرم‌کننده باشد. گوشی را به شارژر مطمئن وصل کن، فضای کافی نگه دار و اگر دما یا فشار حافظه زیاد شد کار را متوقف کن. این دستورات به دسترسی root نیاز ندارند.

## ۳. دریافت مدل رسمی

    mkdir -p ~/models
    curl -L --fail --retry 3 "https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/resolve/main/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf" -o ~/models/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf

پس از دانلود، فایل را حذف یا جابه‌جا نکن؛ مدل خارج از مخزن Git نگهداری می‌شود.

## ۴. اجرای سرور محلی

در یک نشست Termux:

    cd ~/llama.cpp
    ./build/bin/llama-server -m ~/models/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf --host 127.0.0.1 --port 8080 -c 4096 --alias qwen-coder

سرور فقط روی loopback گوشی گوش می‌دهد؛ آن را روی 0.0.0.0 یا IP عمومی/شبکه قرار نده.

## ۵. تنظیم و آزمون اتصال نیل

در نشست Termux دوم، پس از دریافت مخزن نیل و نصب پکیج آن در محیط پایتون:

    cd ~/NEEL-Engineering-
    export NEEL_MODEL_PROVIDER=local
    export NEEL_LOCAL_MODEL_ENDPOINT=http://127.0.0.1:8080/v1/chat/completions
    export NEEL_LOCAL_MODEL_NAME=qwen-coder
    export NEEL_LOCAL_MODEL_TIMEOUT_SECONDS=180
    python scripts/neel_local_model_preflight.py

خروجی موفق باید شامل این مقادیر باشد:

- status: success
- provider_mode: local
- endpoint_host: loopback
- model_response_valid_json: true
- cloud_fallback: false

این آزمون یک درخواست واقعی به مدل محلی می‌فرستد و پاسخ JSON را بررسی می‌کند.

## ۶. اجرای اولین مأموریت محدود

فقط پس از موفقیت preflight:

    python scripts/neel_independent_developer.py --mission "فقط فایل‌های مستندات را بررسی کن و یک پیشنهاد کوچک برای روشن‌ترشدن راهنمای نصب محلی ارائه بده؛ هیچ کدی اجرا نکن." --output neel-local-proposal

خروجی یک پیشنهاد قابل بازبینی است. این runner به‌تنهایی کد تولیدشده را اجرا نمی‌کند، تست‌های تولیدشده را اجرا نمی‌کند و هیچ commit/push/merge/deploy انجام نمی‌دهد.

## محدودیت اتصال و شبکه

- 127.0.0.1 در GitHub-hosted Actions به خود Runner ابری اشاره می‌کند، نه گوشی. بنابراین GitHub Actions نمی‌تواند به سرور مدل روی گوشی وصل شود.
- مدل محلی و اسکریپت نیل باید روی همان دستگاه اجرا شوند.
- دانلود اولیه سورس و مدل نیازمند اینترنت است؛ اجرای inference بعد از دانلود و build می‌تواند بدون اینترنت انجام شود.
- اگر مدل محلی در دسترس نباشد، حالت local خطا می‌دهد و به Provider ابری fallback نمی‌کند.
- این راهنما مسیر آماده‌سازی است؛ تا زمانی که preflight روی گوشی با پاسخ مدل واقعی موفق نشده، قابلیت «مدل محلی عملیاتی» اعلام نمی‌شود.
