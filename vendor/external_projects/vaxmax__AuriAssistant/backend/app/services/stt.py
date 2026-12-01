from __future__ import annotations

import asyncio
import logging
import time

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

STT_RETRIES = 2
STT_RETRY_DELAY_S = 1.0


class STTService:
    def __init__(self):
        self.base_url = settings.STT_MODEL_URL
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=30.0))

    async def health(self) -> bool:
        try:
            resp = await self.client.get(f"{self.base_url}/")
            return resp.status_code == 200
        except Exception:
            return False

    async def transcribe(
        self,
        audio_data: bytes,
        language: str | None = None,
        filename: str = "audio.webm",
        content_type: str = "audio/webm",
    ) -> dict:
        last_exc: Exception | None = None

        for attempt in range(STT_RETRIES + 1):
            try:
                start = time.monotonic()

                files = {"file": (filename, audio_data, content_type)}
                data = {}
                if language and language != "auto":
                    data["language"] = language
                data["response_format"] = "json"

                resp = await self.client.post(
                    f"{self.base_url}/inference",
                    files=files,
                    data=data,
                )
                resp.raise_for_status()
                result = resp.json()
                latency_ms = (time.monotonic() - start) * 1000

                text = result.get("text", "")
                detected_lang = language or result.get("language", "")

                return {
                    "text": text.strip(),
                    "language": detected_lang,
                    "latency_ms": round(latency_ms, 1),
                }
            except httpx.HTTPStatusError as e:
                detail = ""
                try:
                    detail = e.response.text
                except Exception:
                    detail = str(e)
                logger.error(f"STT transcription failed ({e.response.status_code}): {detail}")
                last_exc = e
                if e.response.status_code < 500 or attempt == STT_RETRIES:
                    raise
            except (httpx.ConnectError, httpx.TimeoutException) as e:
                logger.warning(f"STT connection error (attempt {attempt + 1}/{STT_RETRIES + 1}): {e}")
                last_exc = e
                if attempt == STT_RETRIES:
                    raise
            except Exception as e:
                logger.error(f"STT unexpected error: {e}")
                raise

            await asyncio.sleep(STT_RETRY_DELAY_S * (attempt + 1))

        raise last_exc  # type: ignore[misc]

    async def close(self):
        await self.client.aclose()


stt_service = STTService()