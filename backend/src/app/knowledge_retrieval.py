"""Semantic search over the application-wide knowledge base."""

import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .embeddings import (
    EMBEDDING_MODEL_REGISTRY,
    EmbeddingError,
    get_embeddings,
    resolve_embedding_model,
)
from .retrieval import _vector


@dataclass(frozen=True)
class KnowledgeMatch:
    collection: str
    document_id: uuid.UUID
    document_name: str
    chunk_id: uuid.UUID
    ordinal: int
    page_number: int
    content: str
    similarity: float
    truncated: bool


class KnowledgeAccessError(PermissionError):
    """Knowledge retrieval is disabled or the requested collection is not approved."""


async def retrieve_knowledge(
    session: AsyncSession,
    query: str,
    *,
    model: str | None = None,
    top_k: int = 5,
    min_similarity: float = 0.0,
    collections: Sequence[str] | None = None,
    max_context_chars: int = 4000,
) -> list[KnowledgeMatch]:
    """Return a relevance-ordered prefix bounded by the total returned content characters."""
    if not query.strip():
        raise ValueError("Query must not be blank")
    if top_k <= 0:
        raise ValueError("top_k must be positive")
    if not math.isfinite(min_similarity) or not -1 <= min_similarity <= 1:
        raise ValueError("min_similarity must be finite and between -1 and 1")
    if max_context_chars <= 0:
        raise ValueError("max_context_chars must be positive")
    if collections is not None and (
        isinstance(collections, str)
        or not collections
        or any(not name.strip() or "\x00" in name for name in collections)
    ):
        raise ValueError("collections must contain nonempty names without NUL characters")

    settings = get_settings()
    if not settings.knowledge_retrieval_enabled or not settings.knowledge_collections:
        raise KnowledgeAccessError("Knowledge retrieval is not enabled for this application")
    approved = set(settings.knowledge_collections)
    if collections is not None and not set(collections) <= approved:
        raise KnowledgeAccessError("Requested knowledge collections are not approved")
    selected_collections = list(collections) if collections is not None else sorted(approved)
    model_id = resolve_embedding_model(model, settings)
    if model_id is None:
        raise ValueError("An embedding model is required for knowledge retrieval")
    metadata = EMBEDDING_MODEL_REGISTRY[model_id]
    embeddings = get_embeddings(model_id)
    if embeddings.dimensions != metadata.dimensions:
        raise EmbeddingError("Embedding service dimensions do not match model")
    query_vector = await embeddings.aembed_query(query)
    if not any(query_vector):
        raise EmbeddingError("Cannot search with a zero query embedding")

    statement = text(
        """
        WITH candidates AS MATERIALIZED (
            SELECT c.name AS collection, d.id AS document_id, d.name AS document_name,
                   k.id AS chunk_id, k.ordinal, k.page_number, k.content, e.embedding
            FROM knowledge_embeddings e
            JOIN knowledge_chunks k ON k.id = e.chunk_id
            JOIN knowledge_documents d ON d.id = k.document_id
            JOIN knowledge_collections c ON c.id = d.collection_id
            WHERE e.model = :model AND e.model_version = :model_version
              AND e.dimensions = :dimensions AND vector_norm(e.embedding) > 0
              AND c.name IN :collections
        ),
        scored AS (
            SELECT *, greatest(-1.0, least(1.0, 1.0 - (embedding <=> CAST(:vector AS vector))))
                      AS similarity
            FROM candidates
        )
        SELECT collection, document_id, document_name, chunk_id, ordinal, page_number,
               content, similarity
        FROM scored
        WHERE similarity >= :min_similarity
        ORDER BY similarity DESC, collection, document_name, ordinal, chunk_id
        LIMIT :top_k
        """
    )
    parameters: dict[str, object] = {
        "model": model_id,
        "model_version": metadata.model_version,
        "dimensions": metadata.dimensions,
        "vector": _vector(query_vector),
        "min_similarity": min_similarity,
        "top_k": top_k,
        "collections": selected_collections,
    }
    statement = statement.bindparams(bindparam("collections", expanding=True))
    rows = (await session.execute(statement, parameters)).mappings()
    matches = []
    remaining = max_context_chars
    for row in rows:
        content = row["content"][:remaining]
        matches.append(
            KnowledgeMatch(
                collection=row["collection"],
                document_id=row["document_id"],
                document_name=row["document_name"],
                chunk_id=row["chunk_id"],
                ordinal=row["ordinal"],
                page_number=row["page_number"],
                content=content,
                similarity=row["similarity"],
                truncated=len(content) < len(row["content"]),
            )
        )
        remaining -= len(content)
        if remaining == 0:
            break
    return matches
