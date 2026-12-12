"""Conservative character budgeting for agent model calls."""

import json

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool

from .config import Settings


class ContextBudgetExceeded(ValueError):
    def __init__(self) -> None:
        super().__init__("CONTEXT_BUDGET_EXCEEDED")


def _size(value: object) -> int:
    return len(json.dumps(value, ensure_ascii=True, default=str))


def fit_context(
    messages: list[BaseMessage],
    system: SystemMessage | None,
    tools: list[BaseTool | dict],
    settings: Settings,
) -> list[BaseMessage]:
    tool_specs = [convert_to_openai_tool(tool) for tool in tools]
    available = (
        settings.context_window_characters
        - settings.context_output_reserve_characters
        - settings.context_tool_reserve_characters
    )
    fixed = _size(system.content if system else "") + _size(tool_specs)

    def message_size(message: BaseMessage) -> int:
        return _size(message.model_dump(exclude_none=True))

    sizes = [message_size(message) for message in messages]
    total = fixed + sum(sizes)
    last_user = next(
        (i for i in range(len(messages) - 1, -1, -1) if isinstance(messages[i], HumanMessage)),
        0,
    )
    kept = list(messages)
    removed = set()
    for index in range(last_user):
        if total <= available:
            break
        message = messages[index]
        if isinstance(message, (SystemMessage, ToolMessage)) or (
            isinstance(message, AIMessage) and message.tool_calls
        ):
            continue
        total -= sizes[index]
        removed.add(index)
    if total > available:
        raise ContextBudgetExceeded()
    return [message for index, message in enumerate(kept) if index not in removed]


class ContextBudgetMiddleware(AgentMiddleware):
    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings

    async def awrap_model_call(self, request, handler):
        messages = fit_context(
            request.messages, request.system_message, request.tools, self.settings
        )
        return await handler(request.override(messages=messages))
