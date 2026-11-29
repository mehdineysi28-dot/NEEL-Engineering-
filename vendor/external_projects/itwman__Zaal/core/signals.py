"""بعد از migrate، فهرست مدل‌های شناخته‌شده را در دیتابیس به‌روز می‌کند."""

from django.db.models.signals import post_migrate
from django.dispatch import receiver


@receiver(post_migrate)
def _sync_catalog(sender, **kwargs):
    if getattr(sender, "name", "") != "core":
        return
    from .catalog import sync_catalog

    sync_catalog()
