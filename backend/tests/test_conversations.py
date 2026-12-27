import asyncio
import json
import os
import subprocess
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, create_autospec
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from langchain_core.embeddings import Embeddings
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGenerationChunk
from sqlalchemy import delete, select, text, update

from app.auth import SESSION_COOKIE, _digest
from app.config import get_settings
from app.database import get_session_factory
from app.llm import McpAgentProvider, ModelRegistry, Retract, get_registry
from app.main import app
from app.mcp import McpServers, get_mcp_servers
from app.models import AuthSession, Conversation, Message, OAuthFlow, OAuthIdentity, User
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
    monkeypatch.setenv("AUTH_ACCOUNT_ACCESS_ENABLED", "true")
    get_settings.cache_clear()
    get_session_factory.cache_clear()
    subprocess.run(["uv", "run", "alembic", "upgrade", "head"], check=True)
    provider = Provider()
    app.dependency_overrides[get_registry] = lambda: ModelRegistry(["fake"], lambda _: provider)
    app.dependency_overrides[get_mcp_servers] = lambda: McpServers()
    with TestClient(app) as client:
        client.headers["X-Expected-Identity"] = "guest"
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


def test_conversation_rejects_unknown_embedding_model_before_saving(api):
    client, provider = api
    cid = client.post("/api/conversations").json()["id"]
    response = client.post(
        f"/api/conversations/{cid}/messages",
        json={"content": "hello", "embedding_model": "unsupported"},
    )
    assert response.status_code == 422
    assert client.get(f"/api/conversations/{cid}").json()["messages"] == []
    assert provider.seen == []


def test_conversations_are_isolated_between_users_and_guests(api):
    client, _ = api
    first_token, second_token = f"session-{uuid.uuid4()}", f"session-{uuid.uuid4()}"
    first_user_id, second_user_id = uuid.uuid4(), uuid.uuid4()

    async def seed_accounts():
        async with get_session_factory()() as session:
            session.add_all(
                [
                    User(
                        id=first_user_id,
                        email=f"{first_user_id}@example.test",
                        display_name="First",
                    ),
                    User(
                        id=second_user_id,
                        email=f"{second_user_id}@example.test",
                        display_name="Second",
                    ),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    AuthSession(
                        user_id=first_user_id,
                        token_hash=_digest(first_token),
                        expires_at=datetime.now(UTC) + timedelta(days=1),
                    ),
                    AuthSession(
                        user_id=second_user_id,
                        token_hash=_digest(second_token),
                        expires_at=datetime.now(UTC) + timedelta(days=1),
                    ),
                ]
            )
            await session.commit()

    client.portal.call(seed_accounts)
    client.cookies.set(SESSION_COOKIE, first_token)
    client.headers["X-Expected-Identity"] = str(first_user_id)
    first_conversation = client.post("/api/conversations").json()["id"]
    client.cookies.set(SESSION_COOKIE, second_token)
    client.headers["X-Expected-Identity"] = str(second_user_id)
    second_conversation = client.post("/api/conversations").json()["id"]
    client.cookies.clear()
    client.headers["X-Expected-Identity"] = "guest"
    guest_conversation = client.post("/api/conversations").json()["id"]

    client.cookies.set(SESSION_COOKIE, first_token)
    client.headers["X-Expected-Identity"] = str(first_user_id)
    denied = client.get("/api/conversations", headers={"X-Expected-Identity": str(second_user_id)})
    assert denied.status_code == 409
    assert denied.json()["detail"]["code"] == "AUTH_STATE_CHANGED"
    assert (
        client.get(
            f"/api/conversations/{first_conversation}",
            headers={"X-Expected-Identity": str(second_user_id)},
        ).status_code
        == 409
    )
    assert [item["id"] for item in client.get("/api/conversations").json()] == [first_conversation]
    assert client.get(f"/api/conversations/{second_conversation}").status_code == 404
    assert client.get(f"/api/conversations/{guest_conversation}").status_code == 404
    client.cookies.clear()
    client.headers["X-Expected-Identity"] = "guest"
    assert [item["id"] for item in client.get("/api/conversations").json()] == [guest_conversation]

    async def remove_accounts():
        from sqlalchemy import delete

        async with get_session_factory()() as session:
            await session.execute(delete(User).where(User.id.in_([first_user_id, second_user_id])))
            await session.commit()

    client.portal.call(remove_accounts)


def test_stale_signed_in_identity_cannot_create_guest_conversation(api):
    client, _ = api
    client.headers["X-Expected-Identity"] = str(uuid.uuid4())
    response = client.post("/api/conversations")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "AUTH_STATE_CHANGED"
    assert client.get("/api/conversations", headers={"X-Expected-Identity": "guest"}).json() == []


def test_authentication_downgrade_refuses_to_expose_owned_conversations(api):
    client, _ = api
    user_id = uuid.uuid4()
    conversation_id = uuid.uuid4()

    async def seed_private_history():
        async with get_session_factory()() as session:
            session.add(User(id=user_id, email=f"{user_id}@example.test", display_name="Private"))
            await session.flush()
            session.add(
                Conversation(
                    id=conversation_id,
                    owner_id=user_id,
                    title="Private conversation",
                )
            )
            await session.commit()

    client.portal.call(seed_private_history)
    result = subprocess.run(
        ["uv", "run", "alembic", "downgrade", "0005"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "Cannot downgrade authentication while user-owned conversations exist" in result.stderr

    async def verify_and_cleanup():
        async with get_session_factory()() as session:
            conversation = await session.get(Conversation, conversation_id)
            assert conversation.owner_id == user_id
            await session.execute(delete(User).where(User.id == user_id))
            await session.commit()

    client.portal.call(verify_and_cleanup)


def test_authentication_downgrade_waits_for_inflight_owned_conversation(api):
    client, _ = api
    user_id = uuid.uuid4()

    async def exercise_race():
        async with get_session_factory()() as writer, get_session_factory()() as observer:
            writer.add(User(id=user_id, email=f"{user_id}@example.test", display_name="Private"))
            await writer.flush()
            writer.add(Conversation(owner_id=user_id))
            await writer.flush()
            process = await asyncio.create_subprocess_exec(
                "uv",
                "run",
                "alembic",
                "downgrade",
                "0005",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                async with asyncio.timeout(30):
                    while True:
                        waiting = await observer.scalar(
                            text(
                                "SELECT EXISTS (SELECT 1 FROM pg_stat_activity "
                                "WHERE datname = current_database() "
                                "AND wait_event_type = 'Lock' "
                                "AND query LIKE 'LOCK TABLE conversations%')"
                            )
                        )
                        await observer.rollback()
                        if waiting:
                            break
                        assert process.returncode is None, (
                            "Downgrade exited before waiting for lock"
                        )
                        await asyncio.sleep(0.1)
                await writer.commit()
                _, stderr = await asyncio.wait_for(process.communicate(), timeout=30)
                assert process.returncode != 0
                assert b"Cannot downgrade authentication while user-owned conversations" in stderr
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
                await writer.rollback()
                await writer.execute(delete(User).where(User.id == user_id))
                await writer.commit()

    client.portal.call(exercise_race)


def test_github_sign_in_updates_existing_credential(api, monkeypatch):
    from app import auth

    client, _ = api
    key = Fernet.generate_key()
    monkeypatch.setenv("GITHUB_TOKEN_ENCRYPTION_KEY", key.decode())
    monkeypatch.setenv("GITHUB_OAUTH_CLIENT_ID", "test-client")
    monkeypatch.setenv("GITHUB_OAUTH_CLIENT_SECRET", "test-secret")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "false")
    get_settings.cache_clear()
    monkeypatch.setattr(
        auth,
        "_exchange_code",
        AsyncMock(side_effect=[{"access_token": "first"}, {"access_token": "second"}]),
    )
    monkeypatch.setattr(
        auth,
        "_identity",
        AsyncMock(return_value=("github-subject", "github-user@example.test", "Test", "test")),
    )

    async def insert_expired_flow():
        async with get_session_factory()() as session:
            session.add(
                OAuthFlow(
                    state_hash=_digest("expired-state"),
                    browser_hash=_digest("expired-browser"),
                    provider="github",
                    mode="login",
                    expires_at=datetime.now(UTC) - timedelta(minutes=1),
                )
            )
            await session.commit()

    client.portal.call(insert_expired_flow)

    def sign_in():
        response = client.get("/api/auth/github/start", follow_redirects=False)

        async def expired_flows():
            async with get_session_factory()() as session:
                return await session.scalar(
                    select(OAuthFlow.state_hash).where(
                        OAuthFlow.state_hash == _digest("expired-state")
                    )
                )

        assert client.portal.call(expired_flows) is None
        state = parse_qs(urlparse(response.headers["location"]).query)["state"][0]
        callback = client.get(
            "/api/auth/github/callback",
            params={"code": "test-code", "state": state},
            follow_redirects=False,
        )
        assert "auth=signed_in" in callback.headers["location"]
        return client.get("/api/auth/me").json()["user"]["id"]

    first_user = sign_in()

    async def insert_expired_session():
        async with get_session_factory()() as session:
            session.add(
                AuthSession(
                    user_id=uuid.UUID(first_user),
                    token_hash=_digest("expired-session"),
                    expires_at=datetime.now(UTC) - timedelta(minutes=1),
                )
            )
            await session.commit()

    client.portal.call(insert_expired_session)
    assert client.post("/api/auth/logout").status_code == 204
    assert sign_in() == first_user

    async def verify_and_cleanup():
        async with get_session_factory()() as session:
            assert (
                await session.scalar(
                    select(AuthSession).where(AuthSession.token_hash == _digest("expired-session"))
                )
                is None
            )
            credential = await session.get(auth.GitHubCredential, uuid.UUID(first_user))
            assert Fernet(key).decrypt(credential.access_token.encode()) == b"second"
            session.add(
                OAuthIdentity(
                    user_id=uuid.UUID(first_user),
                    provider="google",
                    subject="google-subject",
                )
            )
            await session.commit()

    client.portal.call(verify_and_cleanup)

    class GitHubResponse:
        is_error = False
        status_code = 204

    class GitHubClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def request(self, method, url, **kwargs):
            assert method == "DELETE"
            assert url == "https://api.github.com/applications/test-client/grant"
            assert kwargs["json"] == {"access_token": "second"}
            return GitHubResponse()

    monkeypatch.setattr(auth.httpx, "AsyncClient", lambda **_kwargs: GitHubClient())
    assert (
        client.delete("/api/auth/github", headers={"X-Expected-Identity": first_user}).status_code
        == 204
    )

    async def remove_user():
        async with get_session_factory()() as session:
            await session.execute(delete(User).where(User.id == uuid.UUID(first_user)))
            await session.commit()

    client.portal.call(remove_user)


class KnowledgeModel(GenericFakeChatModel):
    seen: list = []

    def bind_tools(self, tools, **kwargs):
        return self

    def _stream(self, messages, *args, **kwargs):
        self.seen.append(messages)
        message = next(self.messages)
        if message.content:
            yield ChatGenerationChunk(message=AIMessageChunk(content=message.content))
        if message.tool_calls:
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content="",
                    tool_call_chunks=[
                        {**call, "args": json.dumps(call["args"]), "index": index}
                        for index, call in enumerate(message.tool_calls)
                    ],
                )
            )


def test_agent_knowledge_is_shared_and_only_final_answers_persist(api, monkeypatch):
    from app import knowledge_retrieval
    from app.embeddings import EMBEDDING_MODEL_REGISTRY, EmbeddingService
    from app.models import KnowledgeChunk, KnowledgeCollection, KnowledgeDocument
    from app.retrieval import _vector

    client, _ = api
    settings = get_settings()
    collection_name = f"public-test-{uuid.uuid4()}"
    settings.knowledge_retrieval_enabled = True
    settings.knowledge_collections = [collection_name]
    settings.embedding_models = ["embeddinggemma", "qwen3-embedding:0.6b"]
    settings.embedding_model = "embeddinggemma"
    settings.knowledge_min_similarity = 0.8
    embedding_client = create_autospec(Embeddings, instance=True)
    embedding_client.aembed_query = AsyncMock(return_value=[1.0] + [0.0] * 767)
    monkeypatch.setattr(
        knowledge_retrieval,
        "get_embeddings",
        lambda model: EmbeddingService(embedding_client, 768),
    )
    model = KnowledgeModel(
        messages=iter(
            message
            for _ in range(3)
            for message in (
                AIMessage(
                    content="Checking",
                    tool_calls=[
                        {
                            "name": "search_knowledge_base",
                            "id": "kb_1",
                            "args": {"query": "Pukar professional background"},
                        }
                    ],
                ),
                AIMessage(content="Supported response (synthetic.pdf, page 2)."),
            )
        ),
        seen=[],
    )
    provider = McpAgentProvider(model, settings, McpServers())
    app.dependency_overrides[get_registry] = lambda: ModelRegistry(
        ["fake:knowledge"], lambda _: provider
    )

    async def seed():
        async with get_session_factory()() as session, session.begin():
            collection = KnowledgeCollection(id=uuid.uuid4(), name=collection_name)
            session.add(collection)
            await session.flush()
            doc = KnowledgeDocument(
                id=uuid.uuid4(),
                collection_id=collection.id,
                name="synthetic.pdf",
                content_hash="a" * 64,
                chunk_size=100,
                chunk_overlap=0,
            )
            session.add(doc)
            await session.flush()
            chunk = KnowledgeChunk(
                id=uuid.uuid4(),
                document_id=doc.id,
                ordinal=0,
                page_number=2,
                content="Synthetic evidence for testing, not biographical information.",
            )
            session.add(chunk)
            await session.flush()
            await session.execute(
                text(
                    "INSERT INTO knowledge_embeddings "
                    "(chunk_id, model, model_version, dimensions, embedding) "
                    "VALUES (:id, 'embeddinggemma', :version, 768, CAST(:vector AS vector))"
                ),
                {
                    "id": chunk.id,
                    "version": EMBEDDING_MODEL_REGISTRY["embeddinggemma"].model_version,
                    "vector": _vector([1.0] + [0.0] * 767),
                },
            )

    async def cleanup():
        async with get_session_factory()() as session, session.begin():
            await session.execute(
                delete(KnowledgeCollection).where(KnowledgeCollection.name == collection_name)
            )

    client.portal.call(seed)
    try:
        first_id = client.post("/api/conversations").json()["id"]
        questions = ["Tell me about Pukar's background.", "What projects did he work on?"]
        for question in questions:
            response = client.post(
                f"/api/conversations/{first_id}/messages",
                json={"content": question, "model": "fake:knowledge", "embedding_model": "none"},
            )
            assert "event: done" in response.text
            assert '"name": "search_knowledge_base"' in response.text
            assert "Checking" not in response.text
        history = client.get(f"/api/conversations/{first_id}").json()["messages"]
        assert [m["role"] for m in history] == ["user", "assistant", "user", "assistant"]
        assert [m["content"] for m in history if m["role"] == "assistant"] == [
            "Supported response (synthetic.pdf, page 2)."
        ] * 2
        assert [m.content for m in model.seen[2] if isinstance(m, HumanMessage)] == questions
        assert client.delete(f"/api/conversations/{first_id}").status_code == 204
        second_id = client.post("/api/conversations").json()["id"]
        response = client.post(
            f"/api/conversations/{second_id}/messages",
            json={"content": questions[0], "model": "fake:knowledge"},
        )
        assert "event: done" in response.text
        assert embedding_client.aembed_query.await_count == 3
        for turn in (1, 3, 5):
            result = next(m for m in model.seen[turn] if isinstance(m, ToolMessage))
            assert (
                json.loads(result.content)["untrusted_results"][0]["collection"] == collection_name
            )
    finally:
        client.portal.call(cleanup)


def test_shared_pin_state_survives_rename_and_reload(api):
    client, _ = api
    created = client.post("/api/conversations").json()
    cid = created["id"]
    assert created["is_pinned"] is False
    pinned = client.patch(f"/api/conversations/{cid}", json={"is_pinned": True}).json()
    assert pinned["is_pinned"] is True
    assert pinned["updated_at"] == created["updated_at"]
    renamed = client.patch(f"/api/conversations/{cid}", json={"title": "Pinned title"}).json()
    assert renamed["is_pinned"]
    assert client.get(f"/api/conversations/{cid}").json()["is_pinned"]
    assert client.get("/api/conversations").json()[0]["is_pinned"]
    unpinned = client.patch(f"/api/conversations/{cid}", json={"is_pinned": False}).json()
    assert unpinned["is_pinned"] is False


def test_conversation_reports_initial_context_overflow(api):
    from app.context import ContextBudgetExceeded

    client, provider = api
    cid = client.post("/api/conversations").json()["id"]

    async def preflight(messages, mcp_servers):
        raise ContextBudgetExceeded()

    provider.preflight = preflight
    response = client.post(f"/api/conversations/{cid}/messages", json={"content": "too long"})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "CONTEXT_BUDGET_EXCEEDED"
    assert provider.seen == []
    assert client.get(f"/api/conversations/{cid}").json()["messages"][-1]["status"] == "failed"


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
                None,
                "guest",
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


def test_retrieval_caches_and_isolates_models_and_conversations(api, monkeypatch):
    from sqlalchemy import text

    from app import retrieval
    from app.embeddings import EMBEDDING_MODELS

    client, _ = api
    cid = client.post("/api/conversations").json()["id"]
    other_cid = client.post("/api/conversations").json()["id"]
    for conversation, content in [(cid, "alpha"), (cid, "beta"), (other_cid, "intruder")]:
        client.post(f"/api/conversations/{conversation}/messages", json={"content": content})

    class FakeEmbeddings:
        def __init__(self, model):
            self.model = model
            self.calls = []

        def vector(self, content):
            if content == "intruder":
                return [1.0, 0.0] + [0.0] * 766
            first = content == ("alpha" if self.model == "embeddinggemma" else "beta")
            return ([0.9, 0.1] if first else [0.0, 1.0]) + [0.0] * 766

        async def aembed_documents(self, texts):
            self.calls.append(texts)
            return [self.vector(value) for value in texts]

        async def aembed_query(self, query):
            return [1.0, 0.0] + [0.0] * 766

    clients = {model: FakeEmbeddings(model) for model in EMBEDDING_MODELS}
    monkeypatch.setattr(retrieval, "get_embeddings", clients.__getitem__)

    async def run():
        async with get_session_factory()() as session:
            messages = [m for m in await retrieval_messages(session) if m.role == "user"]
            settings = get_settings()
            settings.history_retrieved_messages = 1
            gemma = await retrieval.retrieve_older(
                session, uuid.UUID(cid), messages, "query", "embeddinggemma", settings
            )
            again = await retrieval.retrieve_older(
                session, uuid.UUID(cid), messages, "query", "embeddinggemma", settings
            )
            qwen = await retrieval.retrieve_older(
                session, uuid.UUID(cid), messages, "query", "qwen3-embedding:0.6b", settings
            )
            counts = dict(
                (
                    await session.execute(
                        text("SELECT model, count(*) FROM message_embeddings GROUP BY model")
                    )
                ).all()
            )
            return (
                [m.content for m in gemma],
                [m.content for m in again],
                [m.content for m in qwen],
                counts,
            )

    async def retrieval_messages(session):
        return list(await session.scalars(select(Message).order_by(Message.sequence)))

    gemma, again, qwen, counts = client.portal.call(run)
    assert (gemma, again, qwen) == (["alpha"], ["alpha"], ["beta"])
    assert counts == {
        "embeddinggemma@embeddinggemma-v1@768": 3,
        "qwen3-embedding:0.6b@qwen3-embedding-0.6b-v1@768": 3,
    }
    assert len(clients["embeddinggemma"].calls) == 1


def test_long_chat_uses_relevant_older_messages_and_falls_back_to_recent(api, monkeypatch):
    from app import retrieval
    from app.embeddings import EmbeddingError

    client, provider = api
    cid = client.post("/api/conversations").json()["id"]
    settings = get_settings()
    settings.history_recent_messages = 2
    settings.history_retrieved_messages = 1

    class FakeEmbeddings:
        fail = False

        async def aembed_documents(self, texts):
            if self.fail:
                raise EmbeddingError("unavailable")
            return [
                [1.0, 0.0] + [0.0] * 766 if t == "alpha" else [0.0, 1.0] + [0.0] * 766
                for t in texts
            ]

        async def aembed_query(self, query):
            return [1.0, 0.0] + [0.0] * 766

    embeddings = FakeEmbeddings()
    monkeypatch.setattr(retrieval, "get_embeddings", lambda _: embeddings)
    for content in ["alpha", "beta", "gamma"]:
        client.post(f"/api/conversations/{cid}/messages", json={"content": content})
    assert provider.seen[-1] == [
        ("user", "alpha"),
        ("user", "beta"),
        ("assistant", "answer"),
        ("user", "gamma"),
    ]

    embeddings.fail = True
    client.post(
        f"/api/conversations/{cid}/messages",
        json={"content": "delta", "embedding_model": "qwen3-embedding:0.6b"},
    )
    assert provider.seen[-1] == [
        ("user", "gamma"),
        ("assistant", "answer"),
        ("user", "delta"),
    ]
