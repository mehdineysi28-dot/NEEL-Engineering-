from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.conversation import ROLE_MAP


class MessageOut(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    created_at: datetime

    model_config = {"from_attributes": True}

    @field_validator("role", mode="before")
    @classmethod
    def convert_role(cls, v):
        if isinstance(v, int):
            return ROLE_MAP.get(v, "user")
        return v


class MessageListOut(BaseModel):
    messages: list[MessageOut]
    total: int
    limit: int
    offset: int