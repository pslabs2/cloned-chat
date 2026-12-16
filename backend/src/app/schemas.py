from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .config import get_settings
from .embeddings import resolve_embedding_model


def validate_embedding_model(value: str | None) -> str | None:
    if value is None or value == "none":
        return value
    resolve_embedding_model(value, get_settings())
    return value


class Message(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str


class ChatRequest(BaseModel):
    messages: list[Message] = Field(min_length=1)
    # One of the ids from GET /api/models; the default model when omitted.
    model: str | None = None
    # Ids from GET /api/mcp-servers the agent may use; all configured servers when omitted.
    mcp_servers: list[str] | None = None
    embedding_model: str | None = None

    _validate_embedding_model = field_validator("embedding_model")(validate_embedding_model)


class ModelInfo(BaseModel):
    id: str
    provider: str
    name: str


class EmbeddingModelInfo(BaseModel):
    id: str
    name: str
    provider: str
    dimensions: int
    available: bool | None
    capabilities: list[str]


class ModelList(BaseModel):
    models: list[ModelInfo]
    default: str
    embedding_models: list[str]
    embedding_model_configs: list[EmbeddingModelInfo]
    default_embedding_model: str


class McpServerInfo(BaseModel):
    id: str
    label: str
    description: str
    # Whether its tools were discovered; unavailable servers are retried later.
    available: bool
    tools: list[str]


class McpServerList(BaseModel):
    servers: list[McpServerInfo]
