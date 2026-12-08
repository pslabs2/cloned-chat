import asyncio
import logging
import uuid
from contextlib import suppress
from datetime import UTC, datetime
from typing import Annotated, Literal

import anyio
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import conversations as service
from ..database import get_session
from ..llm import Retract, ToolEnd, ToolStart, UnknownModelError
from ..mcp import UnknownMcpServerError
from ..models import Conversation
from .chat import Mcp, Registry, _sse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/conversations", tags=["conversations"])
Session = Annotated[AsyncSession, Depends(get_session)]


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    role: Literal["user", "assistant"]
    content: str
    status: Literal["streaming", "completed", "stopped", "failed"]
    created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class Rename(BaseModel):
    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Title cannot be blank")
        return value


class Generate(BaseModel):
    content: str | None = Field(default=None, max_length=100000)
    retry: bool = False
    model: str | None = None
    mcp_servers: list[str] | None = None

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str | None) -> str | None:
        if value is not None:
            value = value.strip()
            if not value:
                raise ValueError("Message cannot be blank")
        return value


@router.post("", response_model=ConversationOut, status_code=201)
async def create(session: Session) -> Conversation:
    conversation = Conversation()
    session.add(conversation)
    await session.commit()
    await session.refresh(conversation)
    return conversation


@router.get("", response_model=list[ConversationOut])
async def list_conversations(session: Session) -> list[Conversation]:
    result = await session.scalars(select(Conversation).order_by(Conversation.updated_at.desc()))
    return list(result)


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get(conversation_id: uuid.UUID, session: Session) -> ConversationDetail:
    await service.recover_stale(session)
    conversation = await service.get_conversation(session, conversation_id)
    messages = await service.get_messages(session, conversation_id)
    return ConversationDetail(
        **ConversationOut.model_validate(conversation).model_dump(),
        messages=[MessageOut.model_validate(m) for m in messages],
    )


@router.patch("/{conversation_id}", response_model=ConversationOut)
async def rename(conversation_id: uuid.UUID, body: Rename, session: Session) -> Conversation:
    conversation = await service.get_conversation(session, conversation_id, lock=True)
    conversation.title = body.title
    conversation.updated_at = datetime.now(UTC)
    await session.commit()
    return conversation


@router.delete("/{conversation_id}", status_code=204)
async def delete(conversation_id: uuid.UUID, session: Session) -> Response:
    await service.recover_stale(session)
    conversation = await service.get_conversation(session, conversation_id, lock=True)
    if any(m.status == "streaming" for m in await service.get_messages(session, conversation_id)):
        raise HTTPException(409, "Conversation has a response in progress")
    await session.delete(conversation)
    await session.commit()
    return Response(status_code=204)


@router.post("/{conversation_id}/messages")
async def generate(
    conversation_id: uuid.UUID, body: Generate, session: Session, registry: Registry, mcp: Mcp
) -> StreamingResponse:
    if body.retry == (body.content is not None):
        raise HTTPException(422, "Provide content or request a retry")
    try:
        model_id = registry.resolve(body.model)
    except UnknownModelError:
        raise HTTPException(422, f"Unknown model: {body.model}") from None
    try:
        servers = mcp.resolve(body.mcp_servers)
    except UnknownMcpServerError as exc:
        raise HTTPException(422, f"Unknown MCP server: {exc}") from None
    await service.recover_stale(session)
    message_id, history = await service.start_generation(session, conversation_id, body.content)

    async def events():
        heartbeat = asyncio.create_task(service.heartbeat(message_id))
        text = ""
        status = "stopped"
        finalized = False
        try:
            yield _sse("message", {"id": str(message_id)})
            async for item in registry.get(model_id).stream(history, servers):
                if isinstance(item, Retract):
                    text = ""
                elif isinstance(item, ToolStart):
                    yield _sse("tool_start", {"id": item.id, "name": item.name, "args": item.args})
                elif isinstance(item, ToolEnd):
                    yield _sse(
                        "tool_end", {"id": item.id, "status": item.status, "output": item.output}
                    )
                else:
                    text += item
            await service.finish_generation(message_id, text, "completed")
            finalized = True
            if text:
                yield _sse("token", {"content": text})
            yield _sse("done", {})
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Conversation generation failed")
            status = "failed"
            await service.finish_generation(message_id, "", status)
            finalized = True
            yield _sse("error", {"message": str(exc)})
        finally:
            heartbeat.cancel()
            with suppress(asyncio.CancelledError):
                try:
                    await heartbeat
                except Exception:
                    logger.exception("Message heartbeat failed")
            if not finalized:
                # Text not confirmed by the provider may precede a tool call.
                with anyio.CancelScope(shield=True):
                    await service.finish_generation(message_id, "", status)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
