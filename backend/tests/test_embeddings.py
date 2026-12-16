import asyncio
import json
import logging
from unittest.mock import AsyncMock, create_autospec

import httpx
import pytest
from langchain_core.embeddings import Embeddings
from langchain_ollama import OllamaEmbeddings
from ollama import ResponseError

from app import embeddings
from app.config import Settings
from app.embeddings import (
    EmbeddingError,
    EmbeddingService,
    build_embeddings,
    get_embedding_registry,
    get_embeddings,
    resolve_embedding_model,
)


def test_settings_read_embedding_environment_independently(monkeypatch):
    for key, value in {
        "EMBEDDING_PROVIDER": "ollama",
        "EMBEDDING_MODEL": "embeddinggemma:latest",
        "EMBEDDING_MODELS": "embeddinggemma,qwen3-embedding:0.6b",
        "EMBEDDING_DIMENSIONS": "256",
        "EMBEDDING_OLLAMA_URL": "http://embedding-server:11434",
        "LLM_MODELS": "echo,ollama:llama3.2:3b",
        "OLLAMA_HOST": "http://chat-server:11434",
    }.items():
        monkeypatch.setenv(key, value)
    settings = Settings(_env_file=None)
    assert settings.embedding_provider == "ollama"
    assert settings.embedding_model == "embeddinggemma:latest"
    assert settings.embedding_models == ["embeddinggemma", "qwen3-embedding:0.6b"]
    assert settings.embedding_dimensions == 256
    assert settings.embedding_ollama_url == "http://embedding-server:11434"
    assert settings.llm_models == ["echo", "ollama:llama3.2:3b"]


@pytest.mark.parametrize("dimensions", [0, -1])
def test_settings_reject_nonpositive_dimensions(dimensions):
    with pytest.raises(ValueError, match="embedding_dimensions"):
        Settings(embedding_dimensions=dimensions)


@pytest.mark.parametrize("field", ["embedding_model", "embedding_ollama_url"])
def test_settings_reject_empty_model_or_url(field):
    with pytest.raises(ValueError, match=field):
        Settings(**{field: ""})


def test_configured_embedding_registry_and_default():
    settings = Settings(
        embedding_models=["qwen3-embedding:0.6b"],
        embedding_model="qwen3-embedding:0.6b",
    )
    registry = get_embedding_registry(settings)
    assert [model.id for model in registry] == ["qwen3-embedding:0.6b"]
    assert registry[0].name == "Qwen3 Embedding 0.6B"
    assert resolve_embedding_model(None, settings) == "qwen3-embedding:0.6b"
    assert resolve_embedding_model("none", settings) is None


def test_registry_rejects_unknown_selection_and_unconfigured_default():
    settings = Settings(embedding_models=["embeddinggemma"])
    with pytest.raises(ValueError, match="Unsupported embedding model"):
        resolve_embedding_model("qwen3-embedding:0.6b", settings)
    with pytest.raises(ValueError, match="not configured"):
        resolve_embedding_model(
            None,
            Settings(
                embedding_models=["qwen3-embedding:0.6b"],
                embedding_model="embeddinggemma",
            ),
        )


def test_unsupported_provider_is_explicit_and_lazy(caplog):
    settings = Settings(embedding_provider="missing")
    with pytest.raises(ValueError, match="Unsupported embedding provider"):
        build_embeddings(settings)
    assert "Unsupported embedding provider" in caplog.text


@pytest.mark.parametrize("model", ["embeddinggemma", "qwen3-embedding:0.6b"])
def test_selected_models_require_stored_vector_dimensions(model):
    with pytest.raises(EmbeddingError, match="768 dimensions"):
        build_embeddings(Settings(embedding_dimensions=256), model)


def test_factory_caches_client_without_network_and_keeps_chat_independent(monkeypatch):
    settings = Settings(_env_file=None)
    client = create_autospec(Embeddings, instance=True)
    factory = create_autospec(OllamaEmbeddings, return_value=client)
    monkeypatch.setattr(embeddings, "OllamaEmbeddings", factory)
    monkeypatch.setattr(embeddings, "get_settings", lambda: settings)
    get_embeddings.cache_clear()
    try:
        service = get_embeddings()
        settings.llm_models = ["google_genai:another-chat-model"]
        assert get_embeddings() is service
        factory.assert_called_once_with(
            model="embeddinggemma",
            dimensions=768,
            base_url="http://localhost:11434",
            client_kwargs={"timeout": 60.0},
        )
        client.aembed_query.assert_not_called()
        client.aembed_documents.assert_not_called()
    finally:
        get_embeddings.cache_clear()


@pytest.mark.parametrize("model", ["embeddinggemma", "qwen3-embedding:0.6b"])
def test_ollama_async_query_and_batch_send_model_dimensions_and_url(monkeypatch, model):
    requests = []

    async def respond(request):
        body = json.loads(request.content)
        requests.append((str(request.url), body))
        return httpx.Response(
            200,
            json={"embeddings": [[float(len(text))] * 768 for text in body["input"]]},
        )

    def create_client(**kwargs):
        return OllamaEmbeddings(
            **kwargs, async_client_kwargs={"transport": httpx.MockTransport(respond)}
        )

    monkeypatch.setattr(embeddings, "OllamaEmbeddings", create_client)
    service = build_embeddings(Settings(embedding_ollama_url="http://embeddings:11434"), model)
    assert requests == []

    async def run():
        return await asyncio.gather(
            service.aembed_query("query"),
            service.aembed_documents(["first", "second"]),
        )

    query, batch = asyncio.run(run())
    assert query == [5.0] * 768
    assert batch == [[5.0] * 768, [6.0] * 768]
    assert len(requests) == 2
    for url, body in requests:
        assert url == "http://embeddings:11434/api/embed"
        assert body["model"] == model
        assert body["dimensions"] == 768


def test_service_preserves_distinct_query_and_document_semantics():
    client = create_autospec(Embeddings, instance=True)
    client.aembed_query.return_value = [1.0, 0.0]
    client.aembed_documents.return_value = [[0.0, 1.0], [1.0, 1.0]]
    service = EmbeddingService(client, dimensions=2)

    async def run():
        assert await service.aembed_query("query") == [1.0, 0.0]
        assert await service.aembed_documents(["one", "two"]) == [[0.0, 1.0], [1.0, 1.0]]
        assert await service.aembed_documents([]) == []

    asyncio.run(run())
    client.aembed_query.assert_awaited_once_with("query")
    client.aembed_documents.assert_awaited_once_with(["one", "two"])


@pytest.mark.parametrize("query", [True, False], ids=["query", "batch"])
@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectError("private input"),
        httpx.ReadTimeout("private input"),
        ConnectionError("private input"),
        ResponseError("private input", status_code=404),
        ValueError("private input"),
        IndexError("private input"),
        KeyError("private input"),
    ],
)
def test_provider_failures_are_chained_and_logged_without_content(query, error, caplog):
    client = create_autospec(Embeddings, instance=True)
    method = client.aembed_query if query else client.aembed_documents
    method.side_effect = error
    service = EmbeddingService(client, dimensions=768)
    operation = (
        service.aembed_query("private input")
        if query
        else service.aembed_documents(["private input"])
    )
    with caplog.at_level(logging.ERROR), pytest.raises(EmbeddingError) as raised:
        asyncio.run(operation)
    assert raised.value.__cause__ is error
    assert "embedding failed" in caplog.text
    assert "private input" not in caplog.text


@pytest.mark.parametrize("query", [True, False], ids=["query", "batch"])
@pytest.mark.parametrize("vector", [[1.0], [float("nan"), 1.0], [float("inf"), 1.0]])
def test_invalid_vectors_are_rejected(query, vector, caplog):
    client = create_autospec(Embeddings, instance=True)
    client.aembed_query.return_value = vector
    client.aembed_documents.return_value = [vector]
    service = EmbeddingService(client, dimensions=2)
    operation = service.aembed_query("query") if query else service.aembed_documents(["doc"])
    with pytest.raises(EmbeddingError, match="2 dimensions"):
        asyncio.run(operation)
    assert "Invalid embedding response" in caplog.text


@pytest.mark.parametrize("vectors", [[], [[0.0, 1.0], [1.0, 0.0]]])
def test_wrong_batch_count_is_rejected(vectors):
    client = create_autospec(Embeddings, instance=True)
    client.aembed_documents.return_value = vectors
    with pytest.raises(EmbeddingError, match="Expected 1"):
        asyncio.run(EmbeddingService(client, dimensions=2).aembed_documents(["doc"]))


@pytest.mark.parametrize("query", [True, False], ids=["query", "batch"])
def test_cancellation_propagates(query):
    client = create_autospec(Embeddings, instance=True)
    client.aembed_query = AsyncMock(side_effect=asyncio.CancelledError)
    client.aembed_documents = AsyncMock(side_effect=asyncio.CancelledError)
    service = EmbeddingService(client, dimensions=768)
    operation = service.aembed_query("query") if query else service.aembed_documents(["doc"])
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(operation)
