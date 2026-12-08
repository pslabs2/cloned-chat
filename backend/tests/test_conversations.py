import os
import subprocess
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.config import get_settings
from app.database import get_session_factory
from app.llm import ModelRegistry, Retract, get_registry
from app.main import app
from app.mcp import McpServers, get_mcp_servers
from app.models import Message
from app.routers.conversations import Generate, generate

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"),
    reason="TEST_DATABASE_URL requires a disposable PostgreSQL database",
)


class Provider:
    def __init__(self):
        self.seen = []
        self.fail = False

    async def stream(self, messages, mcp_servers=()):
        self.seen.append([(m.role, m.content) for m in messages])
        yield "intermediate"
        yield Retract()
        if self.fail:
            raise RuntimeError("provider failed")
        yield "answer"


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    get_settings.cache_clear()
    get_session_factory.cache_clear()
    subprocess.run(["uv", "run", "alembic", "upgrade", "head"], check=True)
    provider = Provider()
    app.dependency_overrides[get_registry] = lambda: ModelRegistry(["fake"], lambda _: provider)
    app.dependency_overrides[get_mcp_servers] = lambda: McpServers()
    with TestClient(app) as client:
        yield client, provider

        async def cleanup():
            async with get_session_factory()() as session:
                from sqlalchemy import delete

                from app.models import Conversation

                await session.execute(delete(Conversation))
                await session.commit()
            await get_session_factory().kw["bind"].dispose()

        client.portal.call(cleanup)
    app.dependency_overrides.clear()
    get_settings.cache_clear()
    get_session_factory.cache_clear()


def test_conversation_history_retry_and_cascade(api):
    client, provider = api
    created = client.post("/api/conversations")
    assert created.status_code == 201
    cid = created.json()["id"]
    response = client.post(f"/api/conversations/{cid}/messages", json={"content": "first question"})
    assert "answer" in response.text and "intermediate" not in response.text
    history = client.get(f"/api/conversations/{cid}").json()
    assert history["title"] == "first question"
    assert [(m["role"], m["content"], m["status"]) for m in history["messages"]] == [
        ("user", "first question", "completed"),
        ("assistant", "answer", "completed"),
    ]
    provider.fail = True
    response = client.post(f"/api/conversations/{cid}/messages", json={"content": "second"})
    assert "event: error" in response.text and "intermediate" not in response.text
    assert client.get(f"/api/conversations/{cid}").json()["messages"][-1]["status"] == "failed"
    provider.fail = False
    assert (
        "event: done"
        in client.post(f"/api/conversations/{cid}/messages", json={"retry": True}).text
    )
    assert provider.seen[-1] == [
        ("user", "first question"),
        ("assistant", "answer"),
        ("user", "second"),
    ]
    messages = client.get(f"/api/conversations/{cid}").json()["messages"]
    assert [m["role"] for m in messages].count("user") == 2
    assert (
        client.patch(f"/api/conversations/{cid}", json={"title": "renamed"}).json()["title"]
        == "renamed"
    )
    assert client.get("/api/conversations").json()[0]["title"] == "renamed"
    assert client.delete(f"/api/conversations/{cid}").status_code == 204
    assert client.get(f"/api/conversations/{cid}").status_code == 404

    async def remaining():
        async with get_session_factory()() as session:
            return list(
                await session.scalars(
                    select(Message).where(Message.conversation_id == uuid.UUID(cid))
                )
            )

    assert client.portal.call(remaining) == []


def test_stale_stream_recovery(api):
    client, _ = api
    cid = client.post("/api/conversations").json()["id"]
    client.post(f"/api/conversations/{cid}/messages", json={"content": "hello"})

    async def make_stale():
        async with get_session_factory()() as session:
            await session.execute(
                update(Message)
                .where(Message.role == "assistant")
                .values(status="streaming", updated_at=datetime.now(UTC) - timedelta(minutes=3))
            )
            await session.commit()

    client.portal.call(make_stale)
    assert client.get(f"/api/conversations/{cid}").json()["messages"][-1]["status"] == "failed"
    assert (
        "event: done"
        in client.post(f"/api/conversations/{cid}/messages", json={"retry": True}).text
    )


def test_stopped_stream_saves_user_and_releases_conversation(api):
    client, provider = api
    cid = client.post("/api/conversations").json()["id"]

    async def interrupted():
        async with get_session_factory()() as session:
            response = await generate(
                uuid.UUID(cid),
                Generate(content="keep this"),
                session,
                ModelRegistry(["fake"], lambda _: provider),
                McpServers(),
            )
            stream = response.body_iterator
            await anext(stream)
            await stream.aclose()

    client.portal.call(interrupted)
    messages = client.get(f"/api/conversations/{cid}").json()["messages"]
    assert [(m["role"], m["content"], m["status"]) for m in messages] == [
        ("user", "keep this", "completed"),
        ("assistant", "", "stopped"),
    ]
    assert (
        "event: done"
        in client.post(f"/api/conversations/{cid}/messages", json={"content": "continue"}).text
    )
