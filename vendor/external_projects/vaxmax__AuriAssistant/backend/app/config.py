from pydantic_settings import BaseSettings
from pathlib import Path


class Settings(BaseSettings):
    LLM_MODEL_URL: str = "http://llm:8080"
    STT_MODEL_URL: str = "http://stt:8080"
    TTS_MODEL_URL: str = "http://tts:8080"

    DATABASE_PATH: str = "/data/auri.db"
    MODELS_DIR: str = "/data/models"

    DEFAULT_LANGUAGE: str = "es"
    DEFAULT_SYSTEM_PROMPT: str = "Eres un asistente útil y amigable."
    DEFAULT_TEMPERATURE: float = 0.7
    DEFAULT_TOP_P: float = 0.9
    DEFAULT_MAX_TOKENS: int = 2048
    DEFAULT_LLM_MODEL: str = "Qwen2.5-14B-Instruct-Q4_K_M"
    DEFAULT_LLM_CTX_SIZE: int = 8192
    DEFAULT_LLM_GPU_LAYERS: int = -1
    DEFAULT_LLM_N_BATCH: int = 2048
    DEFAULT_LLM_FLASH_ATTN: bool = True
    DEFAULT_STT_MODEL: str = "whisper-large-v3-turbo"
    DEFAULT_TTS_VOICE: str = "ef_dora"

    MAX_CONVERSATIONS_LIMIT: int = 100
    MAX_MESSAGES_LIMIT: int = 200
    MAX_AUDIO_SIZE_MB: int = 50

    CORS_ORIGINS: list[str] = ["*"]

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()