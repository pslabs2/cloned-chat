from collections.abc import AsyncIterator
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from ..config import Settings, get_settings
from ..schemas import Transcription

router = APIRouter(prefix="/api", tags=["speech"])


async def get_stt_client(
    settings: Annotated[Settings, Depends(get_settings)],
) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(timeout=settings.stt_timeout) as client:
        yield client


@router.post("/transcribe")
async def transcribe(
    file: Annotated[UploadFile, File()],
    settings: Annotated[Settings, Depends(get_settings)],
    client: Annotated[httpx.AsyncClient, Depends(get_stt_client)],
) -> Transcription:
    """Forwards recorded audio to the Whisper server and returns its transcript."""
    if not settings.stt_url:
        raise HTTPException(503, "Speech-to-text is not configured (set STT_URL).")

    audio = await file.read(settings.stt_max_bytes + 1)
    if len(audio) > settings.stt_max_bytes:
        raise HTTPException(413, "Recording is too large.")
    if not audio:
        raise HTTPException(422, "Recording is empty.")

    headers = {}
    if settings.stt_api_key:
        headers["Authorization"] = f"Bearer {settings.stt_api_key.get_secret_value()}"
    try:
        res = await client.post(
            f"{settings.stt_url.rstrip('/')}/v1/audio/transcriptions",
            headers=headers,
            files={
                "file": (
                    file.filename or "audio.webm",
                    audio,
                    file.content_type or "application/octet-stream",
                )
            },
            data={"model": settings.stt_model, "response_format": "json"},
        )
        res.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"Transcription failed: {exc.response.status_code}") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Transcription service is unavailable.") from exc

    try:
        payload = res.json()
    except ValueError as exc:
        raise HTTPException(502, "Transcription service returned an invalid response.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
        raise HTTPException(502, "Transcription service returned an invalid response.")
    return Transcription(text=payload["text"].strip())
