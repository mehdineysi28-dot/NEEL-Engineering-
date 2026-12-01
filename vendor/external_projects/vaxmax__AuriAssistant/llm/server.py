"""
LLM inference service with dynamic model loading.

One model loaded at a time. Swap costs ~2-5s for GPU offload.
Exposes OpenAI-compatible /v1/chat/completions plus custom /v1/models/load endpoint.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from llama_cpp import Llama
from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger(__name__)

lock = asyncio.Lock()
thread_lock = threading.Lock()
current_model: Llama | None = None
current_model_id: str | None = None
models_dir: Path = Path("/models")

SAFE_MODEL_ID_RE = re.compile(r'^[a-zA-Z0-9_.\-]+$')


class LoadModelRequest(BaseModel):
    model_id: str = Field(..., description="Model ID (filename without .gguf extension)")
    n_ctx: int = Field(default=8192, ge=512, le=131072)
    n_gpu_layers: int = Field(default=-1, description="-1 = all layers on GPU")
    n_batch: int = Field(default=2048, ge=1, le=8192, description="Prompt processing batch size")
    seed: int = Field(default=42)
    flash_attn: bool = Field(default=True, description="Enable Flash Attention for faster long-context inference")
    use_mlock: bool = Field(default=True, description="Lock model in RAM to prevent swap")
    use_mmap: bool = Field(default=True, description="Use memory-mapped file for model loading")


class ModelInfo(BaseModel):
    id: str
    loaded: bool


class GenerationRequest(BaseModel):
    messages: list[ChatMessage]
    model: str | None = None
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    top_p: float = Field(default=0.9, ge=0.0, le=1.0)
    max_tokens: int = Field(default=2048, ge=1, le=32768)
    stream: bool = False


class ChatMessage(BaseModel):
    role: str = Field(..., pattern=r'^(user|assistant|system|tool)$')
    content: str


def _find_model_file(model_id: str) -> Path:
    if not SAFE_MODEL_ID_RE.match(model_id):
        raise ValueError(f"Invalid model_id: {model_id!r}")
    for ext in [".gguf", ".GGUF"]:
        p = models_dir / f"{model_id}{ext}"
        if p.exists():
            return p
    raise FileNotFoundError(f"Model file not found for id '{model_id}'")


def _load_model_sync(model_id: str, n_ctx: int = 8192, n_gpu_layers: int = -1,
                      n_batch: int = 2048, seed: int = 42,
                      flash_attn: bool = True, use_mlock: bool = True,
                      use_mmap: bool = True) -> Llama:
    global current_model, current_model_id
    with thread_lock:
        logger.info(f"Loading model '{model_id}' (n_ctx={n_ctx}, n_gpu_layers={n_gpu_layers}, "
                    f"n_batch={n_batch}, flash_attn={flash_attn})...")
        start = time.monotonic()

        model_path = _find_model_file(model_id)

        old_model = current_model
        old_model_id = current_model_id
        current_model = None
        current_model_id = None

        try:
            new_model = Llama(
                model_path=str(model_path),
                n_ctx=n_ctx,
                n_gpu_layers=n_gpu_layers,
                n_batch=n_batch,
                seed=seed,
                flash_attn=flash_attn,
                use_mlock=use_mlock,
                use_mmap=use_mmap,
                verbose=False,
            )
            current_model = new_model
            current_model_id = model_id
        except Exception:
            current_model = old_model
            current_model_id = old_model_id
            raise

        if old_model is not None:
            # Do not call old_model.close() here: a streaming response may still hold a
            # reference to this object in its background thread. Python's reference counting
            # will call __del__ (which calls close()) once the last reference drops, so the
            # model is freed only after every active stream finishes.
            del old_model
            logger.info(f"Unloaded previous model '{old_model_id}'")

        elapsed = time.monotonic() - start
        logger.info(f"Model '{model_id}' loaded in {elapsed:.1f}s")

    _warmup_model(current_model)

    return current_model


def _warmup_model(model: Llama) -> None:
    try:
        logger.info("Running warmup inference...")
        warmup_start = time.monotonic()
        model.create_chat_completion(
            messages=[{"role": "user", "content": "hi"}],
            max_tokens=1,
            temperature=0.0,
        )
        elapsed = time.monotonic() - warmup_start
        logger.info(f"Warmup completed in {elapsed:.2f}s")
    except Exception as e:
        logger.warning(f"Warmup inference failed (non-fatal): {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"LLM service started. Models directory: {models_dir}")
    models = list(models_dir.glob("*.gguf")) + list(models_dir.glob("*.GGUF"))
    logger.info(f"Available models: {[m.stem for m in models]}")
    yield
    global current_model
    if current_model is not None:
        try:
            current_model.close()
        except Exception:
            pass
        del current_model
        current_model = None


app = FastAPI(title="Auri LLM Service", version="1.0.0", lifespan=lifespan)


@app.get("/health")
async def health():
    loaded = current_model_id is not None
    return {
        "status": "ok",
        "model_loaded": loaded,
        "model_id": current_model_id,
    }


@app.get("/v1/models")
async def list_models():
    model_files = list(models_dir.glob("*.gguf")) + list(models_dir.glob("*.GGUF"))
    models = []
    for mf in sorted(model_files):
        models.append({
            "id": mf.stem,
            "loaded": mf.stem == current_model_id,
        })
    return {
        "object": "list",
        "data": models,
    }


@app.post("/v1/models/load")
async def load_model(req: LoadModelRequest):
    async with lock:
        try:
            await asyncio.to_thread(
                _load_model_sync,
                req.model_id, req.n_ctx, req.n_gpu_layers,
                req.n_batch, req.seed, req.flash_attn,
                req.use_mlock, req.use_mmap,
            )
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            logger.error(f"Failed to load model: {e}")
            raise HTTPException(status_code=500, detail="Failed to load model")

    return {
        "model_id": req.model_id,
        "loaded": True,
        "n_ctx": req.n_ctx,
        "n_gpu_layers": req.n_gpu_layers,
        "n_batch": req.n_batch,
        "flash_attn": req.flash_attn,
    }


@app.post("/v1/models/unload")
async def unload_model():
    global current_model, current_model_id

    async with lock:
        if current_model is None:
            return {"model_id": None, "unloaded": True}
        model_id = current_model_id
        try:
            current_model.close()
        except Exception:
            pass
        del current_model
        current_model = None
        current_model_id = None

    logger.info(f"Model '{model_id}' unloaded")
    return {"model_id": model_id, "unloaded": True}


@app.post("/v1/chat/completions")
async def chat_completions(req: GenerationRequest):
    model_id = req.model or current_model_id
    if not model_id:
        raise HTTPException(status_code=400, detail="No model loaded. POST /v1/models/load first.")

    messages_dicts = [m.model_dump() for m in req.messages]

    if not req.stream:
        async with lock:
            if current_model_id != model_id:
                try:
                    await asyncio.to_thread(_load_model_sync, model_id)
                except Exception as e:
                    logger.error(f"Failed to load model: {e}")
                    raise HTTPException(status_code=500, detail="Failed to load model")
            model = current_model
            if model is None:
                raise HTTPException(status_code=503, detail="Model not available")
            try:
                response = await asyncio.to_thread(
                    model.create_chat_completion,
                    messages=messages_dicts,
                    temperature=req.temperature,
                    top_p=req.top_p,
                    max_tokens=req.max_tokens,
                    stream=False,
                )
            except Exception as e:
                logger.error(f"Generation failed: {e}")
                raise HTTPException(status_code=500, detail="Generation failed")
        return response

    async with lock:
        if current_model_id != model_id:
            try:
                await asyncio.to_thread(_load_model_sync, model_id)
            except Exception as e:
                logger.error(f"Failed to load model: {e}")
                raise HTTPException(status_code=500, detail="Failed to load model")
        model = current_model
        if model is None:
            raise HTTPException(status_code=503, detail="Model not available")

    async def generate():
        queue: asyncio.Queue[dict | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def _sync_stream():
            try:
                for chunk in model.create_chat_completion(
                    messages=messages_dicts,
                    temperature=req.temperature,
                    top_p=req.top_p,
                    max_tokens=req.max_tokens,
                    stream=True,
                ):
                    try:
                        loop.call_soon_threadsafe(queue.put_nowait, chunk)
                    except RuntimeError:
                        break
            except Exception as e:
                logger.error(f"Stream generation failed: {e}")
            finally:
                try:
                    loop.call_soon_threadsafe(queue.put_nowait, None)
                except RuntimeError:
                    pass

        thread = threading.Thread(target=_sync_stream, daemon=True)
        thread.start()

        try:
            while True:
                chunk = await queue.get()
                if chunk is None:
                    break
                yield f"data: {json.dumps(chunk)}\n\n"
            yield "data: [DONE]\n\n"
        finally:
            thread.join(timeout=30)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
    )


@app.post("/tokenize")
async def tokenize(req: dict):
    if current_model is None:
        raise HTTPException(status_code=400, detail="No model loaded")

    content = req.get("content", "")
    tokens = await asyncio.to_thread(current_model.tokenize, content.encode("utf-8"), special=True)
    return {"tokens": tokens.tolist() if hasattr(tokens, "tolist") else list(tokens)}