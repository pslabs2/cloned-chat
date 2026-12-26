import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse

from ..auth import (
    AuthenticatedUser,
    get_github_access_token,
    get_optional_user,
    require_expected_identity,
)
from ..config import get_settings
from ..context import ContextBudgetExceeded
from ..copilot_adapter import CopilotProvider, list_copilot_models
from ..database import get_session_factory
from ..embeddings import get_embedding_registry, resolve_embedding_model
from ..llm import (
    ChatProvider,
    ModelRegistry,
    Retract,
    ToolEnd,
    ToolStart,
    UnknownModelError,
    get_registry,
)
from ..mcp import McpServers, UnknownMcpServerError, get_mcp_servers
from ..schemas import (
    ChatRequest,
    EmbeddingModelInfo,
    McpServerInfo,
    McpServerList,
    ModelInfo,
    ModelList,
)

router = APIRouter(prefix="/api", tags=["chat"])
logger = logging.getLogger(__name__)

Registry = Annotated[ModelRegistry, Depends(get_registry)]
Mcp = Annotated[McpServers, Depends(get_mcp_servers)]
CurrentUser = Annotated[AuthenticatedUser | None, Depends(get_optional_user)]
ExpectedIdentity = Annotated[str, Header(alias="X-Expected-Identity", min_length=1)]


async def resolve_chat_provider(
    model_id: str | None,
    registry: ModelRegistry,
    mcp: McpServers,
    user: AuthenticatedUser | None,
) -> tuple[str, ChatProvider]:
    if not model_id or not model_id.startswith("github_copilot:"):
        resolved = registry.resolve(model_id)
        return resolved, registry.get(resolved)
    if user is None:
        raise HTTPException(401, "Sign in and connect GitHub to use Copilot models")
    model_name = model_id.partition(":")[2]
    if not model_name:
        raise HTTPException(422, "Unknown Copilot model")
    settings = get_settings()
    async with get_session_factory()() as session:
        token = await get_github_access_token(session, user.id, settings)
    if token is None:
        raise HTTPException(403, "Reconnect GitHub to use Copilot models")
    try:
        models = await list_copilot_models(token)
    except Exception:
        logger.warning("Copilot eligibility check failed for user %s", user.id)
        raise HTTPException(503, "GitHub Copilot is currently unavailable") from None
    if model_name not in {model_id for model_id, _ in models}:
        raise HTTPException(422, "This Copilot model is no longer available")
    return model_id, CopilotProvider(
        token=token,
        model=model_name,
        user_id=user.id,
        settings=settings,
        mcp=mcp,
    )


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.get("/models")
async def list_models(registry: Registry, user: CurrentUser) -> ModelList:
    models = []
    for model_id in registry.model_ids:
        provider, _, name = model_id.partition(":")
        models.append(ModelInfo(id=model_id, provider=provider, name=name or provider))
    if user is not None:
        settings = get_settings()
        try:
            async with get_session_factory()() as session:
                token = await get_github_access_token(session, user.id, settings)
            if token:
                for model_id, name in await list_copilot_models(token):
                    models.append(
                        ModelInfo(
                            id=f"github_copilot:{model_id}",
                            provider="github_copilot",
                            name=name,
                        )
                    )
        except Exception:
            logger.warning("Copilot model discovery failed for user %s", user.id)
    settings = get_settings()
    embedding_registry = get_embedding_registry(settings)
    configured_ids = [model.id for model in embedding_registry]
    default_embedding_model = resolve_embedding_model(None, settings)
    return ModelList(
        models=models,
        default=registry.default,
        embedding_models=configured_ids,
        embedding_model_configs=[
            EmbeddingModelInfo(
                id=model.id,
                name=model.name,
                provider=model.provider,
                dimensions=model.dimensions,
                available=model.available,
                capabilities=list(model.capabilities),
            )
            for model in embedding_registry
        ],
        default_embedding_model=default_embedding_model or "none",
    )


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
async def chat(
    req: ChatRequest,
    registry: Registry,
    mcp: Mcp,
    user: CurrentUser,
    expected_identity: ExpectedIdentity,
) -> StreamingResponse:
    require_expected_identity(expected_identity, user)
    provider_error = None
    try:
        model_id, provider = await resolve_chat_provider(req.model, registry, mcp, user)
    except UnknownModelError:
        raise HTTPException(422, f"Unknown model: {req.model}") from None
    except HTTPException:
        raise
    except Exception as exc:
        provider_error = exc
        provider = None
    try:
        mcp_servers = mcp.resolve(req.mcp_servers)
    except UnknownMcpServerError as exc:
        raise HTTPException(422, f"Unknown MCP server: {exc}") from None
    if provider is not None:
        try:
            if hasattr(provider, "preflight"):
                await provider.preflight(req.messages, mcp_servers)
        except ContextBudgetExceeded:
            raise HTTPException(400, detail={"code": "CONTEXT_BUDGET_EXCEEDED"}) from None
        except Exception as exc:
            provider_error = exc
            provider = None

    async def events() -> AsyncIterator[str]:
        try:
            if provider_error is not None:
                raise provider_error
            assert provider is not None
            async for item in provider.stream(req.messages, mcp_servers):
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
        except ContextBudgetExceeded:
            yield _sse(
                "error", {"code": "CONTEXT_BUDGET_EXCEEDED", "message": "Context budget exceeded"}
            )
        except Exception as exc:  # surface provider errors to the client
            yield _sse("error", {"message": str(exc)})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
