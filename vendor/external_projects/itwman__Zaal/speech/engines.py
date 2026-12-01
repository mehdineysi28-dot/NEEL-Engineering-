"""
موتورهای متن به گفتار — پروژهٔ زال

موتور اصلی Piper است (مدل VITS کوچک ~۶۰ مگابایتی روی ONNX) که روی هر CPU
چند برابر سریع‌تر از زمان واقعی صدا می‌سازد. کیفیت تلفظ آن با لایهٔ
واج‌گذاری آگاه از بافت (zaal_text.g2p) بهتر می‌شود.

این ماژول مستقل از جنگو است.
"""

from __future__ import annotations

import io
import logging
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from zaal_text.normalize import normalize_for_speech, split_sentences

logger = logging.getLogger("zaal.tts")

ProgressCallback = Callable[[float], None]


@dataclass
class SpeechResult:
    audio: np.ndarray          # int16 mono
    sample_rate: int
    duration: float
    processing_time: float
    normalized_text: str

    def wav_bytes(self) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.sample_rate)
            w.writeframes(self.audio.tobytes())
        return buf.getvalue()


def encode_mp3(audio: np.ndarray, sample_rate: int, bitrate: int = 96_000) -> bytes:
    """کدگذاری MP3 با PyAV (همراه faster-whisper نصب است؛ FFmpeg جداگانه لازم نیست)."""
    import av

    buf = io.BytesIO()
    with av.open(buf, "w", format="mp3") as out:
        stream = out.add_stream("libmp3lame", rate=sample_rate)
        stream.bit_rate = bitrate
        stream.layout = "mono"
        frame_size = 1152
        for i in range(0, len(audio), frame_size * 32):
            chunk = audio[i:i + frame_size * 32]
            frame = av.AudioFrame.from_ndarray(chunk.reshape(1, -1), format="s16", layout="mono")
            frame.sample_rate = sample_rate
            for pkt in stream.encode(frame):
                out.mux(pkt)
        for pkt in stream.encode(None):
            out.mux(pkt)
    return buf.getvalue()


class PiperEngine:
    """Piper + واج‌گذاری فارسی زال."""

    _cache: dict[tuple, "PiperEngine"] = {}
    _cache_lock = threading.Lock()

    def __init__(self, model_dir: str | Path, onnx_name: str, ezafe_dir=None,
                 homographs=None, threads: int = 0):
        from piper import PiperVoice
        from piper.phonemize_espeak import ESPEAK_DATA_DIR, EspeakPhonemizer

        from zaal_text.g2p import PersianG2P

        model_dir = Path(model_dir)
        self.voice = PiperVoice.load(model_dir / onnx_name, model_dir / f"{onnx_name}.json")
        self.sample_rate = self.voice.config.sample_rate
        self.g2p = PersianG2P(
            EspeakPhonemizer(ESPEAK_DATA_DIR), voice=self.voice.config.espeak_voice or "fa",
            ezafe_dir=ezafe_dir, homographs=homographs,
        )
        self._lock = threading.Lock()

    @classmethod
    def get(cls, model_dir, onnx_name, ezafe_dir=None, homographs=None) -> "PiperEngine":
        key = (str(model_dir), onnx_name, str(ezafe_dir), str(homographs))
        with cls._cache_lock:
            if key not in cls._cache:
                cls._cache[key] = cls(model_dir, onnx_name, ezafe_dir, homographs)
            return cls._cache[key]

    def synthesize(self, text: str, speed: float = 1.0, pause: float = 0.35,
                   progress: Optional[ProgressCallback] = None) -> SpeechResult:
        from piper.config import SynthesisConfig

        t0 = time.time()
        normalized = normalize_for_speech(text)
        sentences = split_sentences(normalized)
        if not sentences:
            raise ValueError("متنی برای خواندن وجود ندارد.")
        cfg = SynthesisConfig(length_scale=1.0 / max(0.5, min(2.0, speed)))
        silence = np.zeros(int(self.sample_rate * pause), dtype=np.int16)
        chunks: list[np.ndarray] = []
        with self._lock:
            for i, sent in enumerate(sentences):
                phonemes = self.g2p.phonemize(sent)
                if not phonemes:
                    continue
                ids = self.voice.phonemes_to_ids(phonemes)
                audio = self.voice.phoneme_ids_to_audio(ids, cfg)
                chunks.append(np.asarray(audio, dtype=np.float32))
                chunks.append(silence.astype(np.float32))
                if progress:
                    progress(100.0 * (i + 1) / len(sentences))
        audio = np.concatenate(chunks[:-1]) if chunks else np.zeros(0, dtype=np.float32)
        peak = float(np.abs(audio).max()) if audio.size else 0.0
        if peak > 0:
            audio = audio * (0.89 / peak)      # یکسان‌سازی بلندی صدا (حدود ‎-1 dBFS)
        audio = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
        return SpeechResult(
            audio=audio,
            sample_rate=self.sample_rate,
            duration=len(audio) / self.sample_rate,
            processing_time=time.time() - t0,
            normalized_text=normalized,
        )


def is_available() -> bool:
    try:
        import piper  # noqa: F401

        return True
    except ImportError:
        return False
