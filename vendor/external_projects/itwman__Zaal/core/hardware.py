"""
تشخیص سخت‌افزار و ردهٔ سیستم — پروژهٔ زال

رده‌ها:
* light  (سبک):   CPU ضعیف یا رم کمتر از ۱۲ گیگ
* medium (متوسط): CPU دست‌کم ۴ هسته با رم ۱۲ گیگ یا بیشتر
* strong (قوی):   کارت گرافیک انویدیا با پشتیبانی float16 و دست‌کم ۶ گیگ حافظه

کارت‌های گرافیک قدیمی یا کم‌حافظه (مثل MX330 با ۲ گیگ) عمداً «قوی» حساب
نمی‌شوند: CTranslate2 روی آن‌ها float16 ندارد و حافظه‌شان برای مدل‌های بزرگ
کافی نیست؛ در عمل CPU همان سیستم سریع‌تر و پایدارتر است.
"""

from __future__ import annotations

import ctypes
import functools
import os
import platform
import shutil
import subprocess
from dataclasses import asdict, dataclass, field


@dataclass
class GPUInfo:
    name: str
    vram_mb: int
    float16: bool


@dataclass
class HardwareInfo:
    cpu_name: str
    cores: int
    ram_mb: int
    cpu_int8: bool
    gpus: list[GPUInfo] = field(default_factory=list)
    tier: str = "light"
    reasons: list[str] = field(default_factory=list)

    @property
    def usable_gpu(self) -> GPUInfo | None:
        for g in self.gpus:
            if g.float16 and g.vram_mb >= 6000:
                return g
        return None

    def as_dict(self):
        d = asdict(self)
        d["usable_gpu"] = asdict(self.usable_gpu) if self.usable_gpu else None
        return d


def _ram_mb() -> int:
    try:
        if platform.system() == "Windows":
            class MEMSTATUS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MEMSTATUS()
            st.dwLength = ctypes.sizeof(MEMSTATUS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return int(st.ullTotalPhys / 1024 / 1024)
        if hasattr(os, "sysconf") and "SC_PHYS_PAGES" in os.sysconf_names:
            return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 / 1024)
    except Exception:  # noqa: BLE001
        pass
    return 0


def _cpu_name() -> str:
    name = platform.processor() or ""
    try:
        if platform.system() == "Linux":
            with open("/proc/cpuinfo", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("model name"):
                        return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return name or platform.machine()


def _physical_cores() -> int:
    logical = os.cpu_count() or 1
    try:
        if platform.system() == "Linux":
            ids = set()
            phys = core = None
            with open("/proc/cpuinfo", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("physical id"):
                        phys = line.split(":")[1].strip()
                    elif line.startswith("core id"):
                        core = line.split(":")[1].strip()
                        ids.add((phys, core))
            if ids:
                return len(ids)
    except OSError:
        pass
    # در ویندوز و مک، تعداد منطقی را نصف می‌کنیم (Hyper-Threading رایج است)
    return max(1, logical // 2) if logical >= 4 else logical


def _gpus() -> list[GPUInfo]:
    out: list[GPUInfo] = []
    try:
        import ctranslate2

        count = ctranslate2.get_cuda_device_count()
    except Exception:  # noqa: BLE001
        return out
    if not count:
        return out
    names, vrams = [], []
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            res = subprocess.run(
                [smi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=10,
            )
            for line in res.stdout.strip().splitlines():
                n, m = [x.strip() for x in line.rsplit(",", 1)]
                names.append(n)
                vrams.append(int(float(m)))
        except Exception:  # noqa: BLE001
            pass
    for i in range(count):
        try:
            types = ctranslate2.get_supported_compute_types("cuda", i)
        except Exception:  # noqa: BLE001
            types = set()
        out.append(GPUInfo(
            name=names[i] if i < len(names) else f"GPU {i}",
            vram_mb=vrams[i] if i < len(vrams) else 0,
            float16="float16" in types,
        ))
    return out


@functools.lru_cache(maxsize=1)
def detect() -> HardwareInfo:
    cores = _physical_cores()
    ram = _ram_mb()
    try:
        import ctranslate2

        cpu_int8 = "int8" in ctranslate2.get_supported_compute_types("cpu")
    except Exception:  # noqa: BLE001
        cpu_int8 = False
    info = HardwareInfo(cpu_name=_cpu_name(), cores=cores, ram_mb=ram, cpu_int8=cpu_int8, gpus=_gpus())

    if info.usable_gpu:
        info.tier = "strong"
        info.reasons.append(f"کارت گرافیک {info.usable_gpu.name} با {info.usable_gpu.vram_mb} مگابایت حافظه")
    elif cores >= 4 and ram >= 11500:
        info.tier = "medium"
        info.reasons.append(f"{cores} هستهٔ پردازنده و {round(ram / 1024)} گیگ رم")
    else:
        info.tier = "light"
        info.reasons.append(f"{cores} هستهٔ پردازنده و {round(ram / 1024)} گیگ رم")
    for g in info.gpus:
        if g is not info.usable_gpu:
            why = "float16 ندارد" if not g.float16 else "حافظه‌اش کمتر از ۶ گیگ است"
            info.reasons.append(f"کارت گرافیک {g.name} استفاده نمی‌شود چون {why}")
    return info


def effective_tier(config=None) -> str:
    from .models import SiteConfig

    config = config or SiteConfig.get()
    return detect().tier if config.tier == SiteConfig.Tier.AUTO else config.tier


def effective_device(config=None) -> tuple[str, str]:
    """(device, compute_type) برای موتورهای CTranslate2."""
    from .models import SiteConfig

    config = config or SiteConfig.get()
    hw = detect()
    if config.device == SiteConfig.Device.CUDA or (
        config.device == SiteConfig.Device.AUTO and hw.usable_gpu
    ):
        if hw.gpus:
            return "cuda", "float16" if any(g.float16 for g in hw.gpus) else "int8_float32"
    return "cpu", "int8" if hw.cpu_int8 else "float32"


def cpu_threads(config=None) -> int:
    from .models import SiteConfig

    config = config or SiteConfig.get()
    if config.cpu_threads:
        return config.cpu_threads
    # روی CPU، نخ‌های فیزیکی بهترین نتیجه را می‌دهند (Hyper-Threading کمکی نمی‌کند)
    return max(1, detect().cores)
