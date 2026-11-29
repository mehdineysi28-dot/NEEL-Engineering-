import io
import logging
import traceback
from contextlib import asynccontextmanager

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from kokoro_engine import engine, LANG_MAP, resolve_voice

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class SynthesizeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000)
    voice: str = "ef_dora"
    language: str = "es"
    speed: float = Field(1.0, ge=0.5, le=3.0)
    format: str = Field("wav", pattern="^(wav|raw|pcm)$")


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine.load()
    yield
    engine.shutdown()


app = FastAPI(title="Auri TTS Server", version="1.0.0", lifespan=lifespan)


@app.get("/health")
async def health():
    return {"status": "ok", "voices": len(engine.available_voices)}


@app.get("/voices")
async def list_voices():
    return {"voices": engine.available_voices}


@app.post("/synthesize")
async def synthesize(req: SynthesizeRequest):
    try:
        kokoro_lang = LANG_MAP.get(req.language, "a")
        if req.format in ("pcm", "raw"):
            audio = engine.synthesize(
                text=req.text, voice=req.voice,
                lang_code=kokoro_lang, speed=req.speed,
            )
            return Response(
                content=audio.tobytes(),
                media_type="application/octet-stream",
                headers={
                    "X-Sample-Rate": "24000",
                    "X-Channels": "1",
                    "X-Sample-Format": "float32",
                },
            )

        wav_bytes = await engine.synthesize_async(
            text=req.text,
            voice=req.voice,
            lang_code=kokoro_lang,
            speed=req.speed,
        )
        return Response(
            content=wav_bytes,
            media_type="audio/wav",
        )
    except Exception as e:
        logger.error(f"Synthesis failed: {e}\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail="Synthesis failed")


@app.post("/synthesize/stream")
async def synthesize_stream(req: SynthesizeRequest):
    try:
        kokoro_lang = LANG_MAP.get(req.language, "a")

        def generate():
            try:
                for audio_np in engine.synthesize_stream_chunks(
                    text=req.text,
                    voice=req.voice,
                    lang_code=kokoro_lang,
                    speed=req.speed,
                ):
                    pcm = audio_np.astype(np.float32).tobytes()
                    chunk_size = 2048
                    for i in range(0, len(pcm), chunk_size * 4):
                        yield pcm[i : i + chunk_size * 4]
            except Exception as e:
                logger.error(f"Stream generation failed: {e}\n{traceback.format_exc()}")

        return StreamingResponse(
            generate(),
            media_type="audio/x-pcm-stream",
            headers={
                "X-Sample-Rate": "24000",
                "X-Channels": "1",
                "X-Sample-Format": "float32",
            },
        )
    except Exception as e:
        logger.error(f"Stream setup failed: {e}\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail="Stream setup failed")