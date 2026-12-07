"""Tools discovered from MCP (Model Context Protocol) servers.

`MCP_SERVERS` below is the registry of servers the app knows about; each is turned on by
setting its URL (e.g. `KUBERNETES_MCP_URL`, `CONTEXT7_MCP_URL`). Every configured server
has its own `McpTools`, so one being unreachable doesn't affect the others. Tools are
discovered with `langchain-mcp-adapters` and each tool call opens its own MCP session.

Discovery runs at startup. A server that is unreachable is retried on a later request, at
most once per `retry_after` seconds; until then it is reported as unavailable.

Users pick which configured servers the agent may use per chat request (`ChatRequest.
mcp_servers`); requests are stateless, so the selection can change mid-conversation.
"""

import asyncio
import logging
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from .config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class McpServerSpec:
    """An MCP server the app can connect to; configured when `url` is set."""

    id: str
    label: str
    description: str
    url: Callable[[Settings], str]
    headers: Callable[[Settings], dict[str, str]] = lambda _: {}


def _context7_headers(settings: Settings) -> dict[str, str]:
    key = settings.context7_api_key and settings.context7_api_key.get_secret_value()
    return {"Authorization": f"Bearer {key}"} if key else {}


MCP_SERVERS = [
    McpServerSpec(
        id="kubernetes",
        label="Kubernetes",
        description="Read-only access to the homelab cluster: pods, logs, events, resources.",
        url=lambda s: s.kubernetes_mcp_url,
    ),
    McpServerSpec(
        id="context7",
        label="Context7",
        description="Up-to-date documentation and code examples for libraries and frameworks.",
        url=lambda s: s.context7_mcp_url,
        headers=_context7_headers,
    ),
]


class ToolSource(Protocol):
    async def get_tools(self) -> list[BaseTool]: ...


class McpTools:
    """Tools discovered from one MCP server, loaded once and retried while unavailable."""

    def __init__(
        self,
        client: ToolSource,
        *,
        name: str = "mcp",
        timeout: float = 10.0,
        retry_after: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._name = name
        self._timeout = timeout
        self._retry_after = retry_after
        self._clock = clock
        # The same list object until discovery succeeds, so callers can cache on identity.
        self._tools: list[BaseTool] = []
        self.loaded = False
        self._next_attempt = 0.0
        self._lock = asyncio.Lock()

    async def get_tools(self) -> list[BaseTool]:
        """Return the discovered tools; empty while the server is unreachable."""
        if self.loaded or self._clock() < self._next_attempt:
            return self._tools
        async with self._lock:
            if not self.loaded and self._clock() >= self._next_attempt:
                await self._load()
        return self._tools

    async def _load(self) -> None:
        try:
            tools = await asyncio.wait_for(self._client.get_tools(), self._timeout)
        except Exception as exc:
            self._next_attempt = self._clock() + self._retry_after
            logger.warning(
                "MCP server %r: tool discovery failed, continuing without it (retry in %gs): %r",
                self._name,
                self._retry_after,
                exc,
            )
            return
        self._tools, self.loaded = tools, True
        logger.info(
            "MCP server %r: discovered %d tools: %s",
            self._name,
            len(tools),
            ", ".join(t.name for t in tools),
        )


class UnknownMcpServerError(LookupError):
    pass


@dataclass
class McpServer:
    spec: McpServerSpec
    tools: McpTools

    @property
    def id(self) -> str:
        return self.spec.id


@dataclass
class McpServers:
    """The configured MCP servers, in registry order."""

    servers: list[McpServer] = field(default_factory=list)

    @property
    def ids(self) -> list[str]:
        return [s.id for s in self.servers]

    def resolve(self, ids: Iterable[str] | None) -> tuple[str, ...]:
        """The selected server ids in registry order; all of them when `ids` is None."""
        if ids is None:
            return tuple(self.ids)
        selected = set(ids)
        if unknown := selected - set(self.ids):
            raise UnknownMcpServerError(", ".join(sorted(unknown)))
        return tuple(i for i in self.ids if i in selected)

    async def discover(self) -> None:
        """Discover every server's tools concurrently; failures only log."""
        await asyncio.gather(*(s.tools.get_tools() for s in self.servers))

    async def get_tools(self, ids: Iterable[str]) -> dict[str, list[BaseTool]]:
        """The tools of the given servers (empty lists for unavailable ones)."""
        by_id = {s.id: s for s in self.servers}
        selected = [by_id[i] for i in ids]
        lists = await asyncio.gather(*(s.tools.get_tools() for s in selected))
        return {s.id: tools for s, tools in zip(selected, lists, strict=True)}


def build_mcp_servers(settings: Settings, specs: list[McpServerSpec] = MCP_SERVERS) -> McpServers:
    servers = []
    for spec in specs:
        if not (url := spec.url(settings)):
            continue
        connection = {"transport": "streamable_http", "url": url}
        if headers := spec.headers(settings):
            connection["headers"] = headers
        client = MultiServerMCPClient({spec.id: connection})
        servers.append(McpServer(spec, McpTools(client, name=spec.id)))
    return McpServers(servers)


@lru_cache
def get_mcp_servers() -> McpServers:
    return build_mcp_servers(get_settings())
