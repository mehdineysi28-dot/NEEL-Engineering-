"""
تنظیمات پروژه زال — گفتار به متن و متن به گفتار فارسی
Django settings for the Zaal project.

تنظیمات کاربری (مدل‌ها، منبع دانلود، سخت‌افزار، صدا و…) از پنل مدیریت انجام
می‌شود و در دیتابیس ذخیره می‌شود؛ این فایل را لازم نیست تغییر دهید.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent



def _secret_key() -> str:
    """کلید امنیتی یکتا برای هر نصب؛ بار اول ساخته و در فایل secret_key.txt نگه داشته می‌شود."""
    if os.environ.get("ZAAL_SECRET_KEY"):
        return os.environ["ZAAL_SECRET_KEY"]
    path = BASE_DIR / "secret_key.txt"
    try:
        return path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        import secrets

        key = secrets.token_urlsafe(50)
        try:
            path.write_text(key, encoding="utf-8")
        except OSError:
            pass
        return key


SECRET_KEY = _secret_key()

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.environ.get("ZAAL_DEBUG", "1") == "1"

ALLOWED_HOSTS = ["*"] if DEBUG else os.environ.get("ZAAL_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
    "transcriber",
    "speech",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "zaal.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "zaal.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ---------------------------------------------------------------- i18n / l10n
LANGUAGE_CODE = "fa-ir"
TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------- static / media
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# حداکثر حجم آپلود: ۵۰۰ مگابایت
DATA_UPLOAD_MAX_MEMORY_SIZE = 500 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024  # بزرگ‌تر از این روی دیسک می‌رود

# ================================================================ تنظیمات زال

# مسیر ذخیرهٔ مدل‌های هوش مصنوعی (دانلود و مدیریت از پنل مدیریت › مدل‌ها)
ZAAL_MODEL_DIR = BASE_DIR / "models"

# پسوندهای مجاز برای آپلود
ZAAL_ALLOWED_EXTENSIONS = [
    "mp3", "m4a", "mp4", "wav", "ogg", "oga", "opus",
    "flac", "aac", "wma", "webm", "mkv", "avi", "mov", "3gp", "amr",
]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"zaal": {"handlers": ["console"], "level": "INFO"}},
}
