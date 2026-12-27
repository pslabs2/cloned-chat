import asyncio
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError
from sqlalchemy.orm.attributes import get_history, set_committed_value

from app.models import Conversation
from app.routers import conversations
from app.routers.conversations import Rename


@pytest.mark.parametrize(
    "body", [{}, {"title": ""}, {"title": " "}, {"title": None}, {"is_pinned": None}]
)
def test_invalid_conversation_updates_are_rejected(body):
    with pytest.raises(ValidationError):
        Rename(**body)


def test_pinning_preserves_title_and_recency_and_rename_preserves_pin(monkeypatch):
    original_timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    conversation = Conversation(
        id=uuid.uuid4(), title="Original title", updated_at=original_timestamp, is_pinned=False
    )
    set_committed_value(conversation, "updated_at", original_timestamp)
    monkeypatch.setattr(
        conversations.service, "get_conversation", AsyncMock(return_value=conversation)
    )
    session = AsyncMock()

    async def run():
        await conversations.rename(conversation.id, Rename(is_pinned=True), session, None, "guest")
        assert conversation.is_pinned is True
        assert conversation.title == "Original title"
        assert conversation.updated_at == original_timestamp
        assert get_history(conversation, "updated_at").has_changes()
        await conversations.rename(
            conversation.id, Rename(title="  Renamed  "), session, None, "guest"
        )
        assert conversation.title == "Renamed"
        assert conversation.is_pinned is True
        assert conversation.updated_at > original_timestamp
        await conversations.rename(conversation.id, Rename(is_pinned=False), session, None, "guest")
        assert conversation.is_pinned is False
        assert session.commit.await_count == 3

    asyncio.run(run())
