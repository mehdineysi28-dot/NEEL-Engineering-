"""
پردازهٔ جداگانه برای متن به گفتار — پروژهٔ زال

eSpeak (که Piper برای واج‌گذاری از آن استفاده می‌کند) یک کتابخانهٔ C است و در
آزمون‌های زال روی بعضی ورودی‌ها به‌ندرت دچار segfault شد. اگر این اتفاق داخل
پردازهٔ جنگو بیفتد، کل سرور زال بسته می‌شود. برای همین ساخت صدا در یک پردازهٔ
جدا انجام می‌شود: اگر آن پردازه از کار بیفتد، فقط همان خوانش خطا می‌گیرد،
پردازه دوباره ساخته می‌شود و یک بار دیگر تلاش می‌شود.
"""

from __future__ import annotations

import logging
import multiprocessing as mp
import threading
from dataclasses import dataclass

import numpy as np

logger = logging.getLogger("zaal.tts")


@dataclass
class WorkerResult:
    audio: np.ndarray
    sample_rate: int
    duration: float
    processing_time: float
    normalized_text: str


def _serve(conn):  # pragma: no cover - در پردازهٔ فرزند اجرا می‌شود
    from speech.engines import PiperEngine

    while True:
        try:
            req = conn.recv()
        except (EOFError, OSError):
            return
        if req is None:
            return
        try:
            eng = PiperEngine.get(req["model_dir"], req["onnx"], req.get("ezafe_dir"), req.get("homographs"))
            res = eng.synthesize(
                req["text"], speed=req.get("speed", 1.0), pause=req.get("pause", 0.35),
                progress=lambda pct: conn.send(("progress", pct)),
            )
            conn.send(("done", res.audio.tobytes(), res.sample_rate, res.duration,
                       res.processing_time, res.normalized_text))
        except Exception as exc:  # noqa: BLE001
            conn.send(("error", str(exc)))


class TTSWorker:
    _lock = threading.Lock()
    _proc = None
    _conn = None

    @classmethod
    def _ensure(cls):
        if cls._proc is None or not cls._proc.is_alive():
            ctx = mp.get_context("spawn")
            parent, child = ctx.Pipe()
            cls._proc = ctx.Process(target=_serve, args=(child,), daemon=True, name="zaal-tts")
            cls._proc.start()
            child.close()
            cls._conn = parent

    @classmethod
    def _kill(cls):
        try:
            if cls._proc is not None and cls._proc.is_alive():
                cls._proc.kill()
        except Exception:  # noqa: BLE001
            pass
        cls._proc = cls._conn = None

    @classmethod
    def synthesize(cls, request: dict, progress=None, timeout: float = 1800.0) -> WorkerResult:
        with cls._lock:
            for attempt in (1, 2):
                cls._ensure()
                try:
                    cls._conn.send(request)
                    while True:
                        if not cls._conn.poll(timeout):
                            raise TimeoutError("ساخت صدا بیش از حد طول کشید")
                        msg = cls._conn.recv()
                        if msg[0] == "progress":
                            if progress:
                                progress(msg[1])
                            continue
                        if msg[0] == "error":
                            raise RuntimeError(msg[1])
                        _, raw, sr, dur, ptime, norm = msg
                        return WorkerResult(np.frombuffer(raw, dtype=np.int16), sr, dur, ptime, norm)
                except (EOFError, OSError, BrokenPipeError, ConnectionResetError, TimeoutError) as exc:
                    logger.warning("TTS worker died (attempt %s): %s", attempt, exc)
                    cls._kill()
                    if attempt == 2:
                        raise RuntimeError(
                            "موتور گفتار هنگام خواندن این متن از کار افتاد. اگر متن نویسه‌های "
                            "غیرعادی دارد آن‌ها را حذف کنید یا متن را کوتاه‌تر کنید."
                        ) from exc
        raise RuntimeError("unreachable")
