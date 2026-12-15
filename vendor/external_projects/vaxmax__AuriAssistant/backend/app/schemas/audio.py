from pydantic import BaseModel, Field


class TranscriptionResponse(BaseModel):
    text: str
    language: str | None = None
    latency_ms: float


class SynthesisRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000)
    voice: str = "ef_dora"
    language: str = "es"
    speed: float = Field(1.0, ge=0.5, le=3.0)


class VoiceInfo(BaseModel):
    id: str
    name: str