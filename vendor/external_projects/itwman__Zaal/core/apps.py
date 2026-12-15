from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"
    verbose_name = "تنظیمات و مدل‌ها"

    def ready(self):
        # هم‌گام‌سازی فهرست مدل‌ها و بازنشانی دانلودهای نیمه‌کاره بعد از راه‌اندازی
        from . import signals  # noqa: F401
        from .startup import is_server_process, mark_interrupted_jobs

        if is_server_process():
            mark_interrupted_jobs()
