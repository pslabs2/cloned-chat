"""Model-isolated, on-demand embeddings for older conversation messages."""

import logging
import uuid

from sqlalchemy import bindparam, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from .config import Settings
from .conversations import HistoryMessage
from .embeddings import EmbeddingError, get_embeddings

logger = logging.getLogger(__name__)


def _vector(values: list[float]) -> str:
    return "[" + ",".join(str(value) for value in values) + "]"


async def retrieve_older(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    older: list[HistoryMessage],
    query: str,
    model: str,
    settings: Settings,
) -> list[HistoryMessage]:
    if not older or not settings.history_retrieved_messages:
        return []
    try:
        if settings.embedding_dimensions != 768:
            raise EmbeddingError("Stored embeddings require 768 dimensions")
        ids = [m.id for m in older]
        existing_query = text(
            "SELECT message_id FROM message_embeddings WHERE model = :model AND message_id IN :ids"
        ).bindparams(bindparam("ids", expanding=True))
        existing = set(
            (await session.execute(existing_query, {"model": model, "ids": ids})).scalars()
        )
        missing = [m for m in older if m.id not in existing]
        embeddings = get_embeddings(model)
        for offset in range(0, len(missing), 32):
            batch = missing[offset : offset + 32]
            vectors = await embeddings.aembed_documents([m.content for m in batch])
            for message, vector in zip(batch, vectors, strict=True):
                await session.execute(
                    text(
                        "INSERT INTO message_embeddings (message_id, model, embedding) "
                        "VALUES (:id, :model, CAST(:embedding AS vector)) "
                        "ON CONFLICT (message_id, model) DO NOTHING"
                    ),
                    {"id": message.id, "model": model, "embedding": _vector(vector)},
                )
            await session.commit()
        query_vector = await embeddings.aembed_query(query)
        search = text(
            "SELECT e.message_id FROM message_embeddings e "
            "JOIN messages m ON m.id = e.message_id "
            "WHERE e.model = :model AND m.conversation_id = :conversation_id "
            "AND e.message_id IN :ids "
            "ORDER BY e.embedding <=> CAST(:embedding AS vector), m.sequence "
            "LIMIT :limit"
        ).bindparams(bindparam("ids", expanding=True))
        matches = set(
            (
                await session.execute(
                    search,
                    {
                        "model": model,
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
