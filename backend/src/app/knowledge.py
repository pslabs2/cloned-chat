"""Administrative, transactional ingestion of application-wide PDF knowledge."""

import hashlib
import io
import json
import uuid
from dataclasses import dataclass

from pypdf import PdfReader
from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .embeddings import EMBEDDING_MODEL_REGISTRY, EmbeddingService
from .models import KnowledgeChunk, KnowledgeCollection, KnowledgeDocument, KnowledgeEmbedding
from .retrieval import _vector


@dataclass(frozen=True)
class PageChunk:
    page_number: int
    content: str


def extract_chunks(pdf: bytes, chunk_size: int, overlap: int) -> list[PageChunk]:
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("chunk size must be positive and overlap must be in [0, chunk size)")
    reader = PdfReader(io.BytesIO(pdf))
    if reader.is_encrypted:
        raise ValueError("Encrypted PDFs are not supported")
    chunks = []
    for page_number, page in enumerate(reader.pages, 1):
        content = page.extract_text() or ""
        if not content.strip():
            continue
        start = 0
        while start < len(content):
            part = content[start : start + chunk_size]
            if part.strip():
                chunks.append(PageChunk(page_number, part))
            if start + chunk_size >= len(content):
                break
            start += chunk_size - overlap
    if not chunks:
        raise ValueError("PDF contains no extractable text")
    return chunks


def _validate_name(value: str, label: str) -> None:
    if not value.strip() or "\x00" in value:
        raise ValueError(f"{label} must be nonempty and contain no NUL characters")


async def _lock_document(session: AsyncSession, collection: str, name: str) -> None:
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": json.dumps(["knowledge", collection, name], ensure_ascii=True)},
    )


async def ingest_pdf(
    session: AsyncSession,
    *,
    collection: str,
    name: str,
    pdf: bytes,
    model: str,
    embeddings: EmbeddingService,
    chunk_size: int,
    overlap: int,
    replace: bool = False,
) -> str:
    """Ingest inside the caller's transaction; any error must roll back the transaction."""
    _validate_name(collection, "collection")
    _validate_name(name, "document name")
    metadata = EMBEDDING_MODEL_REGISTRY[model]
    if embeddings.dimensions != metadata.dimensions:
        raise ValueError("Embedding service dimensions do not match model")
    chunks = extract_chunks(pdf, chunk_size, overlap)
    content_hash = hashlib.sha256(pdf).hexdigest()
    await _lock_document(session, collection, name)
    await session.execute(
        insert(KnowledgeCollection)
        .values(id=uuid.uuid4(), name=collection)
        .on_conflict_do_nothing(index_elements=["name"])
    )
    collection_id = await session.scalar(
        select(KnowledgeCollection.id).where(KnowledgeCollection.name == collection)
    )
    document = await session.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.collection_id == collection_id, KnowledgeDocument.name == name
        )
    )
    changed = document is not None and (
        document.content_hash != content_hash
        or document.chunk_size != chunk_size
        or document.chunk_overlap != overlap
    )
    if changed and not replace:
        raise ValueError("Document content or chunk settings changed; use --replace")
    if document is None:
        document = KnowledgeDocument(
            id=uuid.uuid4(),
            collection_id=collection_id,
            name=name,
            content_hash=content_hash,
            chunk_size=chunk_size,
            chunk_overlap=overlap,
        )
        session.add(document)
        await session.flush()
    elif changed:
        await session.execute(
            delete(KnowledgeChunk).where(KnowledgeChunk.document_id == document.id)
        )
        document.content_hash = content_hash
        document.chunk_size = chunk_size
        document.chunk_overlap = overlap

    if changed or not await session.scalar(
        select(KnowledgeChunk.id).where(KnowledgeChunk.document_id == document.id).limit(1)
    ):
        for ordinal, chunk in enumerate(chunks):
            session.add(
                KnowledgeChunk(
                    id=uuid.uuid4(),
                    document_id=document.id,
                    ordinal=ordinal,
                    page_number=chunk.page_number,
                    content=chunk.content,
                )
            )
        await session.flush()
    stored_chunks = (
        await session.scalars(
            select(KnowledgeChunk)
            .where(KnowledgeChunk.document_id == document.id)
            .order_by(KnowledgeChunk.ordinal)
        )
    ).all()
    embedded_ids = set(
        (
            await session.scalars(
                select(KnowledgeEmbedding.chunk_id)
                .join(KnowledgeChunk, KnowledgeChunk.id == KnowledgeEmbedding.chunk_id)
                .where(
                    KnowledgeChunk.document_id == document.id,
                    KnowledgeEmbedding.model == model,
                    KnowledgeEmbedding.model_version == metadata.model_version,
                    KnowledgeEmbedding.dimensions == metadata.dimensions,
                )
            )
        ).all()
    )
    missing = [chunk for chunk in stored_chunks if chunk.id not in embedded_ids]
    for offset in range(0, len(missing), 32):
        batch = missing[offset : offset + 32]
        vectors = await embeddings.aembed_documents([chunk.content for chunk in batch])
        for chunk, vector in zip(batch, vectors, strict=True):
            await session.execute(
                text(
                    "INSERT INTO knowledge_embeddings "
                    "(chunk_id, model, model_version, dimensions, embedding) "
                    "VALUES (:id, :model, :version, :dimensions, CAST(:vector AS vector))"
                ),
                {
                    "id": chunk.id,
                    "model": model,
                    "version": metadata.model_version,
                    "dimensions": metadata.dimensions,
                    "vector": _vector(vector),
                },
            )
    return "replaced" if changed else "ingested" if missing else "unchanged"


async def delete_document(session: AsyncSession, *, collection: str, name: str) -> bool:
    """Delete a document and its chunks and embeddings inside the caller's transaction."""
    _validate_name(collection, "collection")
    _validate_name(name, "document name")
    await _lock_document(session, collection, name)
    result = await session.execute(
        delete(KnowledgeDocument)
        .where(
            KnowledgeDocument.collection_id
            == select(KnowledgeCollection.id)
            .where(KnowledgeCollection.name == collection)
            .scalar_subquery(),
            KnowledgeDocument.name == name,
        )
        .returning(KnowledgeDocument.id)
    )
    return result.scalar_one_or_none() is not None
