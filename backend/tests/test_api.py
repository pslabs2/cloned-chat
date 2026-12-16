import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGenerationChunk
from langchain_core.tools import ToolException, tool

from app.config import Settings
from app.llm import (
    TOOL_OUTPUT_LIMIT,
    AgentProvider,
    ChatProvider,
    EchoProvider,
    McpAgentProvider,
    ModelRegistry,
    build_agent,
    build_chat_model,
    get_registry,
)
from app.main import app
from app.mcp import (
    MCP_SERVERS,
    McpServer,
    McpServers,
    McpServerSpec,
    McpTools,
    build_mcp_servers,
    get_mcp_servers,
)


def _use_providers(providers: dict[str, ChatProvider]) -> None:
    app.dependency_overrides[get_registry] = lambda: ModelRegistry(
        list(providers), providers.__getitem__
    )


def _use_echo() -> None:
    _use_providers({"echo": EchoProvider(delay=0)})


_use_echo()
client = TestClient(app)


def test_health() -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_version_reports_build_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("GIT_SHA", "abc1234")
    get_settings.cache_clear()
    try:
        res = TestClient(create_app()).get("/api/version").json()
    finally:
        get_settings.cache_clear()
    assert res == {"version": "0.1.0", "commit": "abc1234"}


def test_chat_streams_tokens() -> None:
    res = client.post("/api/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    assert "event: token" in res.text
    assert res.text.rstrip().endswith("event: done\ndata: {}")


def test_chat_rejects_empty_messages() -> None:
    assert client.post("/api/chat", json={"messages": []}).status_code == 422


@pytest.mark.parametrize("model", ["embeddinggemma", "qwen3-embedding:0.6b"])
def test_chat_accepts_supported_embedding_models(model: str) -> None:
    response = client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": "hi"}], "embedding_model": model},
    )
    assert response.status_code == 200


def test_chat_accepts_explicit_semantic_retrieval_disable() -> None:
    response = client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": "hi"}], "embedding_model": "none"},
    )
    assert response.status_code == 200


def test_chat_rejects_unknown_embedding_model() -> None:
    response = client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": "hi"}], "embedding_model": "unknown"},
    )
    assert response.status_code == 422


class _ReplyProvider:
    def __init__(self, reply: str) -> None:
        self.reply = reply

    async def stream(self, messages, mcp_servers=()):  # noqa: ANN001, ANN201
        yield self.reply


def test_models_lists_configured_models_with_default_first() -> None:
    _use_providers(
        {"google_genai:gemini-3.5-flash-lite": EchoProvider(), "ollama:llama3.2:3b": EchoProvider()}
    )
    try:
        res = client.get("/api/models").json()
    finally:
        _use_echo()
    assert res == {
        "models": [
            {
                "id": "google_genai:gemini-3.5-flash-lite",
                "provider": "google_genai",
                "name": "gemini-3.5-flash-lite",
            },
            {"id": "ollama:llama3.2:3b", "provider": "ollama", "name": "llama3.2:3b"},
        ],
        "default": "google_genai:gemini-3.5-flash-lite",
        "embedding_models": ["embeddinggemma", "qwen3-embedding:0.6b"],
        "embedding_model_configs": [
            {
                "id": "embeddinggemma",
                "name": "EmbeddingGemma",
                "provider": "ollama",
                "dimensions": 768,
                "available": True,
                "capabilities": ["text", "semantic-retrieval"],
            },
            {
                "id": "qwen3-embedding:0.6b",
                "name": "Qwen3 Embedding 0.6B",
                "provider": "ollama",
                "dimensions": 768,
                "available": True,
                "capabilities": ["text", "semantic-retrieval"],
            },
        ],
        "default_embedding_model": "embeddinggemma",
    }


@pytest.mark.parametrize(("model", "reply"), [(None, "from a"), ("b:2", "from b")])
def test_chat_uses_requested_model_or_default(model: str | None, reply: str) -> None:
    _use_providers({"a:1": _ReplyProvider("from a"), "b:2": _ReplyProvider("from b")})
    try:
        body = {"messages": [{"role": "user", "content": "hi"}], "model": model}
        res = client.post("/api/chat", json=body)
    finally:
        _use_echo()
    assert json.dumps({"content": reply}) in res.text


def test_chat_rejects_unknown_model() -> None:
    body = {"messages": [{"role": "user", "content": "hi"}], "model": "openai:gpt-4o"}
    res = client.post("/api/chat", json=body)
    assert res.status_code == 422
    assert res.json() == {"detail": "Unknown model: openai:gpt-4o"}


def test_chat_reports_provider_build_failure_as_error_event() -> None:
    def build(model_id: str) -> ChatProvider:
        raise ValueError("GOOGLE_API_KEY is not set")

    app.dependency_overrides[get_registry] = lambda: ModelRegistry(["google_genai:x"], build)
    try:
        res = client.post("/api/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    finally:
        _use_echo()
    assert res.text == 'event: error\ndata: {"message": "GOOGLE_API_KEY is not set"}\n\n'


def test_models_setting_parses_comma_list() -> None:
    settings = Settings(llm_models=" google_genai:gemini-3.5-flash-lite , ollama:llama3.2:3b,echo")
    assert settings.llm_models == [
        "google_genai:gemini-3.5-flash-lite",
        "ollama:llama3.2:3b",
        "echo",
    ]


@pytest.mark.parametrize("value", ["", "ollama", "ollama:", ":llama3.2", "echo,echo"])
def test_models_setting_rejects_invalid_ids(value: str) -> None:
    with pytest.raises(ValueError):
        Settings(llm_models=value)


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
    _use_providers({"fake:model": provider})
    try:
        res = client.post("/api/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    finally:
        _use_echo()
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
    assert names == (
        ["token"] * 3 + ["retract", "tool_start", "tool_end"] + ["token"] * 3 + ["done"]
    )
    assert events[4][1] == {"id": "call_1", "name": "lookup", "args": {"query": "answer"}}
    assert events[5][1] == {"id": "call_1", "status": "success", "output": "42"}
    assert _rendered_text(events) == "It is 42"  # pre-tool text and tool output dropped
    assert isinstance(model.seen[1][-1], ToolMessage)


def test_context_overflow_before_stream_returns_400_without_calling_model() -> None:
    model = _ToolFakeModel(messages=iter([AIMessage(content="not called")]), seen=[])
    settings = Settings(
        llm_system_prompt="x" * 1000,
        context_window_characters=1000,
        context_output_reserve_characters=0,
        context_tool_reserve_characters=0,
    )
    _use_providers({"fake:model": McpAgentProvider(model, settings, McpServers())})
    try:
        response = client.post(
            "/api/chat", json={"messages": [{"role": "user", "content": "hello"}]}
        )
    finally:
        _use_echo()
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "CONTEXT_BUDGET_EXCEEDED"
    assert model.seen == []


def test_context_overflow_after_tool_is_streamed_without_second_model_call() -> None:
    @tool
    def large_result() -> str:
        """Return a large result."""
        return "x" * 4000

    model = _ToolFakeModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[{"name": "large_result", "args": {}, "id": "call_1"}],
                ),
                AIMessage(content="not called"),
            ]
        ),
        seen=[],
    )
    settings = Settings(
        llm_system_prompt="",
        context_window_characters=2000,
        context_output_reserve_characters=0,
        context_tool_reserve_characters=0,
    )
    _use_providers(
        {"fake:model": AgentProvider(build_agent(model, settings, tools=[large_result]))}
    )
    try:
        response = client.post(
            "/api/chat", json={"messages": [{"role": "user", "content": "hello"}]}
        )
    finally:
        _use_echo()
    assert response.status_code == 200
    assert "CONTEXT_BUDGET_EXCEEDED" in response.text
    assert "event: error" in response.text
    assert len(model.seen) == 1


class _FakeMcpClient:
    def __init__(self, *results: list | Exception) -> None:
        self.results = list(results)
        self.calls = 0

    async def get_tools(self) -> list:
        self.calls += 1
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def test_mcp_tools_retry_discovery_after_failure_then_cache() -> None:
    now = [0.0]
    mcp = McpTools(
        _FakeMcpClient(ConnectionError("down"), [_lookup]), retry_after=30, clock=lambda: now[0]
    )
    assert asyncio.run(mcp.get_tools()) == []
    now[0] = 10
    assert asyncio.run(mcp.get_tools()) == []  # not retried yet
    assert mcp._client.calls == 1
    now[0] = 30
    assert asyncio.run(mcp.get_tools()) == [_lookup]
    assert asyncio.run(mcp.get_tools()) == [_lookup]
    assert mcp._client.calls == 2


@tool
def _lookup(query: str) -> str:
    """Look something up."""
    return "42"


@tool
def _docs(library: str) -> str:
    """Read a library's docs."""
    return "docs"


def _mcp_servers(**clients: _FakeMcpClient) -> McpServers:
    return McpServers(
        [
            McpServer(McpServerSpec(i, i.title(), f"{i} tools", url=lambda _: ""), McpTools(c))
            for i, c in clients.items()
        ]
    )


def _agent_tools(agent) -> set[str]:  # noqa: ANN001
    return set(agent.nodes["tools"].bound.tools_by_name) if "tools" in agent.nodes else set()


def test_mcp_agent_gets_mcp_tools_once_discovered() -> None:
    now = [0.0]
    client = _FakeMcpClient(ConnectionError("down"), [_lookup])
    mcp = McpServers([McpServer(MCP_SERVERS[0], McpTools(client, clock=lambda: now[0]))])
    tool_call = {"name": "_lookup", "args": {"query": "answer"}, "id": "call_1"}
    model = _ToolFakeModel(
        messages=iter(
            [AIMessage("no tools"), AIMessage("", tool_calls=[tool_call]), AIMessage("42")]
        ),
        seen=[],
    )
    _use_mcp(mcp)
    try:
        provider = McpAgentProvider(model, Settings(), mcp)
        assert _rendered_text(_stream_events(provider)) == "no tools"
        assert "_lookup" not in _agent_tools(asyncio.run(provider.get_agent(("kubernetes",))))
        now[0] = 60
        assert _rendered_text(_stream_events(provider)) == "42"
    finally:
        _reset_mcp()
    assert isinstance(model.seen[-1][-1], ToolMessage) and model.seen[-1][-1].content == "42"


def test_mcp_agent_uses_only_selected_servers_and_caches_agents() -> None:
    mcp = _mcp_servers(kubernetes=_FakeMcpClient([_lookup]), context7=_FakeMcpClient([_docs]))
    provider = McpAgentProvider(_ToolFakeModel(messages=iter([]), seen=[]), Settings(), mcp)

    def agent(*ids: str):  # noqa: ANN202
        return asyncio.run(provider.get_agent(ids))

    local = _agent_tools(agent())
    assert _agent_tools(agent("kubernetes")) == local | {"_lookup"}
    assert _agent_tools(agent("context7")) == local | {"_docs"}
    assert _agent_tools(agent("kubernetes", "context7")) == local | {"_lookup", "_docs"}
    assert agent("kubernetes") is agent("kubernetes")


def _use_mcp(mcp: McpServers) -> None:
    app.dependency_overrides[get_mcp_servers] = lambda: mcp


def _reset_mcp() -> None:
    app.dependency_overrides[get_mcp_servers] = lambda: McpServers()


_reset_mcp()


def test_mcp_servers_lists_each_server_with_its_own_status() -> None:
    _use_mcp(
        _mcp_servers(
            kubernetes=_FakeMcpClient(ConnectionError("down")), context7=_FakeMcpClient([_docs])
        )
    )
    try:
        res = client.get("/api/mcp-servers").json()
    finally:
        _reset_mcp()
    assert res == {
        "servers": [
            {
                "id": "kubernetes",
                "label": "Kubernetes",
                "description": "kubernetes tools",
                "available": False,
                "tools": [],
            },
            {
                "id": "context7",
                "label": "Context7",
                "description": "context7 tools",
                "available": True,
                "tools": ["_docs"],
            },
        ]
    }


class _SelectionProvider:
    def __init__(self) -> None:
        self.selections: list[tuple[str, ...]] = []

    async def stream(self, messages, mcp_servers=()):  # noqa: ANN001, ANN201
        self.selections.append(mcp_servers)
        yield "ok"


@pytest.mark.parametrize(
    ("requested", "expected"),
    [
        (None, ("kubernetes", "context7")),
        (["context7", "kubernetes"], ("kubernetes", "context7")),
        (["context7"], ("context7",)),
        ([], ()),
    ],
)
def test_chat_passes_selected_mcp_servers(requested: list[str] | None, expected: tuple) -> None:
    provider = _SelectionProvider()
    _use_providers({"fake:model": provider})
    _use_mcp(_mcp_servers(kubernetes=_FakeMcpClient([]), context7=_FakeMcpClient([])))
    body: dict = {"messages": [{"role": "user", "content": "hi"}]}
    if requested is not None:
        body["mcp_servers"] = requested
    try:
        assert client.post("/api/chat", json=body).status_code == 200
    finally:
        _use_echo()
        _reset_mcp()
    assert provider.selections == [expected]


def test_chat_rejects_unknown_mcp_server() -> None:
    res = client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": "hi"}], "mcp_servers": ["nope"]},
    )
    assert res.status_code == 422
    assert res.json()["detail"] == "Unknown MCP server: nope"


def test_build_mcp_servers_only_includes_configured_servers() -> None:
    assert build_mcp_servers(Settings(kubernetes_mcp_url="", context7_mcp_url="")).ids == []
    servers = build_mcp_servers(
        Settings(
            kubernetes_mcp_url="",
            context7_mcp_url="https://mcp.context7.com/mcp",
            context7_api_key="k",
        )
    )
    assert servers.ids == ["context7"]
    connection = servers.servers[0].tools._client.connections["context7"]
    assert connection["headers"] == {"Authorization": "Bearer k"}


def test_agent_reports_failed_tools_and_truncates_output() -> None:
    @tool
    def logs() -> str:
        """Read logs."""
        return "x" * (TOOL_OUTPUT_LIMIT + 5)

    @tool
    def broken() -> str:
        """Always fails."""
        raise ToolException("boom")

    broken.handle_tool_error = True
    calls = [
        {"name": "logs", "args": {}, "id": "call_1"},
        {"name": "broken", "args": {}, "id": "call_2"},
    ]
    model = _ToolFakeModel(
        messages=iter([AIMessage("", tool_calls=calls), AIMessage("done")]), seen=[]
    )
    events = _stream_events(AgentProvider(build_agent(model, Settings(), tools=[logs, broken])))
    ends = {d["id"]: d for e, d in events if e == "tool_end"}
    assert ends["call_1"]["status"] == "success"
    assert ends["call_1"]["output"] == "x" * TOOL_OUTPUT_LIMIT + "\n… (5 more chars)"
    assert ends["call_2"]["status"] == "error"
    assert "boom" in ends["call_2"]["output"]


@pytest.mark.parametrize(
    ("provider", "model", "expected"),
    [
        ("openai", "gpt-4o-mini", "ChatOpenAI"),
        ("anthropic", "claude-sonnet-4-5", "ChatAnthropic"),
        ("google_genai", "gemini-3.5-flash-lite", "ChatGoogleGenerativeAI"),
        ("ollama", "llama3.2", "ChatOllama"),
    ],
)
def test_build_chat_model_switches_provider(
    provider: str, model: str, expected: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.setenv(var, "test-key")
    assert type(build_chat_model(provider, model, Settings())).__name__ == expected
