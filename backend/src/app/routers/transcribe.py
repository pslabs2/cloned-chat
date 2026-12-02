from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, UploadFile

from ..stt import Transcriber, get_transcriber

router = APIRouter(prefix="/api", tags=["speech"])

MAX_AUDIO_BYTES = 25 * 1024 * 1024


@router.post("/transcribe")
async def transcribe(
    file: UploadFile, transcriber: Annotated[Transcriber | None, Depends(get_transcriber)]
) -> dict[str, str]:
    if transcriber is None:
        raise HTTPException(503, "Speech-to-text is not configured (set STT_URL)")
    audio = await file.read(MAX_AUDIO_BYTES + 1)
    if not audio:
        raise HTTPException(400, "Empty audio file")
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Audio file is too large (max 25 MB)")
    try:
        text = await transcriber.transcribe(
            audio, file.filename or "audio.webm", file.content_type or "application/octet-stream"
        )
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Transcription failed: {exc}") from exc
    return {"text": text}
