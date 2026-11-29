import json
import logging
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import async_session, get_session
from app.models.conversation import Conversation, Message, ROLE_MAP
from app.schemas.chat import ChatRequest, ChatStreamDelta
from app.schemas.conversation import ConversationCreate
from app.services.llm import llm_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["chat"])


async def _get_or_create_conversation(
    req: ChatRequest, db: AsyncSession
) -> Conversation:
    if req.conversation_id is not None:
        conv = await db.get(Conversation, req.conversation_id)
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return conv

    create_data = ConversationCreate(
        language=req.language if req.language is not None else settings.DEFAULT_LANGUAGE,
        llm_model_id=req.llm_model_id if req.llm_model_id is not None else settings.DEFAULT_LLM_MODEL,
        system_prompt=req.system_prompt if req.system_prompt is not None else settings.DEFAULT_SYSTEM_PROMPT,
        temperature=req.temperature if req.temperature is not None else settings.DEFAULT_TEMPERATURE,
        top_p=req.top_p if req.top_p is not None else settings.DEFAULT_TOP_P,
        max_tokens=req.max_tokens if req.max_tokens is not None else settings.DEFAULT_MAX_TOKENS,
    )
    conv = Conversation(**create_data.model_dump())
    db.add(conv)
    await db.flush()
    return conv


async def _build_chat_history(db: AsyncSession, conv: Conversation) -> list[dict]:
    messages = []
    if conv.system_prompt:
        messages.append({"role": "system", "content": conv.system_prompt})

    subq = (
        select(Message.id)
        .where(Message.conversation_id == conv.id)
        .order_by(Message.created_at.desc())
        .limit(200)
        .subquery()
    )
    stmt = (
        select(Message.role, Message.content)
        .where(Message.id.in_(select(subq.c.id)))
        .order_by(Message.created_at.asc())
    )
    result = await db.execute(stmt)
    for role, content in result.all():
        role_str = ROLE_MAP.get(role, "user")
        messages.append({"role": role_str, "content": content})

    return messages


@router.post("/completions")
async def chat_completion(
    req: ChatRequest,
    db: AsyncSession = Depends(get_session),
):
    conv = await _get_or_create_conversation(req, db)

    user_msg = Message(
        conversation_id=conv.id,
        role=0,
        content=req.message,
    )
    db.add(user_msg)
    await db.flush()

    history = await _build_chat_history(db, conv)
    start = time.monotonic()

    try:
        result = await llm_service.chat_completion(
            messages=history,
            model=conv.llm_model_id or None,
            temperature=conv.temperature,
            top_p=conv.top_p,
            max_tokens=conv.max_tokens,
            stream=False,
        )
    except Exception as e:
        logger.error(f"LLM completion failed: {e}")
        raise HTTPException(status_code=502, detail="LLM service error")

    latency_ms = int((time.monotonic() - start) * 1000)

    assistant_content = result.get("choices", [{}])[0].get("message", {}).get("content", "")
    usage = result.get("usage", {})

    assistant_msg = Message(
        conversation_id=conv.id,
        role=1,
        content=assistant_content,
        tokens_in=usage.get("prompt_tokens", 0),
        tokens_out=usage.get("completion_tokens", 0),
        latency_ms=latency_ms,
    )
    db.add(assistant_msg)
    conv.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(assistant_msg)
    await db.refresh(conv)

    return {
        "conversation_id": conv.id,
        "message": {
            "role": "assistant",
            "content": assistant_content,
            "tokens_in": usage.get("prompt_tokens", 0),
            "tokens_out": usage.get("completion_tokens", 0),
            "latency_ms": latency_ms,
        },
    }


@router.websocket("/ws")
async def chat_stream(websocket: WebSocket):
    await websocket.accept()

    async with async_session() as db:
        try:
            data = await websocket.receive_json()
            if not isinstance(data, dict):
                await websocket.send_json(
                    ChatStreamDelta(type="error", content="Invalid request format").model_dump(exclude_none=True)
                )
                return
            try:
                req = ChatRequest(**data)
            except ValidationError as e:
                await websocket.send_json(
                    ChatStreamDelta(type="error", content=f"Validation error: {e.errors()[0]['msg']}").model_dump(exclude_none=True)
                )
                return

            conv = await _get_or_create_conversation(req, db)
            await db.commit()

            await websocket.send_json(
                ChatStreamDelta(type="info", conversation_id=conv.id).model_dump(exclude_none=True)
            )

            user_msg = Message(
                conversation_id=conv.id,
                role=0,
                content=req.message,
            )
            db.add(user_msg)
            await db.flush()

            history = await _build_chat_history(db, conv)

            total_content_parts: list[str] = []
            tokens_in = 0
            tokens_out = 0
            start = time.monotonic()

            try:
                stream = await llm_service.chat_completion(
                    messages=history,
                    model=conv.llm_model_id or None,
                    temperature=conv.temperature,
                    top_p=conv.top_p,
                    max_tokens=conv.max_tokens,
                    stream=True,
                )
                try:
                    async for token in stream:
                        total_content_parts.append(token)
                        await websocket.send_json(
                            ChatStreamDelta(type="token", content=token).model_dump(exclude_none=True)
                        )
                finally:
                    await stream.aclose()
            except Exception as e:
                logger.error(f"LLM stream error: {e}")
                await db.rollback()
                try:
                    await websocket.send_json(
                        ChatStreamDelta(type="error", content="LLM service error").model_dump(exclude_none=True)
                    )
                except Exception:
                    pass
                return

            total_content = "".join(total_content_parts)
            latency_ms = int((time.monotonic() - start) * 1000)

            if total_content.strip():
                try:
                    input_text = " ".join(m.get("content", "") for m in history)
                    in_resp = await llm_service.tokenize(input_text)
                    tokens_in = len(in_resp.get("tokens", []))
                    out_resp = await llm_service.tokenize(total_content)
                    tokens_out = len(out_resp.get("tokens", []))
                except Exception:
                    pass

                assistant_msg = Message(
                    conversation_id=conv.id,
                    role=1,
                    content=total_content,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    latency_ms=latency_ms,
                )
                db.add(assistant_msg)
                conv.updated_at = datetime.now(timezone.utc)
                await db.commit()
            else:
                await db.commit()

            await websocket.send_json(
                ChatStreamDelta(
                    type="done",
                    latency_ms=latency_ms,
                    conversation_id=conv.id,
                ).model_dump(exclude_none=True)
            )

        except WebSocketDisconnect:
            logger.info("WebSocket disconnected")
        except Exception as e:
            logger.error(f"Chat stream error: {e}")
            try:
                await websocket.send_json(
                    ChatStreamDelta(type="error", content="Internal error").model_dump(exclude_none=True)
                )
            except Exception:
                pass