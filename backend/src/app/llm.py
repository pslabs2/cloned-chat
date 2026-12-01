"""Provider-independent LLM service.

The app only depends on `ChatProvider.stream`. `get_provider` picks the backend from
settings, so switching between Gemini, OpenAI, Anthropic or a local model is a config
change (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL`), not a code change.
"""

import asyncio
from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Protocol

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    SystemMessage,
)
from langgraph.graph.state import CompiledStateGraph

from .config import Settings, get_settings
from .schemas import Message

_MESSAGE_TYPES: dict[str, type[BaseMessage]] = {
    "user": HumanMessage,
    "assistant": AIMessage,
    "system": SystemMessage,
}


def _to_lc_messages(messages: list[Message]) -> list[BaseMessage]:
    return [_MESSAGE_TYPES[m.role](content=m.content) for m in messages]


class ChatProvider(Protocol):
    def stream(self, messages: list[Message]) -> AsyncIterator[str]: ...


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


class LangChainProvider:
    """Streams from any LangChain chat model."""

    def __init__(self, model: BaseChatModel) -> None:
        self.model = model

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        async for chunk in self.model.astream(_to_lc_messages(messages)):
            if text := chunk.text:
                yield text


class AgentProvider:
    """Streams the final answer of a LangChain agent, running any tool calls in between.

    A model turn can send text (e.g. "Let me check") before its tool-call chunks, so a
    single chunk can't tell whether its turn requests tools. Chunks are merged per turn
    (they share an id) and a turn is yielded only once it has ended without tool calls.
    The final answer therefore arrives in one piece instead of token by token.
    """

    def __init__(self, agent: CompiledStateGraph) -> None:
        self.agent = agent

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        turn: AIMessageChunk | None = None
        async for chunk, _ in self.agent.astream(
            {"messages": _to_lc_messages(messages)}, stream_mode="messages"
        ):
            if not isinstance(chunk, AIMessageChunk):
                continue  # tool results
            if turn is None or chunk.id != turn.id:
                if turn is not None and (text := _answer_text(turn)):
                    yield text
                turn = chunk
            else:
                turn += chunk
        if turn is not None and (text := _answer_text(turn)):
            yield text


def _answer_text(turn: AIMessageChunk) -> str:
    """Text of a finished model turn, or "" if the turn requested tools."""
    return "" if turn.tool_call_chunks else turn.text


def build_chat_model(settings: Settings) -> BaseChatModel:
    """Build a chat model for `settings.llm_provider`.

    Any provider supported by `init_chat_model` works, e.g. `openai`, `anthropic`,
    `google_genai` (Gemini) or `ollama` (local). For OpenAI-compatible local servers
    (vLLM, LM Studio, llama.cpp) use `openai` with `LLM_BASE_URL`.
    """
    kwargs: dict = {"temperature": settings.llm_temperature}
    if settings.llm_base_url:
        kwargs["base_url"] = settings.llm_base_url
    if settings.llm_api_key:
        kwargs["api_key"] = settings.llm_api_key.get_secret_value()
    return init_chat_model(settings.llm_model, model_provider=settings.llm_provider, **kwargs)


@lru_cache
def get_provider() -> ChatProvider:
    settings = get_settings()
    if settings.llm_provider == "echo":
        return EchoProvider()
    return LangChainProvider(build_chat_model(settings))