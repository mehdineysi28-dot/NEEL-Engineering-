from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import AsyncIterator

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class LLMService:
    def __init__(self):
        self.base_url = settings.LLM_MODEL_URL
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=30.0))
        self._loaded_model: str | None = None
        self._lock = asyncio.Lock()

    async def health(self) -> bool:
        try:
            resp = await self.client.get(f"{self.base_url}/health")
            return resp.status_code == 200
        except Exception:
            return False

    async def get_models(self) -> list[dict]:
        try:
            resp = await self.client.get(f"{self.base_url}/v1/models")
            resp.raise_for_status()
            data = resp.json()
            return data.get("data", [])
        except Exception as e:
            logger.error(f"Failed to get models: {e}")
            return []

    async def ensure_model_loaded(
        self, model_id: str, n_ctx: int | None = None, n_gpu_layers: int | None = None,
        n_batch: int | None = None, flash_attn: bool | None = None,
    ) -> bool:
        async with self._lock:
            if self._loaded_model == model_id:
                return True

            logger.info(f"Requesting model load: {model_id}")
            try:
                payload: dict = {"model_id": model_id}
                if n_ctx is not None:
                    payload["n_ctx"] = n_ctx
                if n_gpu_layers is not None:
                    payload["n_gpu_layers"] = n_gpu_layers
                if n_batch is not None:
                    payload["n_batch"] = n_batch
                if flash_attn is not None:
                    payload["flash_attn"] = flash_attn

                resp = await self.client.post(
                    f"{self.base_url}/v1/models/load",
                    json=payload,
                    timeout=httpx.Timeout(300.0),
                )
                resp.raise_for_status()
                self._loaded_model = model_id
                logger.info(f"Model '{model_id}' loaded successfully")
                return True
            except Exception as e:
                logger.error(f"Failed to load model '{model_id}': {e}")
                self._loaded_model = None
                return False

    async def unload_model(self) -> bool:
        async with self._lock:
            try:
                resp = await self.client.post(f"{self.base_url}/v1/models/unload")
                resp.raise_for_status()
                self._loaded_model = None
                return True
            except Exception as e:
                logger.error(f"Failed to unload model: {e}")
                return False

    async def chat_completion(
        self,
        messages: list[dict],
        model: str | None = None,
        temperature: float = 0.7,
        top_p: float = 0.9,
        max_tokens: int = 2048,
        stream: bool = False,
    ) -> dict | AsyncIterator[str]:
        if model:
            loaded = await self.ensure_model_loaded(model)
            if not loaded:
                raise RuntimeError(f"Failed to load model '{model}'")

        payload = {
            "messages": messages,
            "model": model or self._loaded_model or settings.DEFAULT_LLM_MODEL,
            "temperature": temperature,
            "top_p": top_p,
            "max_tokens": max_tokens,
            "stream": stream,
        }

        if not stream:
            try:
                resp = await self.client.post(
                    f"{self.base_url}/v1/chat/completions",
                    json=payload,
                    timeout=httpx.Timeout(300.0),
                )
                resp.raise_for_status()
                return resp.json()
            except (httpx.ConnectError, httpx.RemoteProtocolError):
                self._loaded_model = None
                raise
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (400, 503):
                    self._loaded_model = None
                raise

        return self._stream_completion(payload)

    async def _stream_completion(self, payload: dict) -> AsyncIterator[str]:
        try:
            async with self.client.stream(
                "POST",
                f"{self.base_url}/v1/chat/completions",
                json=payload,
                timeout=httpx.Timeout(300.0),
            ) as resp:
                try:
                    resp.raise_for_status()
                except httpx.HTTPStatusError as e:
                    if e.response.status_code in (400, 503):
                        self._loaded_model = None
                    raise
                async for line in resp.aiter_lines():
                    if line.startswith("data: "):
                        data = line[6:]
                        if data.strip() == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                            delta = chunk.get("choices", [{}])[0].get("delta", {})
                            content = delta.get("content", "")
                            if content:
                                yield content
                        except json.JSONDecodeError:
                            logger.warning("Failed to parse streaming chunk")
                            continue
        except (httpx.ConnectError, httpx.RemoteProtocolError):
            self._loaded_model = None
            raise

    async def tokenize(self, text: str) -> dict:
        try:
            resp = await self.client.post(
                f"{self.base_url}/tokenize",
                json={"content": text},
            )
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            logger.error(f"Tokenize failed: {e}")
            return {}

    async def close(self):
        await self.client.aclose()


llm_service = LLMService()