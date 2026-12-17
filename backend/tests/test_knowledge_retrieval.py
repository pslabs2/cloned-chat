import asyncio
import os
import subprocess
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, create_autospec

import pytest
from langchain_core.embeddings import Embeddings
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import knowledge_retrieval
from app.config import Settings
from app.embeddings import EMBEDDING_MODEL_REGISTRY, EmbeddingError, EmbeddingService
from app.models import KnowledgeChunk, KnowledgeCollection, KnowledgeDocument
from app.retrieval import _vector


@pytest.fixture
def embedding_client(monkeypatch):
    settings = Settings(
        _env_file=None,
        embedding_models=["embeddinggemma", "qwen3-embedding:0.6b"],
        embedding_model="embeddinggemma",
        knowledge_retrieval_enabled=True,
        knowledge_collections=["approved"],
    )
    client = create_autospec(Embeddings, instance=True)
    client.aembed_query = AsyncMock(return_value=[1.0] + [0.0] * 767)
    service = EmbeddingService(client, 768)
    monkeypatch.setattr(knowledge_retrieval, "get_settings", lambda: settings)
    monkeypatch.setattr(knowledge_retrieval, "get_embeddings", lambda model: service)
    return client


@pytest.mark.parametrize(
    "query,options",
    [
        (" ", {}),
        ("query", {"top_k": 0}),
        ("query", {"min_similarity": float("nan")}),
        ("query", {"min_similarity": float("inf")}),
        ("query", {"min_similarity": 1.1}),
        ("query", {"min_similarity": -1.1}),
        ("query", {"max_context_chars": 0}),
        ("query", {"collections": []}),
        ("query", {"collections": "not-a-list"}),
        ("query", {"collections": [" "]}),
        ("query", {"collections": ["bad\x00name"]}),
        ("query", {"model": "none"}),
        ("query", {"model": "unknown"}),
    ],
)
def test_invalid_arguments_fail_before_embedding(embedding_client, query, options):
    session = AsyncMock()
    with pytest.raises(ValueError):
        asyncio.run(knowledge_retrieval.retrieve_knowledge(session, query, **options))
    embedding_client.aembed_query.assert_not_awaited()
    session.execute.assert_not_awaited()


def test_zero_query_vector_fails_before_database(embedding_client):
    embedding_client.aembed_query.return_value = [0.0] * 768
    session = AsyncMock()
    with pytest.raises(EmbeddingError, match="zero query"):
        asyncio.run(knowledge_retrieval.retrieve_knowledge(session, "query"))
    session.execute.assert_not_awaited()


@pytest.mark.parametrize("vector", [[1.0], [float("nan")] * 768])
def test_invalid_embedding_fails_before_database(embedding_client, vector):
    embedding_client.aembed_query.return_value = vector
    session = AsyncMock()
    with pytest.raises(EmbeddingError, match="finite embedding vectors"):
        asyncio.run(knowledge_retrieval.retrieve_knowledge(session, "query"))
    session.execute.assert_not_awaited()


def test_embedding_failure_propagates(embedding_client):
    embedding_client.aembed_query.side_effect = ConnectionError("unavailable")
    session = AsyncMock()
    with pytest.raises(EmbeddingError, match="Query embedding failed"):
        asyncio.run(knowledge_retrieval.retrieve_knowledge(session, "query"))
    session.execute.assert_not_awaited()


@pytest.mark.parametrize(
    "enabled,allowed,requested",
    [
        (False, ["approved"], None),
        (True, [], None),
        (True, ["approved"], ["private"]),
        (True, ["approved"], ["approved", "private"]),
    ],
)
def test_access_denied_before_embedding_or_database(
    monkeypatch, embedding_client, enabled, allowed, requested
):
    settings = Settings(
        _env_file=None,
        knowledge_retrieval_enabled=enabled,
        knowledge_collections=allowed,
    )
    monkeypatch.setattr(knowledge_retrieval, "get_settings", lambda: settings)
    session = AsyncMock()
    with pytest.raises(knowledge_retrieval.KnowledgeAccessError):
        asyncio.run(knowledge_retrieval.retrieve_knowledge(session, "query", collections=requested))
    embedding_client.aembed_query.assert_not_awaited()
    session.execute.assert_not_awaited()


@pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="requires disposable PostgreSQL"
)
def test_cosine_ranking_model_isolation_collection_and_budget(monkeypatch, embedding_client):
    url = os.environ["TEST_DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", url)
    subprocess.run(
        ["uv", "run", "alembic", "upgrade", "head"], cwd=Path(__file__).parents[1], check=True
    )
    suffix = str(uuid.uuid4())
    collection_a = f"a-{suffix}"
    collection_b = f"b-{suffix}"
    knowledge_retrieval.get_settings().knowledge_collections = [
        collection_a,
        collection_b,
        "nonexistent",
    ]
    version = EMBEDDING_MODEL_REGISTRY["embeddinggemma"].model_version

    async def exercise():
        engine = create_async_engine(url)
        factory = async_sessionmaker(engine, expire_on_commit=False)

        async def search(**kwargs):
            async with factory() as session:
                return await knowledge_retrieval.retrieve_knowledge(session, "query", **kwargs)

        try:
            async with factory() as session, session.begin():
                a = KnowledgeCollection(id=uuid.uuid4(), name=collection_a)
                b = KnowledgeCollection(id=uuid.uuid4(), name=collection_b)
                session.add_all([a, b])
                await session.flush()
                doc_a = KnowledgeDocument(
                    id=uuid.uuid4(),
                    collection_id=a.id,
                    name="a.pdf",
                    content_hash="a" * 64,
                    chunk_size=10,
                    chunk_overlap=0,
                )
                doc_b = KnowledgeDocument(
                    id=uuid.uuid4(),
                    collection_id=b.id,
                    name="b.pdf",
                    content_hash="b" * 64,
                    chunk_size=10,
                    chunk_overlap=0,
                )
                session.add_all([doc_a, doc_b])
                await session.flush()
                chunks = [
                    KnowledgeChunk(
                        id=uuid.uuid4(),
                        document_id=doc_a.id,
                        ordinal=0,
                        page_number=1,
                        content="alpha",
                    ),
                    KnowledgeChunk(
                        id=uuid.uuid4(),
                        document_id=doc_a.id,
                        ordinal=1,
                        page_number=2,
                        content="bravo",
                    ),
                    KnowledgeChunk(
                        id=uuid.uuid4(),
                        document_id=doc_b.id,
                        ordinal=0,
                        page_number=3,
                        content="charlie",
                    ),
                    KnowledgeChunk(
                        id=uuid.uuid4(),
                        document_id=doc_a.id,
                        ordinal=2,
                        page_number=4,
                        content="opposite",
                    ),
                    KnowledgeChunk(
                        id=uuid.uuid4(),
                        document_id=doc_a.id,
                        ordinal=3,
                        page_number=5,
                        content="incompatible",
                    ),
                    KnowledgeChunk(
                        id=uuid.uuid4(),
                        document_id=doc_a.id,
                        ordinal=4,
                        page_number=6,
                        content="zero",
                    ),
                ]
                session.add_all(chunks)
                await session.flush()

                async def add_embedding(chunk, model, model_version, values):
                    await session.execute(
                        text(
                            "INSERT INTO knowledge_embeddings "
                            "(chunk_id, model, model_version, dimensions, embedding) "
                            "VALUES (:id, :model, :version, :dims, CAST(:vector AS vector))"
                        ),
                        {
                            "id": chunk.id,
                            "model": model,
                            "version": model_version,
                            "dims": len(values),
                            "vector": _vector(values),
                        },
                    )

                def v(x, y):
                    return [x, y] + [0.0] * 766

                for chunk, values in zip(
                    chunks[:4], [v(1, 0), v(0.8, 0.6), v(0, 1), v(-1, 0)], strict=True
                ):
                    await add_embedding(chunk, "embeddinggemma", version, values)
                await add_embedding(chunks[4], "embeddinggemma", "old-version", v(1, 0))
                await add_embedding(chunks[4], "embeddinggemma", version, [1.0, 0.0, 0.0])
                await add_embedding(
                    chunks[4],
                    "qwen3-embedding:0.6b",
                    EMBEDDING_MODEL_REGISTRY["qwen3-embedding:0.6b"].model_version,
                    v(1, 0),
                )
                await add_embedding(chunks[5], "embeddinggemma", version, v(0, 0))

            results = await search(min_similarity=-1, top_k=10)
            assert [r.content for r in results] == ["alpha", "bravo", "charlie", "opposite"]
            assert [r.similarity for r in results] == pytest.approx([1.0, 0.8, 0.0, -1.0])
            assert results[1].page_number == 2
            assert results[1].collection == collection_a
            assert results[1].document_name == "a.pdf"
            assert results[1].document_id == doc_a.id
            assert results[1].chunk_id == chunks[1].id
            assert results[1].ordinal == 1
            assert all(not r.truncated for r in results)

            assert [r.content for r in await search(top_k=1)] == ["alpha"]
            assert [r.content for r in await search(min_similarity=1.0)] == ["alpha"]
            assert [r.content for r in await search(min_similarity=0.9)] == ["alpha"]
            assert [r.content for r in await search(collections=[collection_b])] == ["charlie"]
            assert [r.content for r in await search(collections=[collection_a, collection_b])] == [
                "alpha",
                "bravo",
                "charlie",
            ]
            assert await search(collections=["nonexistent"]) == []
            limited = await search(max_context_chars=7)
            assert [r.content for r in limited] == ["alpha", "br"]
            assert [r.truncated for r in limited] == [False, True]
            assert [r.content for r in await search(model="qwen3-embedding:0.6b")] == [
                "incompatible"
            ]
            # Default searches must never include stored but unapproved collections.
            knowledge_retrieval.get_settings().knowledge_collections = [collection_a, "nonexistent"]
            assert [r.content for r in await search()] == ["alpha", "bravo"]
            with pytest.raises(knowledge_retrieval.KnowledgeAccessError):
                await search(collections=[collection_b])
        finally:
            async with factory() as session, session.begin():
                await session.execute(
                    delete(KnowledgeCollection).where(
                        KnowledgeCollection.name.in_([collection_a, collection_b])
                    )
                )
            await engine.dispose()

    asyncio.run(exercise())
