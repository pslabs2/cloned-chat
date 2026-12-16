"""Lazy, provider-independent embeddings."""

import logging
import math
from dataclasses import dataclass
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


@dataclass(frozen=True)
class EmbeddingModel:
    id: str
    name: str
    provider: str
    dimensions: int
    model_version: str
    available: bool | None = None
    capabilities: tuple[str, ...] = ("conversation-retrieval",)


EMBEDDING_MODEL_REGISTRY: dict[str, EmbeddingModel] = {
    "embeddinggemma": EmbeddingModel(
        id="embeddinggemma",
        name="EmbeddingGemma",
        provider="ollama",
        dimensions=768,
        model_version="embeddinggemma-v1",
    ),
    "qwen3-embedding:0.6b": EmbeddingModel(
        id="qwen3-embedding:0.6b",
        name="Qwen3 Embedding 0.6B",
        provider="ollama",
        dimensions=768,
        model_version="qwen3-embedding-0.6b-v1",
    ),
}


def get_embedding_registry(settings: Settings) -> tuple[EmbeddingModel, ...]:
    """Return only models explicitly configured for this application."""
    unknown = [
        model_id
        for model_id in settings.embedding_models
        if model_id not in EMBEDDING_MODEL_REGISTRY
    ]
    if unknown:
        raise ValueError(f"Unsupported embedding model configuration: {unknown}")
    return tuple(EMBEDDING_MODEL_REGISTRY[model_id] for model_id in settings.embedding_models)


def resolve_embedding_model(selection: str | None, settings: Settings) -> str | None:
    """Resolve and snapshot a request selection; 'none' explicitly disables retrieval."""
    if selection == "none":
        return None
    registry = get_embedding_registry(settings)
    configured = {model.id for model in registry}
    if selection is None:
        default_model = settings.embedding_model
        if default_model == "embeddinggemma:latest":
            default_model = "embeddinggemma"
        if default_model not in configured:
            raise ValueError(
                f"Default embedding model {settings.embedding_model!r} is not configured"
            )
        return default_model
    if selection not in configured:
        raise ValueError(f"Unsupported embedding model: {selection}")
    return selection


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
    resolved = resolve_embedding_model(model, settings)
    if resolved is None:
        raise EmbeddingError("Semantic retrieval is disabled")
    metadata = EMBEDDING_MODEL_REGISTRY[resolved]
    if settings.embedding_dimensions != metadata.dimensions:
        raise EmbeddingError(f"Selected embedding model requires {metadata.dimensions} dimensions")
    client = OllamaEmbeddings(
        model=resolved,
        dimensions=settings.embedding_dimensions,
        base_url=settings.embedding_ollama_url,
        client_kwargs={"timeout": 60.0},
    )
    logger.info(
        "Initialized embeddings: provider=%s model=%s dimensions=%d",
        settings.embedding_provider,
        resolved,
        settings.embedding_dimensions,
    )
    return EmbeddingService(client, settings.embedding_dimensions)


@lru_cache
def get_embeddings(model: str | None = None) -> EmbeddingService:
    """Build the configured service once, on first use; never contact Ollama at startup."""
    return build_embeddings(get_settings(), model)
