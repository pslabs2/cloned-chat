import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from ..llm import ModelRegistry, Retract, ToolEnd, ToolStart, UnknownModelError, get_registry
from ..mcp import McpServers, UnknownMcpServerError, get_mcp_servers
from ..schemas import ChatRequest, McpServerInfo, McpServerList, ModelInfo, ModelList

router = APIRouter(prefix="/api", tags=["chat"])

Registry = Annotated[ModelRegistry, Depends(get_registry)]
Mcp = Annotated[McpServers, Depends(get_mcp_servers)]


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.get("/models")
async def list_models(registry: Registry) -> ModelList:
    models = []
    for model_id in registry.model_ids:
        provider, _, name = model_id.partition(":")
        models.append(ModelInfo(id=model_id, provider=provider, name=name or provider))
    return ModelList(models=models, default=registry.default)


@router.get("/mcp-servers")
async def list_mcp_servers(mcp: Mcp) -> McpServerList:
    """The configured MCP servers; unavailable ones are retried (rate-limited) first."""
    tools = await mcp.get_tools(mcp.ids)
    return McpServerList(
        servers=[
            McpServerInfo(
                id=s.id,
                label=s.spec.label,
                description=s.spec.description,
                available=s.tools.loaded,
                tools=[t.name for t in tools[s.id]],
            )
            for s in mcp.servers
        ]
    )


@router.post("/chat")
async def chat(req: ChatRequest, registry: Registry, mcp: Mcp) -> StreamingResponse:
    try:
        model_id = registry.resolve(req.model)
    except UnknownModelError:
        raise HTTPException(422, f"Unknown model: {req.model}") from None
    try:
        mcp_servers = mcp.resolve(req.mcp_servers)
    except UnknownMcpServerError as exc:
        raise HTTPException(422, f"Unknown MCP server: {exc}") from None

    async def events() -> AsyncIterator[str]:
        try:
            # Built here so a misconfigured provider (e.g. missing API key) surfaces as an
            # `error` event like any other provider failure.
            async for item in registry.get(model_id).stream(req.messages, mcp_servers):
                if isinstance(item, Retract):
                    yield _sse("retract", {})
                elif isinstance(item, ToolStart):
                    yield _sse("tool_start", {"id": item.id, "name": item.name, "args": item.args})
                elif isinstance(item, ToolEnd):
                    yield _sse(
                        "tool_end", {"id": item.id, "status": item.status, "output": item.output}
                    )
                else:
                    yield _sse("token", {"content": item})
            yield _sse("done", {})
        except Exception as exc:  # surface provider errors to the client
            yield _sse("error", {"message": str(exc)})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
