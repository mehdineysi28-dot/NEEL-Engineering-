import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import init_db
from app.routers import audio, chat, conversations, models
from app.services.llm import llm_service
from app.services.stt import stt_service
from app.services.tts import tts_service

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing database...")
    await init_db()
    logger.info("Database initialized")
    yield
    logger.info("Shutting down...")
    for svc in [llm_service, stt_service, tts_service]:
        try:
            await svc.close()
        except Exception as e:
            logger.error(f"Error closing service: {e}")


app = FastAPI(
    title="AuriAssistant API",
    description="Local voice assistant backend - LLM orchestration, STT, TTS, conversation management",
    version="0.1.0",
    lifespan=lifespan,
)

cors_origins = settings.CORS_ORIGINS
allow_credentials = True if cors_origins != ["*"] else False

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(conversations.router)
app.include_router(chat.router)
app.include_router(audio.router)
app.include_router(models.router)


@app.get("/health")
async def health():
    return {"status": "ok", "version": "0.1.0"}


@app.get("/")
async def root():
    return {
        "name": "AuriAssistant API",
        "version": "0.1.0",
        "docs": "/docs",
    }