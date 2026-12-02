import json

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGenerationChunk
from langchain_core.tools import tool

from app.config import Settings
from app.llm import AgentProvider, EchoProvider, build_agent, build_chat_model, get_provider
from app.main import app
from app.stt import Transcriber, get_transcriber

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
        # Like real providers, text (e.g. "Let me check") streams before the tool calls.
        for word in message.content.split(" ") if message.content else []:
            yield ChatGenerationChunk(message=AIMessageChunk(content=word + " "))
        if tool_call_chunks:
            chunk = AIMessageChunk(content="", tool_call_chunks=tool_call_chunks)
            yield ChatGenerationChunk(message=chunk)


def _stream_events(provider: AgentProvider) -> list[tuple[str, dict]]:
    app.dependency_overrides[get_provider] = lambda: provider
    try:
        res = client.post("/api/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    finally:
        app.dependency_overrides[get_provider] = lambda: EchoProvider(delay=0)
    assert res.text.rstrip().endswith("event: done\ndata: {}")
    frames = [f.split("\n") for f in res.text.strip().split("\n\n")]
    return [(e.removeprefix("event: "), json.loads(d.removeprefix("data: "))) for e, d in frames]


def _rendered_text(events: list[tuple[str, dict]]) -> str:
    """Text a client shows after applying `token` and `retract` events."""
    text = ""
    for event, data in events:
        text = text + data["content"] if event == "token" else "" if event == "retract" else text
    return text.strip()


def test_agent_streams_model_output_with_system_prompt() -> None:
    model = _ToolFakeModel(messages=iter([AIMessage(content="hello there")]), seen=[])
    settings = Settings(llm_system_prompt="Be terse.")
    events = _stream_events(AgentProvider(build_agent(model, settings)))
    assert [e for e, _ in events].count("token") == 2  # streamed token by token
    assert _rendered_text(events) == "hello there"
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
        messages=iter(
            [AIMessage(content="Let me check", tool_calls=[tool_call]), AIMessage("It is 42")]
        ),
        seen=[],
    )
    events = _stream_events(AgentProvider(build_agent(model, Settings(), tools=[lookup])))
    assert calls == ["answer"]
    names = [e for e, _ in events]
    assert names == ["token"] * 3 + ["retract"] + ["token"] * 3 + ["done"]
    assert _rendered_text(events) == "It is 42"  # pre-tool text and tool output dropped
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


def _transcriber(handler) -> Transcriber:  # noqa: ANN001
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return Transcriber("http://whisper:8000/", "test-model", client)


def _post_audio(transcriber: Transcriber | None, audio: bytes = b"RIFF") -> httpx.Response:
    app.dependency_overrides[get_transcriber] = lambda: transcriber
    try:
        return client.post("/api/transcribe", files={"file": ("rec.webm", audio, "audio/webm")})
    finally:
        del app.dependency_overrides[get_transcriber]


def test_transcribe_forwards_audio_to_whisper() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"text": " hello world "})

    res = _post_audio(_transcriber(handler), b"audio-bytes")
    assert res.status_code == 200
    assert res.json() == {"text": "hello world"}
    assert str(seen[0].url) == "http://whisper:8000/v1/audio/transcriptions"
    body = seen[0].read()
    assert b'name="model"\r\n\r\ntest-model' in body
    assert b'filename="rec.webm"' in body and b"audio-bytes" in body


def test_transcribe_reports_whisper_errors() -> None:
    res = _post_audio(_transcriber(lambda _: httpx.Response(500)))
    assert res.status_code == 502


def test_transcribe_unconfigured_or_empty() -> None:
    assert _post_audio(None).status_code == 503
    assert _post_audio(_transcriber(lambda _: httpx.Response(200)), b"").status_code == 400
