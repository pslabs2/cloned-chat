import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm import EchoProvider, build_chat_model, get_provider
from app.main import app

app.dependency_overrides[get_provider] = lambda: EchoProvider(delay=0)
client = TestClient(app)


def test_health() -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_chat_streams_tokens() -> None:
    res = client.post("/api/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    assert "event: token" in res.text
    assert res.text.rstrip().endswith("event: done\ndata: {}")


def test_chat_rejects_empty_messages() -> None:
    assert client.post("/api/chat", json={"messages": []}).status_code == 422


def test_langchain_provider_streams_model_output() -> None:
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage

    from app.llm import LangChainProvider

    model = GenericFakeChatModel(messages=iter([AIMessage(content="hello there")]))
    app.dependency_overrides[get_provider] = lambda: LangChainProvider(model)
    try:
        res = client.post("/api/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    finally:
        app.dependency_overrides[get_provider] = lambda: EchoProvider(delay=0)
    tokens = [
        json.loads(line.removeprefix("data: "))["content"]
        for line in res.text.splitlines()
        if line.startswith("data: ") and "content" in line
    ]
    assert "".join(tokens) == "hello there"


@pytest.mark.parametrize(
    ("provider", "model", "expected"),
    [
        ("openai", "gpt-4o-mini", "ChatOpenAI"),
        ("anthropic", "claude-sonnet-4-5", "ChatAnthropic"),
        ("google_genai", "gemini-2.5-flash", "ChatGoogleGenerativeAI"),
        ("ollama", "llama3.2", "ChatOllama"),
    ],
)
def test_build_chat_model_switches_provider_via_config(
    provider: str, model: str, expected: str
) -> None:
    settings = Settings(llm_provider=provider, llm_model=model, llm_api_key="test-key")
    assert type(build_chat_model(settings)).__name__ == expected
