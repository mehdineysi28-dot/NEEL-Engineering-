from __future__ import annotations

import asyncio
import logging
import re
from typing import AsyncIterator

import httpx

from app.config import settings
from app.schemas.audio import VoiceInfo

logger = logging.getLogger(__name__)

_THINK_BLOCK_RE = re.compile(r'<think>[\s\S]*?</think>', re.DOTALL)
_CODE_BLOCK_RE = re.compile(r'```[\s\S]*?```', re.DOTALL)
_INLINE_CODE_RE = re.compile(r'`([^`]+)`')
_HTML_TAG_RE = re.compile(r'<[^>]+>')
_URL_RE = re.compile(r'https?://\S+')
_IMAGE_RE = re.compile(r'!\[([^\]]*)\]\([^)]*\)')
_LINK_RE = re.compile(r'\[([^\]]*)\]\([^)]*\)')
_HEADING_RE = re.compile(r'^#{1,6}\s+', re.MULTILINE)
_BOLD_ITALIC_RE = re.compile(r'(\*{1,3}|_{1,3})(.+?)\1', re.DOTALL)
_STRIKETHROUGH_RE = re.compile(r'~~(.+?)~~', re.DOTALL)
_BLOCKQUOTE_RE = re.compile(r'^>\s+', re.MULTILINE)
_HR_RE = re.compile(r'^---+$', re.MULTILINE)
_BULLET_RE = re.compile(r'^[-*+]\s+', re.MULTILINE)
_NUMBERED_RE = re.compile(r'^\d+\.\s+', re.MULTILINE)
_TABLE_SEP_RE = re.compile(r'\|')
_MULTI_NEWLINE_RE = re.compile(r'\n{3,}')
_MULTI_SPACE_RE = re.compile(r' {2,}')
_DASH_RE = re.compile(r'^\s*[-—]+\s*$', re.MULTILINE)
_PAREN_CONTENT_RE = re.compile(r'\(([^)]+)\)')

TTS_RETRIES = 2
TTS_RETRY_DELAY_S = 1.0


def sanitize_text_for_tts(text: str) -> str:
    out = _THINK_BLOCK_RE.sub('', text)
    out = _CODE_BLOCK_RE.sub(' ', out)
    out = _INLINE_CODE_RE.sub(r'\1', out)
    out = _HTML_TAG_RE.sub(' ', out)
    out = _IMAGE_RE.sub(r'\1', out)
    out = _LINK_RE.sub(r'\1', out)

    out = _URL_RE.sub(lambda m: m.group(0).replace('https://', '').replace('http://', '').split('/')[0].split('.')[0], out)

    out = _HEADING_RE.sub('', out)
    out = _BOLD_ITALIC_RE.sub(r'\2', out)
    out = _STRIKETHROUGH_RE.sub(r'\1', out)
    out = _BLOCKQUOTE_RE.sub('', out)
    out = _HR_RE.sub('', out)
    out = _BULLET_RE.sub('\u00b7 ', out)
    out = _NUMBERED_RE.sub('', out)
    out = _TABLE_SEP_RE.sub(' ', out)
    out = _DASH_RE.sub('', out)

    parens = _PAREN_CONTENT_RE.findall(out)
    for content in parens:
        has_non_alpha = any(c for c in content if not c.isalpha() and c not in ' .,;:!?áéíóúñüÁÉÍÓÚÑÜàèìòùÀÈÌÒÙâêîôûÂÊÎÔÛäëïöüÄËÏÖÜ')
        any_non_latin = any(ord(c) > 0x024F for c in content)
        if has_non_alpha or any_non_latin or len(content.split()) <= 2:
            out = out.replace(f'({content})', '', 1)

    out = out.replace('\\n', ' ')
    out = out.replace('\\t', ' ')
    out = _MULTI_NEWLINE_RE.sub('. ', out)
    out = _MULTI_SPACE_RE.sub(' ', out)
    out = out.strip()

    while '..' in out:
        out = out.replace('..', '.')

    return out


class TTSService:
    def __init__(self):
        self.base_url = settings.TTS_MODEL_URL
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=30.0))

    async def health(self) -> bool:
        try:
            resp = await self.client.get(f"{self.base_url}/health")
            return resp.status_code == 200
        except Exception:
            return False

    async def list_voices(self) -> list[VoiceInfo]:
        try:
            resp = await self.client.get(f"{self.base_url}/voices")
            resp.raise_for_status()
            data = resp.json()
            voices = []
            for vname in data.get("voices", []):
                voices.append(VoiceInfo(id=vname, name=vname))
            return voices
        except Exception as e:
            logger.error(f"Failed to list TTS voices: {e}")
            return []

    async def synthesize(
        self,
        text: str,
        voice: str = "ef_dora",
        language: str = "es",
        speed: float = 1.0,
    ) -> bytes:
        clean_text = sanitize_text_for_tts(text)
        if not clean_text.strip():
            clean_text = text
        last_exc: Exception | None = None

        for attempt in range(TTS_RETRIES + 1):
            try:
                resp = await self.client.post(
                    f"{self.base_url}/synthesize",
                    json={
                        "text": clean_text,
                        "voice": voice,
                        "language": language,
                        "speed": speed,
                        "format": "wav",
                    },
                )
                resp.raise_for_status()
                return resp.content
            except httpx.HTTPStatusError as e:
                detail = ""
                try:
                    detail = e.response.text
                except Exception:
                    detail = str(e)
                logger.error(f"TTS synthesis failed ({e.response.status_code}): {detail}")
                last_exc = e
                if e.response.status_code < 500 or attempt == TTS_RETRIES:
                    raise
            except (httpx.ConnectError, httpx.TimeoutException) as e:
                logger.warning(f"TTS connection error (attempt {attempt + 1}/{TTS_RETRIES + 1}): {e}")
                last_exc = e
                if attempt == TTS_RETRIES:
                    raise
            except Exception as e:
                logger.error(f"TTS synthesis connection error: {e}")
                raise

            await asyncio.sleep(TTS_RETRY_DELAY_S * (attempt + 1))

        raise last_exc  # type: ignore[misc]

    async def synthesize_stream(
        self,
        text: str,
        voice: str = "ef_dora",
        language: str = "es",
        speed: float = 1.0,
    ) -> AsyncIterator[bytes]:
        clean_text = sanitize_text_for_tts(text)
        if not clean_text.strip():
            clean_text = text
        try:
            async with self.client.stream(
                "POST",
                f"{self.base_url}/synthesize/stream",
                json={
                    "text": clean_text,
                    "voice": voice,
                    "language": language,
                    "speed": speed,
                    "format": "pcm",
                },
                timeout=httpx.Timeout(120.0, connect=30.0),
            ) as resp:
                resp.raise_for_status()
                async for chunk in resp.aiter_bytes():
                    yield chunk
        except httpx.HTTPStatusError as e:
            logger.error(f"TTS stream failed ({e.response.status_code})")
            raise
        except Exception as e:
            logger.error(f"TTS stream connection error: {e}")
            raise

    async def close(self):
        await self.client.aclose()


tts_service = TTSService()