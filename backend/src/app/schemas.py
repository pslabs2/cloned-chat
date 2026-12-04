from typing import Literal

from pydantic import BaseModel, Field


class Message(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str


class ChatRequest(BaseModel):
    messages: list[Message] = Field(min_length=1)
    # One of the ids from GET /api/models; the default model when omitted.
    model: str | None = None


class ModelInfo(BaseModel):
    id: str
    provider: str
    name: str


class ModelList(BaseModel):
    models: list[ModelInfo]
    default: str
