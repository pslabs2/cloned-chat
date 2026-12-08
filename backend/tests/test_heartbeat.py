import asyncio
import uuid

import pytest

from app import conversations


def test_heartbeat_recovers_from_database_error(monkeypatch, caplog):
    attempts = 0
    committed = []

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def execute(self, statement):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise ConnectionError("temporarily unavailable")

        async def commit(self):
            committed.append(True)

    async def sleep(_):
        if committed:
            raise asyncio.CancelledError

    monkeypatch.setattr(conversations, "get_session_factory", lambda: Session)
    monkeypatch.setattr(conversations.asyncio, "sleep", sleep)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(conversations.heartbeat(uuid.uuid4()))
    assert attempts == 2
    assert committed == [True]
    assert "Could not update message heartbeat" in caplog.text
