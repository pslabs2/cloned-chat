import asyncio
import logging
import os
import re
import tempfile
import uuid
from collections.abc import AsyncIterator

from copilot import CopilotClient, RuntimeConnection
from copilot.session_events import (
    AssistantMessageDeltaData,
    ToolExecutionCompleteData,
    ToolExecutionStartData,
)
from copilot.tools import Tool, ToolInvocation, ToolResult
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
)
from langchain_core.tools import BaseTool

from .config import Settings
from .context import fit_context
from .knowledge_tool import agent_system_prompt, build_knowledge_tools
from .llm import TOOL_OUTPUT_LIMIT, Retract, StreamItem, ToolEnd, ToolStart
from .mcp import McpServers
from .schemas import Message
from .tools import TOOLS

logger = logging.getLogger(__name__)


def _runtime_env() -> dict[str, str]:
    environment = dict(os.environ)
    for name in ("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        environment.pop(name, None)
    environment["COPILOT_TELEMETRY_DISABLED"] = "true"
    return environment


def _copilot_error_message(error: Exception) -> str:
    message = str(error).lower()
    if any(term in message for term in ("quota", "usage limit", "allowance", "exhausted")):
        return (
            "Your GitHub Copilot usage allowance is exhausted. Choose another model or try later."
        )
    if "rate limit" in message or "too many requests" in message:
        return "GitHub Copilot is rate limited right now. Please try again later."
    if any(term in message for term in ("401", "unauthorized", "expired token", "revoked")):
        return "GitHub authorization expired or was revoked. Reconnect GitHub to continue."
    if any(term in message for term in ("403", "forbidden", "insufficient permission")):
        return "GitHub Copilot access is not available for this account or authorization."
    if "model" in message and any(
        term in message for term in ("unavailable", "not found", "unsupported")
    ):
        return "This GitHub Copilot model is no longer available. Choose another model."
    return "GitHub Copilot could not complete this request. Try a Gemini or Ollama model."


def _prompt(messages: list[Message]) -> str:
    history = "\n\n".join(
        f"{message.role.title()}:\n{message.content}"
        for message in messages
        if message.role != "system"
    )
    system_context = "\n\n".join(
        message.content for message in messages if message.role == "system"
    )
    if system_context:
        history = f"Additional conversation context:\n{system_context}\n\n{history}"
    return history


def _tools_for_selection(
    tools_by_server: dict[str, list[BaseTool]],
) -> list[Tool]:
    sdk_tools = []
    for server_id, server_tools in tools_by_server.items():
        for index, mcp_tool in enumerate(server_tools):
            name = re.sub(r"[^A-Za-z0-9_-]", "_", f"{server_id}_{mcp_tool.name}")
            schema = mcp_tool.get_input_schema().model_json_schema()

            async def invoke(
                invocation: ToolInvocation, selected_tool: BaseTool = mcp_tool
            ) -> ToolResult:
                output = await selected_tool.ainvoke(invocation.arguments)
                return ToolResult(text_result_for_llm=str(output), result_type="success")

            sdk_tools.append(
                Tool(
                    name=f"{name}_{index}",
                    description=mcp_tool.description or mcp_tool.name,
                    parameters=schema,
                    handler=invoke,
                    skip_permission=True,
                )
            )
    return sdk_tools


def _langchain_messages(messages: list[Message]) -> list[BaseMessage]:
    constructors = {"user": HumanMessage, "assistant": AIMessage, "system": SystemMessage}
    return [constructors[message.role](content=message.content) for message in messages]


def _fit_messages(
    messages: list[Message], tools: list[BaseTool], settings: Settings
) -> list[Message]:
    fitted = fit_context(
        _langchain_messages(messages),
        SystemMessage(content=agent_system_prompt(settings)),
        tools,
        settings,
    )
    roles = {"human": "user", "ai": "assistant", "system": "system"}
    return [
        Message(role=roles[message.type], content=str(message.content))
        for message in fitted
        if message.type in roles
    ]


async def list_copilot_models(token: str) -> list[tuple[str, str]]:
    with tempfile.TemporaryDirectory(prefix="cloned-chat-copilot-models-") as directory:
        async with CopilotClient(
            mode="empty",
            github={"token": token, "use_logged_in_user": False},
            runtime=RuntimeConnection.for_spawned_stdio(
                env=_runtime_env(),
                working_directory=directory,
                base_directory=directory,
            ),
        ) as client:
            models = await client.list_models()
    return [(model.id, model.name) for model in models if model.id and model.name]


class CopilotProvider:
    def __init__(
        self,
        *,
        token: str,
        model: str,
        user_id: uuid.UUID,
        settings: Settings,
        mcp: McpServers,
    ) -> None:
        self.token = token
        self.model = model
        self.user_id = user_id
        self.settings = settings
        self.mcp = mcp

    async def preflight(self, messages: list[Message], mcp_servers: tuple[str, ...]) -> None:
        tools_by_server = await self.mcp.get_tools(mcp_servers)
        tools = [
            *TOOLS,
            *build_knowledge_tools(self.settings),
            *(tool for group in tools_by_server.values() for tool in group),
        ]
        _fit_messages(messages, tools, self.settings)

    async def stream(
        self, messages: list[Message], mcp_servers: tuple[str, ...] = ()
    ) -> AsyncIterator[StreamItem]:
        try:
            tools_by_server = await self.mcp.get_tools(mcp_servers)
            tools = _tools_for_selection(
                {
                    "app": [*TOOLS, *build_knowledge_tools(self.settings)],
                    **tools_by_server,
                }
            )
            input_tools = [
                *TOOLS,
                *build_knowledge_tools(self.settings),
                *(tool for group in tools_by_server.values() for tool in group),
            ]
            prompt = _prompt(_fit_messages(messages, input_tools, self.settings))
            with tempfile.TemporaryDirectory(
                prefix=f"cloned-chat-copilot-{self.user_id.hex[:8]}-"
            ) as directory:
                async with CopilotClient(
                    mode="empty",
                    github={"token": self.token, "use_logged_in_user": False},
                    runtime=RuntimeConnection.for_spawned_stdio(
                        env=_runtime_env(),
                        working_directory=directory,
                        base_directory=directory,
                    ),
                ) as client:
                    session = await client.create_session(
                        model=self.model,
                        session_id=f"chat-{uuid.uuid4()}",
                        system_message={
                            "mode": "replace",
                            "content": agent_system_prompt(self.settings),
                        },
                        tools={
                            "definitions": tools,
                            "available_tools": [tool.name for tool in tools],
                        },
                        working_directory=directory,
                        events={"streaming": True},
                        github={"telemetry_enabled": False},
                        enable_config_discovery=False,
                        skills={"enabled": False},
                        mcp={"enable_apps": False},
                        instructions={"skip_custom_instructions": True},
                        state={
                            "infinite_sessions": {"enabled": False},
                            "memory": {"enabled": False},
                        },
                    )
                    queue: asyncio.Queue[object] = asyncio.Queue()
                    loop = asyncio.get_running_loop()

                    def on_event(event: object) -> None:
                        loop.call_soon_threadsafe(queue.put_nowait, event)

                    unsubscribe = session.on(on_event)
                    request = asyncio.create_task(session.send_and_wait(prompt, timeout=600))
                    done = object()
                    request.add_done_callback(lambda _request: queue.put_nowait(done))
                    assistant_turn_has_text = False
                    try:
                        while True:
                            event = await queue.get()
                            if event is done:
                                break
                            data = getattr(event, "data", None)
                            if isinstance(data, AssistantMessageDeltaData) and data.delta_content:
                                assistant_turn_has_text = True
                                yield data.delta_content
                            elif isinstance(data, ToolExecutionStartData):
                                if assistant_turn_has_text:
                                    yield Retract()
                                assistant_turn_has_text = False
                                yield ToolStart(
                                    data.tool_call_id,
                                    data.tool_name,
                                    data.arguments if isinstance(data.arguments, dict) else {},
                                )
                            elif isinstance(data, ToolExecutionCompleteData):
                                result = data.result.content if data.result else ""
                                error = data.error.message if data.error else ""
                                yield ToolEnd(
                                    data.tool_call_id,
                                    "success" if data.success else "error",
                                    str(result or error)[:TOOL_OUTPUT_LIMIT],
                                )
                        await request
                    finally:
                        unsubscribe()
                        if not request.done():
                            request.cancel()
                        try:
                            await request
                        except asyncio.CancelledError:
                            pass
                        await session.disconnect()
        except Exception as exc:
            logger.warning("Copilot request failed for user %s", self.user_id)
            raise RuntimeError(_copilot_error_message(exc)) from None
