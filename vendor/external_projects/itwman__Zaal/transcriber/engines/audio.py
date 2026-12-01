"""
رمزگشایی صوت مشترک بین موتورها — پروژهٔ زال

با کتابخانهٔ PyAV (که همراه faster-whisper نصب می‌شود) هر فرمت صوتی/ویدیویی
(mp3، m4a، mp4، ogg و…) را بدون نیاز به نصب جداگانهٔ FFmpeg به PCM ‏۱۶kHz
مونو تبدیل می‌کند — همان فرمتی که Vosk و wav2vec2 لازم دارند.
"""

from __future__ import annotations

from typing import Iterator

SAMPLE_RATE = 16000


def _pcm(frame) -> bytes:
    """
    بایت‌های واقعی صدا در یک فریم s16 مونو.

    بافر plane در PyAV برای هم‌ترازی حافظه «پُر» (padded) می‌شود؛ اگر کل بافر
    خوانده شود، بین هر فریم مقداری دادهٔ بی‌معنی وارد صدا می‌شود (این خطا در
    نسخهٔ ۱ زال دقت Vosk را روی mp3/m4a به‌شدت پایین می‌آورد).
    """
    return bytes(frame.planes[0])[: frame.samples * 2]


def decode_pcm16_chunks(audio_path: str, chunk_seconds: float = 10.0) -> Iterator[bytes]:
    """
    فایل صوتی را به قطعات PCM ‏16-bit mono 16kHz تبدیل می‌کند.

    خروجی: قطعات bytes (هر قطعه حداکثر chunk_seconds ثانیه).
    """
    import av

    chunk_bytes = int(SAMPLE_RATE * 2 * chunk_seconds)  # 2 بایت به ازای هر نمونه
    buf = bytearray()

    with av.open(audio_path) as container:
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
        for frame in container.decode(stream):
            for rframe in resampler.resample(frame):
                buf.extend(_pcm(rframe))
                while len(buf) >= chunk_bytes:
                    yield bytes(buf[:chunk_bytes])
                    del buf[:chunk_bytes]
        # فلاش باقی‌ماندهٔ resampler
        for rframe in resampler.resample(None):
            buf.extend(_pcm(rframe))

    if buf:
        yield bytes(buf)


def get_duration(audio_path: str) -> float:
    """مدت فایل صوتی به ثانیه."""
    import av

    with av.open(audio_path) as container:
        if container.duration is not None:
            return float(container.duration) / av.time_base
        stream = container.streams.audio[0]
        if stream.duration is not None and stream.time_base is not None:
            return float(stream.duration * stream.time_base)
    return 0.0
