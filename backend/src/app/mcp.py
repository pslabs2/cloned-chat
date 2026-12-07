"""Tools discovered from MCP (Model Context Protocol) servers.

`KUBERNETES_MCP_URL` points at a kubernetes-mcp-server's Streamable HTTP endpoint; its tools
(listing pods, reading logs, ...) are discovered with `langchain-mcp-adapters` and given to
the agent next to the local tools in `tools.py`. Each tool call opens its own MCP session.

Discovery runs at startup. If the server is unreachable the app keeps working without MCP
tools and retries discovery on a later request, at most once per `retry_after` seconds.
"""

import asyncio
import logging
import time
from collections.abc import Callable
from functools import lru_cache

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from .config import get_settings

logger = logging.getLogger(__name__)


class McpTools:
    """Tools discovered from MCP servers, loaded once and retried while unavailable."""

    def __init__(
        self,
        client: MultiServerMCPClient | None,
        *,
        timeout: float = 10.0,
        retry_after: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._timeout = timeout
        self._retry_after = retry_after
        self._clock = clock
        # The same list object until discovery succeeds, so callers can cache on identity.
        self._tools: list[BaseTool] = []
        self._loaded = client is None
        self._next_attempt = 0.0
        self._lock = asyncio.Lock()

    async def get_tools(self) -> list[BaseTool]:
        """Return the discovered tools; empty while no MCP server is configured or reachable."""
        if self._loaded or self._clock() < self._next_attempt:
            return self._tools
        async with self._lock:
            if not self._loaded and self._clock() >= self._next_attempt:
                await self._load()
        return self._tools

    async def _load(self) -> None:
        assert self._client is not None
        try:
            tools = await asyncio.wait_for(self._client.get_tools(), self._timeout)
        except Exception as exc:
            self._next_attempt = self._clock() + self._retry_after
            logger.warning(
                "MCP tool discovery failed, continuing without MCP tools (retry in %gs): %r",
                self._retry_after,
                exc,
            )
            return
        self._tools, self._loaded = tools, True
        logger.info("Discovered %d MCP tools: %s", len(tools), ", ".join(t.name for t in tools))


def build_mcp_client(kubernetes_mcp_url: str) -> MultiServerMCPClient | None:
    if not kubernetes_mcp_url:
        return None
    return MultiServerMCPClient(
        {"kubernetes": {"transport": "streamable_http", "url": kubernetes_mcp_url}}
    )


@lru_cache
def get_mcp_tools() -> McpTools:
    return McpTools(build_mcp_client(get_settings().kubernetes_mcp_url))
