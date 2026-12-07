"""Provider-independent LLM service, orchestrated by a LangChain agent.

The app only depends on `ChatProvider.stream`. `ModelRegistry` holds the models users may
choose from (`LLM_MODELS`, e.g. `google_genai:gemini-3.5-flash-lite,ollama:llama3.2`) and builds
a provider for each on first use, so offering Gemini, OpenAI, Anthropic or a local model is
a config change, not a code change.

Requests run through a LangChain agent (`create_agent`, built on LangGraph), which owns
the system prompt and the model <-> tool loop; only the model's text is streamed out.
The agent's tools are the local ones in `tools.py` plus any discovered from MCP servers
(`mcp.py`).
"""

import asyncio
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from functools import lru_cache, partial
from typing import Any, Literal, Protocol

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import BaseTool
from langgraph.graph.state import CompiledStateGraph

from .config import Settings, get_settings
from .mcp import McpTools, get_mcp_tools
from .schemas import Message
from .tools import TOOLS

_MESSAGE_TYPES: dict[str, type[BaseMessage]] = {
    "user": HumanMessage,
    "assistant": AIMessage,
    "system": SystemMessage,
}


def _to_lc_messages(messages: list[Message]) -> list[BaseMessage]:
    return [_MESSAGE_TYPES[m.role](content=m.content) for m in messages]


@dataclass(frozen=True)
class Retract:
    """Discard the text streamed so far in this response (it preceded a tool call)."""


# Longest tool output sent to the client; tool results (e.g. pod logs) can be huge.
TOOL_OUTPUT_LIMIT = 4000


@dataclass(frozen=True)
class ToolStart:
    """The agent started running a tool."""

    id: str
    name: str
    args: dict[str, Any]


@dataclass(frozen=True)
class ToolEnd:
    """A tool finished; `output` is its result, truncated to `TOOL_OUTPUT_LIMIT` chars."""

    id: str
    status: Literal["success", "error"]
    output: str


StreamItem = str | Retract | ToolStart | ToolEnd


class ChatProvider(Protocol):
    def stream(self, messages: list[Message]) -> AsyncIterator[StreamItem]: ...


def _truncate(text: str, limit: int = TOOL_OUTPUT_LIMIT) -> str:
    return text if len(text) <= limit else f"{text[:limit]}\n… ({len(text) - limit} more chars)"


class EchoProvider:
    """Offline provider that streams back the last user message (default; no API key)."""

    def __init__(self, delay: float = 0.03) -> None:
        self.delay = delay

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        last = next((m.content for m in reversed(messages) if m.role == "user"), "")
        reply = f"You said: {last}"
        for word in reply.split(" "):
            await asyncio.sleep(self.delay)
            yield word + " "


class AgentProvider:
    """Streams the final answer of a LangChain agent, running any tool calls in between.

    A model turn can send text (e.g. "Let me check") before its tool-call chunks, so a
    single chunk can't tell whether its turn requests tools. Text is streamed as it
    arrives; if the turn (chunks sharing an id) then turns out to call tools, a
    `Retract` is yielded so the client drops it, and the rest of that turn is skipped.

    Tool activity comes from the graph's `updates`: a `ToolStart` for each tool call once
    the model's turn is complete, and a `ToolEnd` as each tool's result arrives.
    """

    def __init__(self, agent: CompiledStateGraph) -> None:
        self.agent = agent

    async def get_agent(self) -> CompiledStateGraph:
        return self.agent

    async def stream(self, messages: list[Message]) -> AsyncIterator[StreamItem]:
        agent = await self.get_agent()
        turn_id: str | None = None
        streamed = calls_tools = False
        async for mode, payload in agent.astream(
            {"messages": _to_lc_messages(messages)}, stream_mode=["messages", "updates"]
        ):
            if mode == "updates":
                for item in _tool_activity(payload):
                    yield item
                continue
            chunk, _ = payload
            if not isinstance(chunk, AIMessageChunk):
                continue  # tool results, reported from `updates`
            if chunk.id != turn_id:
                turn_id, streamed, calls_tools = chunk.id, False, False
            if calls_tools:
                continue
            if chunk.tool_call_chunks:
                calls_tools = True
                if streamed:
                    yield Retract()
            elif text := chunk.text:
                streamed = True
                yield text


def _tool_activity(update: dict[str, Any]) -> list[ToolStart | ToolEnd]:
    """Tool calls and results among the messages a graph step added."""
    items: list[ToolStart | ToolEnd] = []
    for node_update in update.values():
        if not isinstance(node_update, dict):
            continue  # e.g. interrupts
        for message in node_update.get("messages", []):
            if isinstance(message, AIMessage):
                items += [
                    ToolStart(c["id"] or "", c["name"], c["args"]) for c in message.tool_calls
                ]
            elif isinstance(message, ToolMessage):
                status = "error" if message.status == "error" else "success"
                items.append(ToolEnd(message.tool_call_id, status, _truncate(message.text)))
    return items


class McpAgentProvider(AgentProvider):
    """An `AgentProvider` whose agent also gets the tools discovered from MCP servers.

    MCP tools may only become available after startup, so the agent is rebuilt whenever
    the discovered tool list changes.
    """

    def __init__(self, model: BaseChatModel, settings: Settings, mcp_tools: McpTools) -> None:
        self.model = model
        self.settings = settings
        self.mcp_tools = mcp_tools
        self._agent_mcp_tools: list[BaseTool] | None = None

    async def get_agent(self) -> CompiledStateGraph:
        mcp_tools = await self.mcp_tools.get_tools()
        if mcp_tools is not self._agent_mcp_tools:
            self.agent = build_agent(self.model, self.settings, [*TOOLS, *mcp_tools])
            self._agent_mcp_tools = mcp_tools
        return self.agent


def build_chat_model(provider: str, model: str, settings: Settings) -> BaseChatModel:
    """Build a chat model with any provider supported by `init_chat_model`.

    E.g. `openai`, `anthropic`, `google_genai` (Gemini) or `ollama` (local). Each provider
    reads its credentials and endpoint from its own env vars (`OPENAI_API_KEY`,
    `OPENAI_BASE_URL`, `GOOGLE_API_KEY`, `OLLAMA_HOST`, ...); for OpenAI-compatible local
    servers (vLLM, LM Studio, llama.cpp) use `openai` with `OPENAI_BASE_URL`.
    """
    return init_chat_model(model, model_provider=provider, temperature=settings.llm_temperature)


def build_agent(
    model: BaseChatModel, settings: Settings, tools: list[BaseTool] = TOOLS
) -> CompiledStateGraph:
    return create_agent(model, tools=tools, system_prompt=settings.llm_system_prompt or None)


def build_provider(model_id: str, settings: Settings) -> ChatProvider:
    provider, _, model = model_id.partition(":")
    if provider == "echo":
        return EchoProvider()
    return McpAgentProvider(build_chat_model(provider, model, settings), settings, get_mcp_tools())


class UnknownModelError(LookupError):
    pass


class ModelRegistry:
    """The models users can choose from, each built into a cached provider on first use."""

    def __init__(self, model_ids: list[str], build: Callable[[str], ChatProvider]) -> None:
        self.model_ids = model_ids
        self._build = build
        self._providers: dict[str, ChatProvider] = {}

    @property
    def default(self) -> str:
        return self.model_ids[0]

    def resolve(self, model_id: str | None) -> str:
        """Return `model_id`, or the default when it's unset; raise if it isn't offered."""
        if model_id is None:
            return self.default
        if model_id not in self.model_ids:
            raise UnknownModelError(model_id)
        return model_id

    def get(self, model_id: str) -> ChatProvider:
        if model_id not in self._providers:
            self._providers[model_id] = self._build(self.resolve(model_id))
        return self._providers[model_id]


@lru_cache
def get_registry() -> ModelRegistry:
    settings = get_settings()
    return ModelRegistry(settings.llm_models, partial(build_provider, settings=settings))
