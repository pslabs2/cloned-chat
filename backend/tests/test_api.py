import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGenerationChunk
from langchain_core.tools import tool

from app.config import Settings
from app.llm import AgentProvider, EchoProvider, build_agent, build_chat_model, get_provider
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


class _ToolFakeModel(GenericFakeChatModel):
    """Fake chat model that records its inputs and supports tool calling."""

    seen: list = []

    def bind_tools(self, tools, **kwargs):  # noqa: ANN001, ANN003, ANN201
        return self

    def _stream(self, messages, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003, ANN202
        self.seen.append(messages)
        message = next(self.messages)
        tool_call_chunks = [
            {**c, "args": json.dumps(c["args"]), "index": i}
            for i, c in enumerate(message.tool_calls)
        ]
        chunk = AIMessageChunk(content=message.content, tool_call_chunks=tool_call_chunks)
        yield ChatGenerationChunk(message=chunk)


def _stream_text(provider: AgentProvider) -> str:
    app.dependency_overrides[get_provider] = lambda: provider
    try:
        res = client.post("/api/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    finally:
        app.dependency_overrides[get_provider] = lambda: EchoProvider(delay=0)
    assert res.text.rstrip().endswith("event: done\ndata: {}")
    return "".join(
        json.loads(line.removeprefix("data: "))["content"]
        for line in res.text.splitlines()
        if line.startswith("data: ") and "content" in line
    )


def test_agent_streams_model_output_with_system_prompt() -> None:
    model = _ToolFakeModel(messages=iter([AIMessage(content="hello there")]), seen=[])
    settings = Settings(llm_system_prompt="Be terse.")
    assert _stream_text(AgentProvider(build_agent(model, settings))) == "hello there"
    first = model.seen[0][0]
    assert isinstance(first, SystemMessage) and first.content == "Be terse."


def test_agent_runs_tool_calls_before_answering() -> None:
    calls: list[str] = []

    @tool
    def lookup(query: str) -> str:
        """Look something up."""
        calls.append(query)
        return "42"

    tool_call = {"name": "lookup", "args": {"query": "answer"}, "id": "call_1"}
    model = _ToolFakeModel(
        messages=iter([AIMessage(content="", tool_calls=[tool_call]), AIMessage("It is 42")]),
        seen=[],
    )
    text = _stream_text(AgentProvider(build_agent(model, Settings(), tools=[lookup])))
    assert calls == ["answer"]
    assert text == "It is 42"  # tool output itself is not streamed to the client
    assert isinstance(model.seen[1][-1], ToolMessage)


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
