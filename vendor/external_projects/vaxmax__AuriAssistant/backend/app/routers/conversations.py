import logging

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models.conversation import Conversation, Message, ROLE_MAP
from app.schemas.conversation import (
    ConversationCreate,
    ConversationListOut,
    ConversationOut,
    ConversationUpdate,
)
from app.schemas.message import MessageOut, MessageListOut
from app.services.llm import llm_service
from app.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


async def _get_message_count(db: AsyncSession, conv_id: int) -> int:
    result = await db.execute(
        select(func.count(Message.id)).where(Message.conversation_id == conv_id)
    )
    return result.scalar() or 0


@router.post("", response_model=ConversationOut, status_code=201)
async def create_conversation(
    data: ConversationCreate,
    db: AsyncSession = Depends(get_session),
):
    conv = Conversation(**data.model_dump())
    db.add(conv)
    await db.flush()
    await db.refresh(conv)

    result = ConversationOut.model_validate(conv)
    result.message_count = 0
    return result


@router.get("", response_model=ConversationListOut)
async def list_conversations(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_session),
):
    total_q = await db.execute(select(func.count(Conversation.id)))
    total = total_q.scalar() or 0

    subq = (
        select(Message.conversation_id, func.count(Message.id).label("msg_count"))
        .group_by(Message.conversation_id)
        .subquery()
    )

    stmt = (
        select(Conversation, func.coalesce(subq.c.msg_count, 0).label("msg_count"))
        .outerjoin(subq, Conversation.id == subq.c.conversation_id)
        .order_by(Conversation.updated_at.desc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(stmt)
    rows = result.all()

    convs_out = []
    for conv, msg_count in rows:
        c_out = ConversationOut.model_validate(conv)
        c_out.message_count = msg_count
        convs_out.append(c_out)

    return ConversationListOut(
        conversations=convs_out,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{conversation_id}", response_model=ConversationOut)
async def get_conversation(
    conversation_id: int,
    db: AsyncSession = Depends(get_session),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    msg_count = await _get_message_count(db, conv.id)
    result = ConversationOut.model_validate(conv)
    result.message_count = msg_count
    return result


@router.patch("/{conversation_id}", response_model=ConversationOut)
async def update_conversation(
    conversation_id: int,
    data: ConversationUpdate,
    db: AsyncSession = Depends(get_session),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    update_data = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    for key, value in update_data.items():
        setattr(conv, key, value)
    conv.updated_at = datetime.now(timezone.utc)

    await db.flush()
    await db.refresh(conv)

    msg_count = await _get_message_count(db, conv.id)
    result = ConversationOut.model_validate(conv)
    result.message_count = msg_count
    return result


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: int,
    db: AsyncSession = Depends(get_session),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    await db.delete(conv)


@router.delete("/{conversation_id}/messages/{message_id}", status_code=204)
async def delete_message(
    conversation_id: int,
    message_id: int,
    db: AsyncSession = Depends(get_session),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    msg = await db.get(Message, message_id)
    if not msg or msg.conversation_id != conversation_id:
        raise HTTPException(status_code=404, detail="Message not found")

    await db.delete(msg)
    conv.updated_at = datetime.now(timezone.utc)


@router.get("/{conversation_id}/messages", response_model=MessageListOut)
async def list_messages(
    conversation_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_session),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    total_q = await db.execute(
        select(func.count(Message.id)).where(Message.conversation_id == conversation_id)
    )
    total = total_q.scalar() or 0

    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(stmt)
    messages = result.scalars().all()

    msgs_out = []
    for m in messages:
        m_out = MessageOut.model_validate(m)
        msgs_out.append(m_out)

    return MessageListOut(
        messages=msgs_out,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/{conversation_id}/compact", response_model=MessageOut)
async def compact_conversation(
    conversation_id: int,
    db: AsyncSession = Depends(get_session),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
    )
    result = await db.execute(stmt)
    all_messages = result.scalars().all()

    if len(all_messages) < 3:
        raise HTTPException(status_code=400, detail="Not enough messages to compact")

    history_lines = []
    for msg in all_messages:
        role_label = ROLE_MAP.get(msg.role, "user")
        history_lines.append(f"{role_label}: {msg.content}")

    history_text = "\n\n".join(history_lines)
    system_prompt = conv.system_prompt or settings.DEFAULT_SYSTEM_PROMPT

    summarize_prompt = (
        f"A continuación tienes la transcripción completa de una conversación. "
        f"Resume de forma concisa toda la información clave, hechos, decisiones y datos mencionados, "
        f"de modo que el asistente pueda continuar la conversación como si tuviera el contexto completo. "
        f"No añadas información que no estuviera en la conversación original.\n\n"
        f"--- CONVERSACIÓN ---\n{history_text}\n\n--- FIN ---\n\nResumen:"
    )

    try:
        summarize_result = await llm_service.chat_completion(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": summarize_prompt},
            ],
            model=conv.llm_model_id or None,
            temperature=0.3,
            max_tokens=min(conv.max_tokens, 1024),
            stream=False,
        )
        summary_text = summarize_result.get("choices", [{}])[0].get("message", {}).get("content", "")
    except Exception as e:
        logger.error(f"Compact: summarization failed: {e}")
        raise HTTPException(status_code=502, detail="Failed to summarize conversation")

    await db.execute(delete(Message).where(Message.conversation_id == conv.id))

    summary_msg = Message(
        conversation_id=conv.id,
        role=2,
        content=f"[Resumen de conversación anterior]\n{summary_text.strip()}",
        tokens_in=0,
        tokens_out=0,
        latency_ms=0,
    )
    db.add(summary_msg)
    conv.updated_at = datetime.now(timezone.utc)
    await db.flush()
    await db.refresh(summary_msg)

    return MessageOut.model_validate(summary_msg)