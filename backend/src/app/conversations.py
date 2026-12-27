import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .database import get_session_factory
from .models import Conversation, Message

logger = logging.getLogger(__name__)
STALE_AFTER = timedelta(minutes=2)


@dataclass(frozen=True)
class HistoryMessage:
    id: uuid.UUID
    role: Literal["user", "assistant"]
    content: str


async def recover_stale(session: AsyncSession) -> None:
    await session.execute(
        update(Message)
        .where(
            Message.status == "streaming",
            Message.updated_at < datetime.now(UTC) - STALE_AFTER,
        )
        .values(status="failed", updated_at=datetime.now(UTC))
    )
    await session.commit()


async def recovery_loop() -> None:
    while True:
        try:
            async with get_session_factory()() as session:
                await recover_stale(session)
        except Exception:
            logger.exception("Could not recover stale messages")
        await asyncio.sleep(30)


async def heartbeat(message_id: uuid.UUID) -> None:
    while True:
        await asyncio.sleep(15)
        try:
            async with get_session_factory()() as session:
                await session.execute(
                    update(Message)
                    .where(Message.id == message_id, Message.status == "streaming")
                    .values(updated_at=datetime.now(UTC))
                )
                await session.commit()
        except Exception:
            logger.exception("Could not update message heartbeat")


async def get_conversation(
    session: AsyncSession, conversation_id: uuid.UUID, owner_id: uuid.UUID | None = None, lock=False
) -> Conversation:
    query = select(Conversation).where(
        Conversation.id == conversation_id, Conversation.owner_id == owner_id
    )
    if lock:
        query = query.with_for_update()
    conversation = await session.scalar(query)
    if not conversation:
        raise HTTPException(404, "Conversation not found")
    return conversation


async def get_messages(session: AsyncSession, conversation_id: uuid.UUID) -> list[Message]:
    result = await session.scalars(
        select(Message).where(Message.conversation_id == conversation_id).order_by(Message.sequence)
    )
    return list(result)


async def start_generation(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    content: str | None,
    owner_id: uuid.UUID | None = None,
) -> tuple[uuid.UUID, list[HistoryMessage]]:
    conversation = await get_conversation(session, conversation_id, owner_id, lock=True)
    messages = await get_messages(session, conversation_id)
    if any(m.status == "streaming" for m in messages):
        raise HTTPException(409, "Conversation already has a response in progress")
    if content is None:
        if not messages or messages[-1].role != "assistant" or messages[-1].status != "failed":
            raise HTTPException(409, "Only the latest failed response can be retried")
    else:
        if not messages:
            conversation.title = " ".join(content.split())[:200]
        user = Message(
            conversation_id=conversation_id, role="user", content=content, status="completed"
        )
        session.add(user)
        await session.flush()
        messages.append(user)
    history = [
        HistoryMessage(id=m.id, role="user" if m.role == "user" else "assistant", content=m.content)
        for m in messages
        if m.role == "user" or (m.role == "assistant" and m.status == "completed")
    ]
    assistant = Message(
        conversation_id=conversation_id, role="assistant", content="", status="streaming"
    )
    session.add(assistant)
    conversation.updated_at = datetime.now(UTC)
    await session.commit()
    return assistant.id, history


async def finish_generation(message_id: uuid.UUID, content: str, status: str) -> None:
    async with get_session_factory()() as session:
        result = await session.execute(
            update(Message)
            .where(Message.id == message_id, Message.status == "streaming")
            .values(content=content, status=status, updated_at=datetime.now(UTC))
        )
        if result.rowcount != 1:
            raise RuntimeError("The streaming response is no longer active")
        await session.commit()
