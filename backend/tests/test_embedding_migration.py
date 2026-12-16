import asyncio
import os
import subprocess
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"),
    reason="TEST_DATABASE_URL requires a disposable PostgreSQL database",
)


def _alembic(*args: str) -> None:
    subprocess.run(
        ["uv", "run", "alembic", *args],
        cwd=Path(__file__).parents[1],
        check=True,
    )


def test_pin_migration_preserves_existing_history_and_legacy_writers(monkeypatch):
    database_url = os.environ["TEST_DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", database_url)
    conversation_id = uuid.uuid4()
    legacy_id = uuid.uuid4()
    message_id = uuid.uuid4()

    def execute(statement, **parameters):
        async def run():
            engine = create_async_engine(database_url)
            try:
                async with engine.begin() as connection:
                    result = await connection.execute(text(statement), parameters)
                    return result.all() if result.returns_rows else []
            finally:
                await engine.dispose()

        return asyncio.run(run())

    try:
        _alembic("upgrade", "head")
        _alembic("downgrade", "0003")
        execute(
            "INSERT INTO conversations (id, title) VALUES (:id, 'Existing history')",
            id=conversation_id,
        )
        execute(
            "INSERT INTO messages (id, conversation_id, role, content, status) "
            "VALUES (:id, :conversation, 'user', 'preserve this message', 'completed')",
            id=message_id,
            conversation=conversation_id,
        )
        _alembic("upgrade", "head")
        assert execute(
            "SELECT title, is_pinned FROM conversations WHERE id = :id", id=conversation_id
        ) == [("Existing history", False)]
        execute("UPDATE conversations SET is_pinned = true WHERE id = :id", id=conversation_id)
        execute(
            "INSERT INTO conversations (id, title) VALUES (:id, 'Legacy writer')",
            id=legacy_id,
        )
        assert execute("SELECT is_pinned FROM conversations WHERE id = :id", id=legacy_id) == [
            (False,)
        ]
        _alembic("downgrade", "0003")
        assert execute("SELECT content FROM messages WHERE id = :id", id=message_id) == [
            ("preserve this message",)
        ]
        assert execute("SELECT title FROM conversations WHERE id = :id", id=conversation_id) == [
            ("Existing history",)
        ]
    finally:
        _alembic("upgrade", "head")
        execute(
            "DELETE FROM conversations WHERE id IN (:id, :legacy)",
            id=conversation_id,
            legacy=legacy_id,
        )


def test_upgrade_preserves_vectors_and_supports_old_and_new_writers(monkeypatch):
    database_url = os.environ["TEST_DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", database_url)
    conversation_id = uuid.uuid4()
    message_id = uuid.uuid4()
    second_message_id = uuid.uuid4()
    versioned_message_id = uuid.uuid4()
    vector = "[" + ",".join(["0.125"] * 768) + "]"

    async def execute_seed_and_assertions() -> None:
        engine = create_async_engine(database_url)
        try:
            async with engine.begin() as connection:
                await connection.execute(
                    text("INSERT INTO conversations (id, title) VALUES (:id, 'migration test')"),
                    {"id": conversation_id},
                )
                for message_id_value in (message_id, second_message_id, versioned_message_id):
                    await connection.execute(
                        text(
                            "INSERT INTO messages "
                            "(id, conversation_id, role, content, status) "
                            "VALUES (:id, :conversation_id, 'user', 'seed', 'completed')"
                        ),
                        {"id": message_id_value, "conversation_id": conversation_id},
                    )
                await connection.execute(
                    text(
                        "INSERT INTO message_embeddings (message_id, model, embedding) "
                        "VALUES (:id, 'embeddinggemma', CAST(:vector AS vector))"
                    ),
                    {"id": message_id, "vector": vector},
                )
        finally:
            await engine.dispose()

    try:
        _alembic("upgrade", "head")
        _alembic("downgrade", "0002")
        asyncio.run(execute_seed_and_assertions())
        _alembic("upgrade", "head")

        async def verify_and_write() -> None:
            engine = create_async_engine(database_url)
            try:
                async with engine.begin() as connection:
                    old_row = (
                        await connection.execute(
                            text(
                                "SELECT model_version, dimensions, embedding::text "
                                "FROM message_embeddings WHERE message_id = :id"
                            ),
                            {"id": message_id},
                        )
                    ).one()
                    assert old_row.model_version == ""
                    assert old_row.dimensions == 768
                    assert old_row.embedding == vector

                    # The old application's insert omits both newly added columns.
                    await connection.execute(
                        text(
                            "INSERT INTO message_embeddings (message_id, model, embedding) "
                            "VALUES (:id, 'embeddinggemma', CAST(:vector AS vector)) "
                            "ON CONFLICT (message_id, model) DO NOTHING"
                        ),
                        {"id": second_message_id, "vector": vector},
                    )
                    legacy_writer = (
                        await connection.execute(
                            text(
                                "SELECT model_version, dimensions FROM message_embeddings "
                                "WHERE message_id = :id"
                            ),
                            {"id": second_message_id},
                        )
                    ).one()
                    assert (legacy_writer.model_version, legacy_writer.dimensions) == ("", 768)

                    # New releases use distinct storage model keys while the original
                    # primary key remains available to old application pods.
                    await connection.execute(
                        text(
                            "INSERT INTO message_embeddings "
                            "(message_id, model, model_version, dimensions, embedding) "
                            "VALUES (:id, 'embeddinggemma@v2@768', 'v2', 768, "
                            "CAST(:vector AS vector))"
                        ),
                        {"id": message_id, "vector": vector},
                    )
                    count = await connection.scalar(
                        text("SELECT count(*) FROM message_embeddings WHERE message_id = :id"),
                        {"id": message_id},
                    )
                    assert count == 2

                    await connection.execute(
                        text(
                            "INSERT INTO message_embeddings "
                            "(message_id, model, model_version, dimensions, embedding) "
                            "VALUES (:id, 'embeddinggemma@embeddinggemma-v1@768', "
                            "'embeddinggemma-v1', 768, CAST(:vector AS vector))"
                        ),
                        {"id": versioned_message_id, "vector": vector},
                    )
            finally:
                await engine.dispose()

        asyncio.run(verify_and_write())
        _alembic("downgrade", "0002")
        _alembic("upgrade", "head")

        async def verify_and_repair_round_trip() -> None:
            engine = create_async_engine(database_url)
            repaired_vector = "[" + ",".join(["0.5"] * 768) + "]"
            try:
                async with engine.begin() as connection:
                    stale = (
                        await connection.execute(
                            text(
                                "SELECT model, model_version, dimensions FROM message_embeddings "
                                "WHERE message_id = :id"
                            ),
                            {"id": versioned_message_id},
                        )
                    ).one()
                    assert stale.model == "embeddinggemma@embeddinggemma-v1@768"
                    assert (stale.model_version, stale.dimensions) == ("", 768)

                    # This is the retrieval upsert: after migration downgraded and
                    # recreated the metadata, the regenerated vector repairs the row.
                    await connection.execute(
                        text(
                            "INSERT INTO message_embeddings "
                            "(message_id, model, model_version, dimensions, embedding) "
                            "VALUES (:id, :model, :model_version, :dimensions, "
                            "CAST(:vector AS vector)) "
                            "ON CONFLICT (message_id, model) DO UPDATE SET "
                            "model_version = EXCLUDED.model_version, "
                            "dimensions = EXCLUDED.dimensions, "
                            "embedding = EXCLUDED.embedding"
                        ),
                        {
                            "id": versioned_message_id,
                            "model": "embeddinggemma@embeddinggemma-v1@768",
                            "model_version": "embeddinggemma-v1",
                            "dimensions": 768,
                            "vector": repaired_vector,
                        },
                    )
                    repaired = (
                        await connection.execute(
                            text(
                                "SELECT model_version, dimensions, embedding::text "
                                "FROM message_embeddings WHERE message_id = :id"
                            ),
                            {"id": versioned_message_id},
                        )
                    ).one()
                    assert repaired.model_version == "embeddinggemma-v1"
                    assert repaired.dimensions == 768
                    assert repaired.embedding == repaired_vector
            finally:
                await engine.dispose()

        asyncio.run(verify_and_repair_round_trip())
    finally:
        _alembic("upgrade", "head")

        async def clean_up() -> None:
            engine = create_async_engine(database_url)
            try:
                async with engine.begin() as connection:
                    await connection.execute(
                        text("DELETE FROM conversations WHERE id = :id"),
                        {"id": conversation_id},
                    )
            finally:
                await engine.dispose()

        asyncio.run(clean_up())
