import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from fastapi.responses import Response, StreamingResponse

from app.config import settings
from app.schemas.audio import SynthesisRequest, TranscriptionResponse, VoiceInfo
from app.services.stt import stt_service
from app.services.tts import tts_service

logger = logging.getLogger(__name__)

MAX_AUDIO_BYTES = settings.MAX_AUDIO_SIZE_MB * 1024 * 1024

router = APIRouter(prefix="/api/audio", tags=["audio"])


@router.post("/transcribe", response_model=TranscriptionResponse)
async def transcribe_audio(
    file: UploadFile = File(...),
    language: str | None = Form(default=None),
):
    if file.size is not None and file.size > MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Audio file too large (max {settings.MAX_AUDIO_SIZE_MB}MB)",
        )

    audio_data = await file.read()

    if len(audio_data) > MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Audio file too large (max {settings.MAX_AUDIO_SIZE_MB}MB)",
        )

    content_type = file.content_type or "audio/wav"
    ext = "wav"
    if content_type:
        if "ogg" in content_type:
            ext = "ogg"
        elif "webm" in content_type:
            ext = "webm"
        elif "wav" in content_type:
            ext = "wav"
        elif "mp3" in content_type:
            ext = "mp3"
        elif "mp4" in content_type or "m4a" in content_type:
            ext = "m4a"
    filename = f"recording.{ext}"

    try:
        result = await stt_service.transcribe(
            audio_data=audio_data,
            language=language,
            filename=filename,
            content_type=content_type,
        )
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="STT service unavailable")
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="STT service timeout")
    except httpx.HTTPStatusError as e:
        detail = f"STT error {e.response.status_code}"
        try:
            body = e.response.text[:200]
            if body:
                detail = f"STT error: {body}"
        except Exception:
            pass
        raise HTTPException(status_code=502, detail=detail)
    except Exception as e:
        logger.error(f"Transcription failed: {e}")
        raise HTTPException(status_code=502, detail="STT service error")

    return TranscriptionResponse(**result)


@router.post("/synthesize")
async def synthesize_speech(req: SynthesisRequest):
    try:
        audio_data = await tts_service.synthesize(
            text=req.text,
            voice=req.voice,
            language=req.language,
            speed=req.speed,
        )
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="TTS service unavailable")
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="TTS service timeout")
    except httpx.HTTPStatusError as e:
        detail = f"TTS error {e.response.status_code}"
        try:
            body = e.response.text[:200]
            if body:
                detail = f"TTS error: {body}"
        except Exception:
            pass
        raise HTTPException(status_code=502, detail=detail)
    except Exception as e:
        logger.error(f"Synthesis failed: {e}")
        raise HTTPException(status_code=502, detail="TTS service error")

    return Response(
        content=audio_data,
        media_type="audio/wav",
        headers={
            "X-Sample-Rate": "24000",
            "X-Channels": "1",
        },
    )


@router.post("/synthesize/stream")
async def synthesize_speech_stream(req: SynthesisRequest):
    async def audio_stream():
        try:
            async for chunk in tts_service.synthesize_stream(
                text=req.text,
                voice=req.voice,
                language=req.language,
                speed=req.speed,
            ):
                yield chunk
        except Exception as e:
            logger.error(f"TTS streaming failed: {e}")
            raise

    return StreamingResponse(
        audio_stream(),
        media_type="audio/x-pcm-stream",
        headers={
            "X-Sample-Rate": "24000",
            "X-Channels": "1",
            "X-Sample-Format": "float32",
        },
    )


@router.get("/voices", response_model=list[VoiceInfo])
async def list_voices():
    voices = await tts_service.list_voices()
    return voices


@router.get("/stt/health")
async def stt_health():
    healthy = await stt_service.health()
    return {"status": "ok" if healthy else "unavailable"}


@router.get("/tts/health")
async def tts_health():
    healthy = await tts_service.health()
    return {"status": "ok" if healthy else "unavailable"}