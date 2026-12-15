"""
دانلودر مدل‌ها — پروژهٔ زال

* ادامهٔ دانلود از همان نقطهٔ قطع (HTTP Range)؛ اینترنت قطع شد، دوباره بزنید.
* بررسی SHA-256 هر فایل؛ فایل خراب هرگز «آماده» علامت نمی‌خورد.
* سه منبع قابل انتخاب از پنل: hf-mirror.com، huggingface.co یا سرور اختصاصی.
* بدون وابستگی بیرونی (فقط کتابخانهٔ استاندارد پایتون).
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

logger = logging.getLogger("zaal.downloader")

CHUNK = 1024 * 1024
_TIMEOUT = 30
_RETRIES = 4
_active: dict[str, threading.Thread] = {}
_active_lock = threading.Lock()


class DownloadError(Exception):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def file_url(asset, path: str, config=None) -> str:
    from .models import SiteConfig

    config = config or SiteConfig.get()
    base, tpl = config.download_base()
    if asset.repo.startswith("github:") and config.download_source != SiteConfig.Source.CUSTOM:
        # مدل‌هایی که خود زال ساخته (مثلاً Whisper فارسیِ تبدیل‌شده) در «Releases» گیت‌هاب‌اند
        gh_repo = asset.repo.split(":", 1)[1]
        name = f"{asset.slug}__{path.replace('/', '__')}"
        return f"https://github.com/{gh_repo}/releases/download/{asset.revision}/{name}"
    repo = asset.repo.split(":", 1)[1] if asset.repo.startswith("github:") else asset.repo
    return tpl.format(base=base, repo=repo, rev=asset.revision, path=path)


def file_urls(asset, path: str, config=None) -> list[str]:
    """
    منبع انتخاب‌شده در تنظیمات اول، بعد منابع دیگر به‌عنوان پشتیبان؛ تا اگر یک
    منبع از ایران در دسترس نبود (یا فایل را به جای دیگری هدایت کرد)، دانلود متوقف نشود.
    """
    from .models import SiteConfig

    config = config or SiteConfig.get()
    urls = [file_url(asset, path, config)]
    if not asset.repo.startswith("github:"):
        for src in (SiteConfig.Source.HF_MIRROR, SiteConfig.Source.HUGGINGFACE):
            if src != config.download_source:
                alt = SiteConfig(download_source=src)
                urls.append(file_url(asset, path, alt))
    return list(dict.fromkeys(urls))


def _fetch_any(urls: list[str], dest: Path, expected_size: int, on_bytes) -> None:
    last = None
    for url in urls:
        try:
            _fetch(url, dest, expected_size, on_bytes)
            return
        except DownloadError as exc:
            last = exc
            logger.warning("source failed, trying next: %s (%s)", url, exc)
    raise last or DownloadError("هیچ منبعی در دسترس نبود")


def _fetch(url: str, dest: Path, expected_size: int, on_bytes) -> None:
    """دانلود یک فایل با ادامه از نقطهٔ قطع و چند بار تلاش مجدد."""
    part = dest.with_name(dest.name + ".part")
    part.parent.mkdir(parents=True, exist_ok=True)
    attempt = 0
    while True:
        have = part.stat().st_size if part.exists() else 0
        if expected_size and have >= expected_size:
            break
        req = urllib.request.Request(url, headers={"User-Agent": "Zaal/2.0"})
        if have:
            req.add_header("Range", f"bytes={have}-")
        try:
            with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
                if have and resp.status != 206:
                    have = 0                      # سرور Range را پشتیبانی نمی‌کند
                    part.unlink(missing_ok=True)
                with open(part, "ab") as f:
                    while True:
                        block = resp.read(CHUNK)
                        if not block:
                            break
                        f.write(block)
                        on_bytes(len(block))
            if not expected_size:
                break
            if part.stat().st_size >= expected_size:
                break
            raise DownloadError("اتصال پیش از پایان فایل قطع شد")
        except (urllib.error.URLError, TimeoutError, ConnectionError, DownloadError, OSError) as exc:
            if isinstance(exc, urllib.error.HTTPError) and exc.code in (401, 403, 404):
                raise DownloadError(
                    f"فایل روی منبع دانلود پیدا نشد یا دسترسی ندارید (HTTP {exc.code}): {url}"
                ) from exc
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 416:
                break                              # کل فایل قبلاً دریافت شده
            attempt += 1
            if attempt > _RETRIES:
                raise DownloadError(f"دانلود پس از {_RETRIES} تلاش ناموفق بود: {exc}") from exc
            wait = min(30, 2 ** attempt)
            logger.warning("download retry %s for %s in %ss: %s", attempt, url, wait, exc)
            time.sleep(wait)
    part.replace(dest)


def verify(asset, deep: bool = True) -> tuple[bool, str]:
    """بررسی سلامت فایل‌های یک مدل. خروجی: (سالم؟، توضیح)"""
    for f in asset.files:
        p = asset.local_dir / f["path"]
        if not p.is_file():
            return False, f"فایل «{f['path']}» وجود ندارد"
        if f.get("size") and p.stat().st_size != f["size"]:
            return False, f"حجم فایل «{f['path']}» درست نیست (ناقص دانلود شده)"
        if deep and f.get("sha256") and _sha256(p) != f["sha256"]:
            return False, f"فایل «{f['path']}» خراب است (SHA-256 نمی‌خواند)"
    return True, "سالم"


def _purge_corrupt(asset) -> None:
    for f in asset.files:
        p = asset.local_dir / f["path"]
        if p.is_file() and f.get("sha256") and _sha256(p) != f["sha256"]:
            p.unlink(missing_ok=True)


def _archive_url(asset, config) -> str:
    from .models import SiteConfig

    arc = asset.options["archive"]
    if config.download_source == SiteConfig.Source.CUSTOM and config.custom_mirror_url:
        return f"{config.custom_mirror_url.rstrip('/')}/{asset.repo}/{arc['name']}"
    return arc["url"]


def _download_archive(asset, config) -> None:
    """مدل‌هایی که فقط به‌صورت zip منتشر شده‌اند (مثل Vosk): دانلود، بررسی، استخراج."""
    from .models import ModelAsset

    arc = asset.options["archive"]
    zpath = asset.local_dir.parent / arc["name"]
    state = {"t": 0.0, "n": zpath.with_name(zpath.name + ".part").stat().st_size
             if zpath.with_name(zpath.name + ".part").exists() else 0}

    def on_bytes(n):
        state["n"] += n
        now = time.monotonic()
        if now - state["t"] > 1.0:
            state["t"] = now
            ModelAsset.objects.filter(pk=asset.pk).update(downloaded_bytes=state["n"])

    if not zpath.is_file():
        _fetch(_archive_url(asset, config), zpath, arc.get("size", 0), on_bytes)
    if arc.get("sha256") and _sha256(zpath) != arc["sha256"]:
        zpath.unlink(missing_ok=True)
        raise DownloadError("فایل zip دانلودشده خراب است؛ دوباره دانلود کنید.")
    prefix = arc.get("prefix", "")
    wanted = {f["path"] for f in asset.files}
    with zipfile.ZipFile(zpath) as z:
        for info in z.infolist():
            rel = info.filename[len(prefix):] if info.filename.startswith(prefix) else None
            if not rel or rel not in wanted:
                continue
            target = asset.local_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst, CHUNK)
    zpath.unlink(missing_ok=True)


def download_asset(asset_id: int) -> None:
    """دانلود همهٔ فایل‌های یک مدل (همگام). معمولاً از start_download صدا زده می‌شود."""
    from .models import ModelAsset, SiteConfig

    asset = ModelAsset.objects.get(pk=asset_id)
    config = SiteConfig.get()
    asset.status = ModelAsset.Status.DOWNLOADING
    asset.error = ""
    asset.save(update_fields=["status", "error", "updated_at"])

    if asset.options.get("archive"):
        try:
            _download_archive(asset, config)
            ok, msg = verify(asset, deep=True)
            if not ok:
                raise DownloadError(msg)
            ModelAsset.objects.filter(pk=asset_id).update(
                status=ModelAsset.Status.READY, downloaded_bytes=asset.total_size, error="")
        except Exception as exc:  # noqa: BLE001
            logger.exception("download of %s failed", asset.slug)
            ModelAsset.objects.filter(pk=asset_id).update(
                status=ModelAsset.Status.BROKEN,
                error=f"{exc}\nدوباره «دانلود» را بزنید تا از همان نقطه ادامه پیدا کند.")
        return

    done = {"bytes": 0, "t": 0.0}
    base_done = 0
    for f in asset.files:
        p = asset.local_dir / f["path"]
        part = p.with_name(p.name + ".part")
        if p.is_file() and (not f.get("size") or p.stat().st_size == f["size"]):
            base_done += p.stat().st_size
        elif part.is_file():
            base_done += part.stat().st_size

    def on_bytes(n):
        done["bytes"] += n
        now = time.monotonic()
        if now - done["t"] > 1.0:
            done["t"] = now
            ModelAsset.objects.filter(pk=asset_id).update(downloaded_bytes=base_done + done["bytes"])

    try:
        for f in asset.files:
            p = asset.local_dir / f["path"]
            if p.is_file() and (not f.get("size") or p.stat().st_size == f["size"]):
                continue
            _fetch_any(file_urls(asset, f["path"], config), p, f.get("size", 0), on_bytes)
        ok, msg = verify(asset, deep=True)
        if not ok:
            _purge_corrupt(asset)    # تا دفعهٔ بعد از نو دانلود شود
            raise DownloadError(msg)
        ModelAsset.objects.filter(pk=asset_id).update(
            status=ModelAsset.Status.READY, downloaded_bytes=asset.total_size, error=""
        )
        logger.info("model %s ready", asset.slug)
    except Exception as exc:  # noqa: BLE001
        logger.exception("download of %s failed", asset.slug)
        msg = (f"{exc}\nدوباره «دانلود» را بزنید تا از همان نقطه ادامه پیدا کند، "
               f"یا منبع دانلود را در «تنظیمات زال» عوض کنید.")
        fallback = asset.options.get("fallback")
        if fallback:
            msg += f"\nبه‌جای آن، مدل جایگزین «{fallback}» دانلود می‌شود."
        ModelAsset.objects.filter(pk=asset_id).update(status=ModelAsset.Status.BROKEN, error=msg)
        if fallback:
            alt = ModelAsset.objects.filter(slug=fallback).first()
            if alt and not alt.is_ready:
                download_asset(alt.pk)


def start_download(asset) -> bool:
    """شروع دانلود در پس‌زمینه. اگر همین مدل در حال دانلود باشد، کاری نمی‌کند."""
    from .models import ModelAsset

    with _active_lock:
        t = _active.get(asset.slug)
        if t and t.is_alive():
            return False
        ModelAsset.objects.filter(pk=asset.pk).update(status=ModelAsset.Status.QUEUED, error="")
        t = threading.Thread(target=download_asset, args=(asset.pk,), daemon=True,
                             name=f"zaal-dl-{asset.slug}")
        _active[asset.slug] = t
        t.start()
        return True


def is_downloading(slug: str) -> bool:
    t = _active.get(slug)
    return bool(t and t.is_alive())


def delete_files(asset) -> None:
    from .models import ModelAsset

    if asset.local_dir.exists():
        shutil.rmtree(asset.local_dir, ignore_errors=True)
    ModelAsset.objects.filter(pk=asset.pk).update(
        status=ModelAsset.Status.MISSING, downloaded_bytes=0, error=""
    )


# ------------------------------------------------------------ بسته‌های آفلاین

def export_zip(asset, dest: Path) -> Path:
    """ساخت بستهٔ zip از یک مدل آماده، برای انتقال به سیستمی که اینترنت ندارد."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as z:
        z.writestr("zaal-model.txt", f"{asset.kind}/{asset.slug}\n")
        for f in asset.files:
            z.write(asset.local_dir / f["path"], f"{asset.slug}/{f['path']}")
    return dest


def import_zip(zip_path: Path) -> list[str]:
    """
    نصب مدل از بستهٔ zip (ساخته‌شده با export_zip یا دستی).

    ساختار مورد انتظار: پوشه‌ای هم‌نام شناسهٔ مدل که فایل‌ها داخل آن است.
    خروجی: شناسهٔ مدل‌های نصب‌شده.
    """
    from .models import ModelAsset

    installed = []
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        for asset in ModelAsset.objects.all():
            prefix = f"{asset.slug}/"
            members = [n for n in names if n.startswith(prefix) and not n.endswith("/")]
            if not members:
                continue
            for f in asset.files:
                member = prefix + f["path"]
                if member not in names:
                    continue
                target = asset.local_dir / f["path"]
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(member) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst, CHUNK)
            ok, msg = verify(asset, deep=True)
            ModelAsset.objects.filter(pk=asset.pk).update(
                status=ModelAsset.Status.READY if ok else ModelAsset.Status.BROKEN,
                downloaded_bytes=asset.total_size if ok else 0,
                error="" if ok else msg,
            )
            if ok:
                installed.append(asset.slug)
    return installed
