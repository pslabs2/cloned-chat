"""Provider-independent LLM service, orchestrated by a LangChain agent.

The app only depends on `ChatProvider.stream`. `get_provider` picks the backend from
settings, so switching between Gemini, OpenAI, Anthropic or a local model is a config
change (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL`), not a code change.

Requests run through a LangChain agent (`create_agent`, built on LangGraph), which owns
the system prompt and the model <-> tool loop; only the model's text is streamed out.
"""

import asyncio
from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Protocol

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    SystemMessage,
)
from langchain_core.tools import BaseTool
from langgraph.graph.state import CompiledStateGraph

from .config import Settings, get_settings
from .schemas import Message
from .tools import TOOLS

_MESSAGE_TYPES: dict[str, type[BaseMessage]] = {
    "user": HumanMessage,
    "assistant": AIMessage,
    "system": SystemMessage,
}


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


class AgentProvider:
    """Streams the final answer of a LangChain agent, running any tool calls in between."""

    def __init__(self, agent: CompiledStateGraph) -> None:
        self.agent = agent

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        lc_messages = [_MESSAGE_TYPES[m.role](content=m.content) for m in messages]
        async for chunk, _ in self.agent.astream({"messages": lc_messages}, stream_mode="messages"):
            # Skip tool results; tool-call chunks carry no text, so only answers remain.
            if isinstance(chunk, AIMessageChunk) and (text := chunk.text):
                yield text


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


def build_agent(
    model: BaseChatModel, settings: Settings, tools: list[BaseTool] = TOOLS
) -> CompiledStateGraph:
    return create_agent(model, tools=tools, system_prompt=settings.llm_system_prompt or None)


@lru_cache
def get_provider() -> ChatProvider:
    settings = get_settings()
    if settings.llm_provider == "echo":
        return EchoProvider()
    return AgentProvider(build_agent(build_chat_model(settings), settings))
