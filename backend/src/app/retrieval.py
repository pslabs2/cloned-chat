"""Model-isolated, on-demand embeddings for older conversation messages."""

import logging
import uuid

from sqlalchemy import bindparam, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from .config import Settings
from .conversations import HistoryMessage
from .embeddings import EMBEDDING_MODEL_REGISTRY, EmbeddingError, get_embeddings

logger = logging.getLogger(__name__)


def _vector(values: list[float]) -> str:
    return "[" + ",".join(str(value) for value in values) + "]"


async def retrieve_older(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    older: list[HistoryMessage],
    query: str,
    model: str | None,
    settings: Settings,
) -> list[HistoryMessage]:
    if model is None or not older or not settings.history_retrieved_messages:
        return []
    try:
        metadata = EMBEDDING_MODEL_REGISTRY.get(model)
        if metadata is None:
            raise EmbeddingError(f"Unsupported embedding model: {model}")
        if settings.embedding_dimensions != metadata.dimensions:
            raise EmbeddingError(
                f"Selected embedding model requires {metadata.dimensions} dimensions"
            )
        # Keep the original primary key usable by old pods while isolating model releases.
        storage_model = f"{model}@{metadata.model_version}@{metadata.dimensions}"
        ids = [m.id for m in older]
        existing_query = text(
            "SELECT message_id FROM message_embeddings "
            "WHERE model = :storage_model AND model_version = :model_version "
            "AND dimensions = :dimensions AND message_id IN :ids"
        ).bindparams(bindparam("ids", expanding=True))
        existing = set(
            (
                await session.execute(
                    existing_query,
                    {
                        "storage_model": storage_model,
                        "model_version": metadata.model_version,
                        "dimensions": metadata.dimensions,
                        "ids": ids,
                    },
                )
            ).scalars()
        )
        missing = [m for m in older if m.id not in existing]
        embeddings = get_embeddings(model)
        for offset in range(0, len(missing), 32):
            batch = missing[offset : offset + 32]
            vectors = await embeddings.aembed_documents([m.content for m in batch])
            for message, vector in zip(batch, vectors, strict=True):
                await session.execute(
                    text(
                        "INSERT INTO message_embeddings "
                        "(message_id, model, model_version, dimensions, embedding) "
                        "VALUES ("
                        ":id, :model, :model_version, :dimensions, CAST(:embedding AS vector)"
                        ") "
                        "ON CONFLICT (message_id, model) DO UPDATE SET "
                        "model_version = EXCLUDED.model_version, "
                        "dimensions = EXCLUDED.dimensions, "
                        "embedding = EXCLUDED.embedding"
                    ),
                    {
                        "id": message.id,
                        "model": storage_model,
                        "model_version": metadata.model_version,
                        "dimensions": metadata.dimensions,
                        "embedding": _vector(vector),
                    },
                )
            await session.commit()
        query_vector = await embeddings.aembed_query(query)
        search = text(
            "SELECT e.message_id FROM message_embeddings e "
            "JOIN messages m ON m.id = e.message_id "
            "WHERE e.model = :storage_model AND e.model_version = :model_version "
            "AND e.dimensions = :dimensions "
            "AND m.conversation_id = :conversation_id "
            "AND e.message_id IN :ids "
            "ORDER BY e.embedding <=> CAST(:embedding AS vector), m.sequence "
            "LIMIT :limit"
        ).bindparams(bindparam("ids", expanding=True))
        matches = set(
            (
                await session.execute(
                    search,
                    {
                        "storage_model": storage_model,
                        "model_version": metadata.model_version,
                        "dimensions": metadata.dimensions,
                        "conversation_id": conversation_id,
                        "ids": ids,
                        "embedding": _vector(query_vector),
                        "limit": settings.history_retrieved_messages,
                    },
                )
            ).scalars()
        )
        await session.commit()
        return [message for message in older if message.id in matches]
    except (EmbeddingError, SQLAlchemyError, ValueError) as exc:
        logger.error(
            "Could not retrieve conversation context (%s); using recent history",
            type(exc).__name__,
        )
        await session.rollback()
        return []
