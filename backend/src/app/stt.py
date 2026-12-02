"""Speech-to-text through an OpenAI-compatible server, e.g. the shared speaches (Whisper)."""

from functools import lru_cache

import httpx

from .config import get_settings


class Transcriber:
    def __init__(self, base_url: str, model: str, client: httpx.AsyncClient) -> None:
        self.url = base_url.rstrip("/") + "/v1/audio/transcriptions"
        self.model = model
        self.client = client

    async def transcribe(self, audio: bytes, filename: str, content_type: str) -> str:
        res = await self.client.post(
            self.url,
            files={"file": (filename, audio, content_type)},
            data={"model": self.model, "response_format": "json"},
        )
        res.raise_for_status()
        return res.json()["text"].strip()


@lru_cache
def get_transcriber() -> Transcriber | None:
    settings = get_settings()
    if not settings.stt_url:
        return None
    client = httpx.AsyncClient(timeout=settings.stt_timeout)
    return Transcriber(settings.stt_url, settings.stt_model, client)
