from functools import lru_cache
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Chatbot API"
    # Commit the image was built from; set by the Dockerfile's GIT_SHA build arg.
    git_sha: str = "dev"
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]
    database_url: SecretStr = SecretStr("")
    database_pool_size: int = 5
    database_max_overflow: int = 10
    google_oauth_client_id: str = ""
    google_oauth_client_secret: SecretStr | None = None
    github_oauth_client_id: str = ""
    github_oauth_client_secret: SecretStr | None = None
    auth_account_access_enabled: bool = False
    oauth_redirect_base_url: str = "http://localhost:8000"
    auth_frontend_url: str = "http://localhost:5173"
    auth_cookie_secure: bool = True
    github_token_encryption_key: SecretStr = SecretStr("")

    # Models users can choose from, as comma-separated `provider:model` ids; the first is the
    # default. Providers: "echo" (offline), "openai", "anthropic", "google_genai", "ollama", ...
    # Credentials and endpoints come from each provider's own env vars (GOOGLE_API_KEY, ...).
    llm_models: Annotated[list[str], NoDecode] = ["echo"]
    llm_temperature: float = 0.7
    # Custom system prompt; knowledge grounding instructions are added separately.
    llm_system_prompt: str = "You are a very sarcastic but helpful assistant."

    # Independent of the conversational models; only initialized when embeddings are used.
    embedding_provider: str = "ollama"
    embedding_model: str = Field(default="embeddinggemma", min_length=1)
    embedding_models: Annotated[list[str], NoDecode] = [
        "embeddinggemma",
        "qwen3-embedding:0.6b",
    ]
    embedding_dimensions: int = Field(default=768, gt=0)
    embedding_ollama_url: str = Field(default="http://localhost:11434", min_length=1)
    knowledge_retrieval_enabled: bool = False
    knowledge_collections: Annotated[list[str], NoDecode] = []
    knowledge_top_k: int = Field(default=5, gt=0)
    knowledge_min_similarity: float = Field(default=0.5, ge=-1, le=1, allow_inf_nan=False)
    knowledge_max_context_chars: int = Field(default=4000, gt=0)
    history_recent_messages: int = Field(default=20, ge=0)
    history_retrieved_messages: int = Field(default=5, ge=0)
    context_window_characters: int = Field(default=120000, gt=0)
    context_output_reserve_characters: int = Field(default=8000, ge=0)
    context_tool_reserve_characters: int = Field(default=4000, ge=0)

    # Streamable HTTP endpoint of a kubernetes-mcp-server whose tools the agent may use,
    # e.g. http://kubernetes-mcp-server.mcp.svc.cluster.local:8080/mcp. Empty disables it.
    kubernetes_mcp_url: str = ""
    # Streamable HTTP endpoint of Context7 (library docs), e.g. https://mcp.context7.com/mcp,
    # with an optional API key for higher rate limits. Empty disables it.
    context7_mcp_url: str = ""
    context7_api_key: SecretStr | None = None

    # Speech-to-text: base URL of a speaches server; live transcription uses its realtime API.
    # Empty disables WS /api/transcribe.
    stt_url: str = ""
    stt_model: str = "Systran/faster-distil-whisper-small.en"
    # Spoken language hint (ISO 639-1); empty lets the model detect it.
    stt_language: str = "en"
    stt_api_key: SecretStr | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, v: object) -> object:
        if isinstance(v, str):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @field_validator("llm_models", mode="before")
    @classmethod
    def split_models(cls, v: object) -> object:
        if isinstance(v, str):
            v = [m.strip() for m in v.split(",") if m.strip()]
        return v

    @field_validator("llm_models")
    @classmethod
    def check_models(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("at least one model is required")
        for model_id in v:
            provider, _, name = model_id.partition(":")
            if not provider or (provider != "echo" and not name):
                raise ValueError(f"{model_id!r} is not a `provider:model` id")
        if len(set(v)) != len(v):
            raise ValueError("model ids must be unique")
        return v

    @field_validator("embedding_models", mode="before")
    @classmethod
    def split_embedding_models(cls, v: object) -> object:
        if isinstance(v, str):
            v = [m.strip() for m in v.split(",") if m.strip()]
        return v

    @field_validator("embedding_models")
    @classmethod
    def check_embedding_models(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("at least one embedding model is required")
        if len(set(v)) != len(v):
            raise ValueError("embedding model ids must be unique")
        return v

    @field_validator("knowledge_collections", mode="before")
    @classmethod
    def split_knowledge_collections(cls, v: object) -> object:
        if isinstance(v, str):
            return [name.strip() for name in v.split(",") if name.strip()]
        return v

    @field_validator("knowledge_collections")
    @classmethod
    def check_knowledge_collections(cls, v: list[str]) -> list[str]:
        if any(not name.strip() or "\x00" in name for name in v):
            raise ValueError("knowledge collections must be nonempty names without NUL characters")
        if len(set(v)) != len(v):
            raise ValueError("knowledge collections must be unique")
        return v

    @field_validator("oauth_redirect_base_url")
    @classmethod
    def strip_redirect_base_url(cls, value: str) -> str:
        return value.rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings()
