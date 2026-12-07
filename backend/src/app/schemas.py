from typing import Literal

from pydantic import BaseModel, Field


class Message(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str


class ChatRequest(BaseModel):
    messages: list[Message] = Field(min_length=1)
    # One of the ids from GET /api/models; the default model when omitted.
    model: str | None = None
    # Ids from GET /api/mcp-servers the agent may use; all configured servers when omitted.
    mcp_servers: list[str] | None = None


class ModelInfo(BaseModel):
    id: str
    provider: str
    name: str


class ModelList(BaseModel):
    models: list[ModelInfo]
    default: str


class McpServerInfo(BaseModel):
    id: str
    label: str
    description: str
    # Whether its tools were discovered; unavailable servers are retried later.
    available: bool
    tools: list[str]


class McpServerList(BaseModel):
    servers: list[McpServerInfo]
