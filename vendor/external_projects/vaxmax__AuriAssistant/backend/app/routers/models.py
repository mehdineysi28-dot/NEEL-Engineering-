import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.config import settings
from app.services.llm import llm_service
from app.services.stt import stt_service
from app.services.tts import tts_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/models", tags=["models"])


class LoadModelRequest(BaseModel):
    model_id: str = Field(..., min_length=1, max_length=200, pattern=r'^[a-zA-Z0-9_.\-]+$')
    n_ctx: int = Field(default=settings.DEFAULT_LLM_CTX_SIZE, ge=512, le=131072)
    n_gpu_layers: int = Field(default=settings.DEFAULT_LLM_GPU_LAYERS, ge=-1, le=999)
    n_batch: int = Field(default=settings.DEFAULT_LLM_N_BATCH, ge=1, le=8192)
    flash_attn: bool = Field(default=settings.DEFAULT_LLM_FLASH_ATTN)


@router.get("/llm")
async def list_llm_models():
    models = await llm_service.get_models()
    return {"models": models}


@router.post("/llm/load")
async def load_llm_model(req: LoadModelRequest):
    success = await llm_service.ensure_model_loaded(
        req.model_id,
        n_ctx=req.n_ctx,
        n_gpu_layers=req.n_gpu_layers,
        n_batch=req.n_batch,
        flash_attn=req.flash_attn,
    )
    if not success:
        raise HTTPException(status_code=502, detail=f"Failed to load model '{req.model_id}'")
    return {"model_id": req.model_id, "loaded": True}


@router.post("/llm/unload")
async def unload_llm_model():
    success = await llm_service.unload_model()
    if not success:
        raise HTTPException(status_code=502, detail="Failed to unload model")
    return {"unloaded": True}


@router.get("/llm/health")
async def llm_health():
    healthy = await llm_service.health()
    return {"status": "ok" if healthy else "unavailable"}


@router.get("/stt")
async def list_stt_models():
    healthy = await stt_service.health()
    return {
        "available": healthy,
        "default": settings.DEFAULT_STT_MODEL,
    }


@router.get("/tts")
async def list_tts_models():
    voices = await tts_service.list_voices()
    return {
        "available": True,
        "default_voice": settings.DEFAULT_TTS_VOICE,
        "voices": [v.model_dump() for v in voices],
    }