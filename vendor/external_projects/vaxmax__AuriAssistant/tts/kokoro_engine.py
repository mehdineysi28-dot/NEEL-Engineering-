"""
Kokoro TTS service using the official kokoro Python package.

Uses PyTorch inference with CUDA support (falls back to CPU).
V1.0 model + misaki G2P for phonemization.
"""

import logging
import os
import threading
import asyncio
import io
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Generator

import numpy as np
import soundfile as sf

logger = logging.getLogger(__name__)

VOICE_LANG_MAP = {
    "a": "a", "b": "b", "e": "e", "f": "f",
    "p": "p", "i": "i", "j": "j", "z": "z", "h": "h",
}

LANG_MAP = {
    "a": "a", "b": "b", "e": "e", "f": "f",
    "p": "p", "i": "i", "j": "j", "z": "z", "h": "h",
    "es": "e", "en": "a", "en-us": "a", "en-gb": "b",
    "fr": "f", "pt": "p", "it": "i",
}

DEFAULT_VOICES = {
    "a": "af_heart", "b": "bf_emma",
    "e": "ef_dora",
    "f": "af_heart", "p": "ef_dora", "i": "af_heart",
    "j": "af_heart", "z": "af_heart", "h": "af_heart",
}


def voice_lang(voice: str) -> str:
    prefix = voice.split("_")[0] if "_" in voice else voice
    lang_char = prefix[0] if prefix else "a"
    return VOICE_LANG_MAP.get(lang_char, "a")


def resolve_voice(voice: str, kokoro_lang: str, voices_dir: str | None) -> str:
    if voice_lang(voice) == kokoro_lang:
        return voice
    default = DEFAULT_VOICES.get(kokoro_lang, "af_heart")
    if voices_dir and Path(voices_dir).is_dir():
        if (Path(voices_dir) / f"{default}.pt").exists():
            return default
        for vf in sorted(Path(voices_dir).glob("*.pt")):
            if voice_lang(vf.stem) == kokoro_lang:
                return vf.stem
    # No compatible voice found: return the language default rather than the
    # original voice, which has a mismatched lang prefix and would cause the
    # pipeline to produce garbled audio.
    return default


class KokoroEngine:
    def __init__(self):
        self.model_path = os.environ.get(
            "KOKORO_MODEL_PATH", "/models/kokoro-v1_0.pth"
        )
        self.voices_dir = os.environ.get(
            "KOKORO_VOICES_DIR", "/models/voices"
        )
        self.default_lang = os.environ.get("KOKORO_DEFAULT_LANG", "e")
        self.pipeline = None
        self.current_lang: str | None = None
        self.available_voices = []
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._loaded = False
        self._voice_cache: dict[str, object] = {}

    def load(self):
        from kokoro import KPipeline

        default_kokoro_lang = LANG_MAP.get(self.default_lang, "e")
        logger.info(f"Loading Kokoro pipeline (lang={default_kokoro_lang})...")
        self.pipeline = KPipeline(lang_code=default_kokoro_lang)
        self.current_lang = default_kokoro_lang

        voices_path = Path(self.voices_dir)
        if voices_path.is_dir():
            self.available_voices = sorted(
                p.stem for p in voices_path.glob("*.pt")
            )
            self._preload_default_voice(default_kokoro_lang)
        else:
            self.available_voices = []
            logger.warning(f"Voices directory not found: {self.voices_dir}")

        self._loaded = True
        logger.info(
            f"Kokoro loaded ({len(self.available_voices)} voices, "
            f"default_lang={default_kokoro_lang})."
        )

        self._warmup(default_kokoro_lang)

    def _preload_default_voice(self, kokoro_lang: str) -> None:
        default_voice = DEFAULT_VOICES.get(kokoro_lang, "af_heart")
        voice_path = Path(self.voices_dir) / f"{default_voice}.pt"
        if voice_path.exists():
            import torch
            try:
                self._voice_cache[default_voice] = torch.load(
                    str(voice_path), map_location="cpu", weights_only=True
                )
                logger.info(f"Pre-loaded default voice '{default_voice}'")
            except Exception as e:
                logger.warning(f"Failed to pre-load voice '{default_voice}': {e}")

    def _warmup(self, kokoro_lang: str) -> None:
        try:
            logger.info("Running TTS warmup inference...")
            warmup_start = time.monotonic()
            default_voice = DEFAULT_VOICES.get(kokoro_lang, "af_heart")
            voice_arg = self._resolve_voice_arg(default_voice, kokoro_lang)
            for _, _, audio in self.pipeline("Hola", voice=voice_arg, speed=1.0):
                pass
            elapsed = time.monotonic() - warmup_start
            logger.info(f"TTS warmup completed in {elapsed:.2f}s")
        except Exception as e:
            logger.warning(f"TTS warmup failed (non-fatal): {e}")

    def _get_pipeline(self, lang_code: str):
        from kokoro import KPipeline

        with self._lock:
            if self.current_lang != lang_code or self.pipeline is None:
                logger.info(f"Switching TTS pipeline language: {self.current_lang} -> {lang_code}")
                try:
                    self.pipeline = KPipeline(lang_code=lang_code)
                    self.current_lang = lang_code
                except Exception as e:
                    logger.error(f"Failed to switch pipeline to lang '{lang_code}': {e}")
                    if self.pipeline is not None:
                        logger.warning(f"Falling back to current lang '{self.current_lang}'")
                    else:
                        raise
            return self.pipeline

    def _resolve_voice_arg(self, resolved_voice: str, kokoro_lang: str):
        with self._lock:
            if resolved_voice in self._voice_cache:
                return self._voice_cache[resolved_voice]

        voice_arg = resolved_voice
        if self.voices_dir and Path(self.voices_dir).is_dir():
            import torch
            voice_file = Path(self.voices_dir) / f"{resolved_voice}.pt"
            if voice_file.exists():
                voice_arg = torch.load(str(voice_file), map_location="cpu", weights_only=True)
                with self._lock:
                    self._voice_cache[resolved_voice] = voice_arg
                logger.debug(f"Cached voice '{resolved_voice}'")
        return voice_arg

    def _synthesize_inner(
        self,
        text: str,
        voice: str = "ef_dora",
        lang_code: str = "e",
        speed: float = 1.0,
    ) -> np.ndarray:
        kokoro_lang = LANG_MAP.get(lang_code, LANG_MAP.get(self.default_lang, "a"))

        resolved_voice = resolve_voice(voice, kokoro_lang, self.voices_dir)
        if resolved_voice != voice:
            logger.info(f"Voice '{voice}' mismatched for lang '{kokoro_lang}', using '{resolved_voice}' instead")

        pipeline = self._get_pipeline(kokoro_lang)
        voice_arg = self._resolve_voice_arg(resolved_voice, kokoro_lang)

        with self._lock:
            audio_chunks = []
            for _, _, audio in pipeline(text, voice=voice_arg, speed=speed):
                if audio is not None:
                    audio_np = audio.cpu().numpy() if hasattr(audio, 'cpu') else np.array(audio)
                    audio_chunks.append(audio_np)

        if not audio_chunks:
            return np.array([], dtype=np.float32)

        full_audio = np.concatenate(audio_chunks)

        peak = np.abs(full_audio).max()
        if peak > 0.95:
            full_audio = full_audio / peak * 0.95

        return full_audio.astype(np.float32)

    def synthesize_stream_chunks(
        self,
        text: str,
        voice: str = "ef_dora",
        lang_code: str = "e",
        speed: float = 1.0,
    ) -> Generator[np.ndarray, None, None]:
        kokoro_lang = LANG_MAP.get(lang_code, LANG_MAP.get(self.default_lang, "a"))

        resolved_voice = resolve_voice(voice, kokoro_lang, self.voices_dir)
        if resolved_voice != voice:
            logger.info(f"Voice '{voice}' mismatched for lang '{kokoro_lang}', using '{resolved_voice}' instead")

        # _get_pipeline and _resolve_voice_arg each acquire _lock internally for their
        # critical sections. We must NOT hold _lock across yield: a threading.Lock held
        # during a generator yield blocks any concurrent caller to _get_pipeline or
        # _synthesize_inner for the entire synthesis duration.
        pipeline = self._get_pipeline(kokoro_lang)
        voice_arg = self._resolve_voice_arg(resolved_voice, kokoro_lang)

        for _, _, audio in pipeline(text, voice=voice_arg, speed=speed):
            if audio is not None:
                audio_np = audio.cpu().numpy() if hasattr(audio, 'cpu') else np.array(audio)
                yield audio_np.astype(np.float32)

    def synthesize(
        self,
        text: str,
        voice: str = "ef_dora",
        lang_code: str = "e",
        speed: float = 1.0,
    ) -> np.ndarray:
        return self._synthesize_inner(text, voice=voice, lang_code=lang_code, speed=speed)

    def synthesize_to_wav_bytes(self, text: str, voice: str = "ef_dora",
                                 lang_code: str = "e", speed: float = 1.0) -> bytes:
        audio = self._synthesize_inner(text, voice=voice, lang_code=lang_code, speed=speed)
        if audio.size == 0:
            buf = io.BytesIO()
            sf.write(buf, np.zeros(1, dtype=np.float32), 24000, format="WAV", subtype="FLOAT")
            return buf.getvalue()
        buf = io.BytesIO()
        sf.write(buf, audio, 24000, format="WAV", subtype="FLOAT")
        return buf.getvalue()

    async def synthesize_async(self, text: str, voice: str = "ef_dora",
                                lang_code: str = "e", speed: float = 1.0) -> bytes:
        loop = asyncio.get_running_loop()
        wav = await loop.run_in_executor(
            self._executor,
            partial(self.synthesize_to_wav_bytes, text, voice, lang_code, speed),
        )
        return wav

    def shutdown(self):
        self._executor.shutdown(wait=False)


engine = KokoroEngine()