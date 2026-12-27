import asyncio
import logging
import uuid
from contextlib import suppress
from datetime import UTC, datetime
from typing import Annotated, Literal

import anyio
from fastapi import APIRouter, Depends, Header, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from .. import conversations as service
from ..auth import AuthenticatedUser, get_optional_user, require_expected_identity
from ..config import get_settings
from ..context import ContextBudgetExceeded
from ..database import get_session
from ..embeddings import resolve_embedding_model
from ..llm import Retract, ToolEnd, ToolStart, UnknownModelError
from ..mcp import UnknownMcpServerError
from ..models import Conversation
from ..retrieval import retrieve_older
from ..schemas import Message as LlmMessage
from ..schemas import validate_embedding_model
from .chat import Mcp, Registry, _sse, resolve_chat_provider

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/conversations", tags=["conversations"])
Session = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[AuthenticatedUser | None, Depends(get_optional_user)]
ExpectedIdentity = Annotated[str, Header(alias="X-Expected-Identity", min_length=1)]


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    is_pinned: bool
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
    title: str | None = Field(default=None, min_length=1, max_length=200)
    is_pinned: bool | None = None

    @model_validator(mode="after")
    def require_update(self):
        if not self.model_fields_set or any(
            getattr(self, field) is None for field in self.model_fields_set
        ):
            raise ValueError("Provide a title or is_pinned; values cannot be null")
        return self

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Title cannot be null")
        value = value.strip()
        if not value:
            raise ValueError("Title cannot be blank")
        return value


class Generate(BaseModel):
    content: str | None = Field(default=None, max_length=100000)
    retry: bool = False
    model: str | None = None
    mcp_servers: list[str] | None = None
    embedding_model: str | None = None

    _validate_embedding_model = field_validator("embedding_model")(validate_embedding_model)

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str | None) -> str | None:
        if value is not None:
            value = value.strip()
            if not value:
                raise ValueError("Message cannot be blank")
        return value


@router.post("", response_model=ConversationOut, status_code=201)
async def create(
    session: Session, user: CurrentUser, expected_identity: ExpectedIdentity
) -> Conversation:
    require_expected_identity(expected_identity, user)
    conversation = Conversation(owner_id=user.id if user else None)
    session.add(conversation)
    await session.commit()
    await session.refresh(conversation)
    return conversation


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    session: Session, user: CurrentUser, expected_identity: ExpectedIdentity
) -> list[Conversation]:
    require_expected_identity(expected_identity, user)
    result = await session.scalars(
        select(Conversation)
        .where(Conversation.owner_id == (user.id if user else None))
        .order_by(Conversation.updated_at.desc())
    )
    return list(result)


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get(
    conversation_id: uuid.UUID,
    session: Session,
    user: CurrentUser,
    expected_identity: ExpectedIdentity,
) -> ConversationDetail:
    require_expected_identity(expected_identity, user)
    await service.recover_stale(session)
    conversation = await service.get_conversation(
        session, conversation_id, user.id if user else None
    )
    messages = await service.get_messages(session, conversation_id)
    return ConversationDetail(
        **ConversationOut.model_validate(conversation).model_dump(),
        messages=[MessageOut.model_validate(m) for m in messages],
    )


@router.patch("/{conversation_id}", response_model=ConversationOut)
async def rename(
    conversation_id: uuid.UUID,
    body: Rename,
    session: Session,
    user: CurrentUser,
    expected_identity: ExpectedIdentity,
) -> Conversation:
    require_expected_identity(expected_identity, user)
    conversation = await service.get_conversation(
        session, conversation_id, user.id if user else None, lock=True
    )
    if body.title is not None:
        conversation.title = body.title
    if body.is_pinned is not None:
        conversation.is_pinned = body.is_pinned
    conversation.updated_at = (
        datetime.now(UTC) if body.title is not None else conversation.updated_at
    )
    if body.title is None:
        # Include the unchanged timestamp in UPDATE to bypass the column's onupdate default.
        flag_modified(conversation, "updated_at")
    await session.commit()
    return conversation


@router.delete("/{conversation_id}", status_code=204)
async def delete(
    conversation_id: uuid.UUID,
    session: Session,
    user: CurrentUser,
    expected_identity: ExpectedIdentity,
) -> Response:
    require_expected_identity(expected_identity, user)
    await service.recover_stale(session)
    conversation = await service.get_conversation(
        session, conversation_id, user.id if user else None, lock=True
    )
    if any(m.status == "streaming" for m in await service.get_messages(session, conversation_id)):
        raise HTTPException(409, "Conversation has a response in progress")
    await session.delete(conversation)
    await session.commit()
    return Response(status_code=204)


@router.post("/{conversation_id}/messages")
async def generate(
    conversation_id: uuid.UUID,
    body: Generate,
    session: Session,
    registry: Registry,
    mcp: Mcp,
    user: CurrentUser,
    expected_identity: ExpectedIdentity,
) -> StreamingResponse:
    require_expected_identity(expected_identity, user)
    if body.retry == (body.content is not None):
        raise HTTPException(422, "Provide content or request a retry")
    provider_error = None
    try:
        _, provider = await resolve_chat_provider(body.model, registry, mcp, user)
    except UnknownModelError:
        raise HTTPException(422, f"Unknown model: {body.model}") from None
    except HTTPException:
        raise
    except Exception as exc:
        provider_error = exc
        provider = None
    try:
        servers = mcp.resolve(body.mcp_servers)
    except UnknownMcpServerError as exc:
        raise HTTPException(422, f"Unknown MCP server: {exc}") from None
    try:
        selected_embedding_model = resolve_embedding_model(body.embedding_model, get_settings())
    except ValueError as exc:
        raise HTTPException(422, f"{exc}") from None
    await service.recover_stale(session)
    message_id, history = await service.start_generation(
        session, conversation_id, body.content, user.id if user else None
    )
    if provider is not None:
        try:
            if hasattr(provider, "preflight"):
                await provider.preflight(
                    [LlmMessage(role=m.role, content=m.content) for m in history], servers
                )
        except ContextBudgetExceeded:
            await service.finish_generation(message_id, "", "failed")
            raise HTTPException(400, detail={"code": "CONTEXT_BUDGET_EXCEEDED"}) from None
        except Exception as exc:
            provider_error = exc
            provider = None

    async def events():
        heartbeat = asyncio.create_task(service.heartbeat(message_id))
        text = ""
        status = "stopped"
        finalized = False
        try:
            yield _sse("message", {"id": str(message_id)})
            if provider_error is not None:
                raise provider_error
            assert provider is not None
            settings = get_settings()
            latest = history[-1:]
            previous = history[:-1]
            count = settings.history_recent_messages
            recent = previous[-count:] if count else []
            older = previous[:-count] if count else previous
            retrieved = (
                await retrieve_older(
                    session,
                    conversation_id,
                    older,
                    latest[0].content,
                    selected_embedding_model,
                    settings,
                )
                if latest
                else []
            )
            context = [
                LlmMessage(role=m.role, content=m.content) for m in [*retrieved, *recent, *latest]
            ]
            async for item in provider.stream(context, servers):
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
        except ContextBudgetExceeded:
            await service.finish_generation(message_id, "", "failed")
            finalized = True
            yield _sse(
                "error", {"code": "CONTEXT_BUDGET_EXCEEDED", "message": "Context budget exceeded"}
            )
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
