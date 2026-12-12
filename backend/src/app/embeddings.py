"""Lazy, provider-independent embeddings."""

import logging
import math
from functools import lru_cache

from httpx import HTTPError
from langchain_core.embeddings import Embeddings
from langchain_ollama import OllamaEmbeddings
from ollama import ResponseError

from .config import Settings, get_settings

logger = logging.getLogger(__name__)

EMBEDDING_MODELS = ("embeddinggemma", "qwen3-embedding:0.6b")
DEFAULT_EMBEDDING_MODEL = "embeddinggemma"
_PROVIDER_ERRORS = (HTTPError, ResponseError, ConnectionError, ValueError, IndexError, KeyError)


class EmbeddingError(RuntimeError):
    """Embedding generation failed or returned vectors incompatible with configuration."""


class EmbeddingService:
    """Reuse a LangChain client for asynchronous query and ordered batch embeddings."""

    def __init__(self, client: Embeddings, dimensions: int) -> None:
        self._client = client
        self.dimensions = dimensions

    async def aembed_query(self, text: str) -> list[float]:
        try:
            vector = await self._client.aembed_query(text)
        except _PROVIDER_ERRORS as exc:
            # Provider errors can contain submitted text or endpoint credentials.
            logger.error("Query embedding failed (%s)", type(exc).__name__)
            raise EmbeddingError("Query embedding failed") from exc
        self._validate_vectors([vector], 1)
        return vector

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            vectors = await self._client.aembed_documents(texts)
        except _PROVIDER_ERRORS as exc:
            logger.error("Batch embedding failed (%s)", type(exc).__name__)
            raise EmbeddingError("Batch embedding failed") from exc
        self._validate_vectors(vectors, len(texts))
        return vectors

    def _validate_vectors(self, vectors: list[list[float]], count: int) -> None:
        if len(vectors) != count or any(
            len(vector) != self.dimensions or not all(math.isfinite(v) for v in vector)
            for vector in vectors
        ):
            logger.error(
                "Invalid embedding response: expected %d finite vectors of %d dimensions",
                count,
                self.dimensions,
            )
            raise EmbeddingError(
                f"Expected {count} finite embedding vectors of {self.dimensions} dimensions"
            )


def build_embeddings(settings: Settings, model: str | None = None) -> EmbeddingService:
    if settings.embedding_provider != "ollama":
        logger.error("Unsupported embedding provider: %r", settings.embedding_provider)
        raise ValueError(f"Unsupported embedding provider: {settings.embedding_provider!r}")
    if model is not None:
        if model not in EMBEDDING_MODELS:
            raise ValueError(f"Unsupported embedding model: {model!r}")
        if settings.embedding_dimensions != 768:
            raise EmbeddingError("Selected embedding models require 768 dimensions")
    client = OllamaEmbeddings(
        model=model or settings.embedding_model,
        dimensions=settings.embedding_dimensions,
        base_url=settings.embedding_ollama_url,
        client_kwargs={"timeout": 60.0},
    )
    logger.info(
        "Initialized embeddings: provider=%s model=%s dimensions=%d",
        settings.embedding_provider,
        model or settings.embedding_model,
        settings.embedding_dimensions,
    )
    return EmbeddingService(client, settings.embedding_dimensions)


@lru_cache
def get_embeddings(model: str | None = None) -> EmbeddingService:
    """Build the configured service once, on first use; never contact Ollama at startup."""
    return build_embeddings(get_settings(), model)
