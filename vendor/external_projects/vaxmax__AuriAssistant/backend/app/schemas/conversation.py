from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ConversationCreate(BaseModel):
    title: str = Field(default="Nueva conversación", max_length=500)
    language: str = Field(default="es", max_length=10)
    llm_model_id: str = Field(default="")
    stt_model_id: str = Field(default="")
    tts_model_id: str = Field(default="")
    tts_voice: str = Field(default="")
    system_prompt: str = Field(default="")
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    top_p: float = Field(default=0.9, ge=0.0, le=1.0)
    max_tokens: int = Field(default=2048, ge=1, le=32768)


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=500)
    language: str | None = Field(default=None, max_length=10)
    llm_model_id: str | None = None
    stt_model_id: str | None = None
    tts_model_id: str | None = None
    tts_voice: str | None = None
    system_prompt: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    top_p: float | None = Field(default=None, ge=0.0, le=1.0)
    max_tokens: int | None = Field(default=None, ge=1, le=32768)


class ConversationOut(BaseModel):
    id: int
    title: str
    language: str
    llm_model_id: str
    stt_model_id: str
    tts_model_id: str
    tts_voice: str
    system_prompt: str
    temperature: float
    top_p: float
    max_tokens: int
    created_at: datetime
    updated_at: datetime
    message_count: int = 0

    model_config = {"from_attributes": True}


class ConversationListOut(BaseModel):
    conversations: list[ConversationOut]
    total: int
    limit: int
    offset: int