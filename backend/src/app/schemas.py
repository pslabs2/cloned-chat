from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .embeddings import DEFAULT_EMBEDDING_MODEL, EMBEDDING_MODELS


def validate_embedding_model(value: str) -> str:
    if value not in EMBEDDING_MODELS:
        raise ValueError(f"Unsupported embedding model: {value}")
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
    embedding_model: str = DEFAULT_EMBEDDING_MODEL

    _validate_embedding_model = field_validator("embedding_model")(validate_embedding_model)


class ModelInfo(BaseModel):
    id: str
    provider: str
    name: str


class ModelList(BaseModel):
    models: list[ModelInfo]
    default: str
    embedding_models: list[str]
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
