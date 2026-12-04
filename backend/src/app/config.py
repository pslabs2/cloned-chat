from functools import lru_cache
from typing import Annotated

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Chatbot API"
    # Commit the image was built from; set by the Dockerfile's GIT_SHA build arg.
    git_sha: str = "dev"
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    # LLM: "echo" (offline default), "openai", "anthropic", "google_genai", "ollama", ...
    llm_provider: str = "echo"
    llm_model: str = ""
    llm_base_url: str | None = None
    # Optional; providers otherwise read their own env var (OPENAI_API_KEY, ...).
    llm_api_key: SecretStr | None = None
    llm_temperature: float = 0.7
    # System prompt the agent prepends to every conversation; empty disables it.
    llm_system_prompt: str = "You are a very sarcastic but helpful assistant."

    # Speech-to-text: base URL of an OpenAI-compatible server (e.g. speaches/faster-whisper).
    # Empty disables POST /api/transcribe.
    stt_url: str = ""
    stt_model: str = "Systran/faster-distil-whisper-small.en"
    stt_api_key: SecretStr | None = None
    stt_timeout: float = 120.0
    stt_max_bytes: int = 25 * 1024 * 1024

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, v: object) -> object:
        if isinstance(v, str):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
