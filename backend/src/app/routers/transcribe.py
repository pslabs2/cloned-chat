"""Live voice input: relays browser microphone audio to a speaches realtime transcription session.

Browser protocol on ``WS /api/transcribe``:

- Client sends binary frames of 16-bit little-endian mono PCM at 24 kHz, then ``{"type": "stop"}``.
- Server sends ``{"type": "ready"}`` once audio can be streamed, ``{"type": "speech_started"}``,
  and ``{"type": "transcript", "text": "..."}`` after each spoken phrase.
- After a stop, the server closes with 1000 once the last phrase is transcribed. Errors close
  with one of the ``CloseCode`` values.
"""

import asyncio
import base64
import contextlib
import json
import logging
from dataclasses import dataclass
from enum import IntEnum
from typing import Annotated, Any
from urllib.parse import urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import WebSocketException

from ..config import Settings, get_settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["speech"])

SAMPLE_RATE = 24_000
BYTES_PER_SECOND = SAMPLE_RATE * 2
MAX_CHUNK_BYTES = BYTES_PER_SECOND
# speaches ends a phrase only once its latest 3 s of audio are silent, so stopping sends 3.5 s.
FLUSH_SILENCE = bytes(BYTES_PER_SECOND * 7 // 2)
# Sent after the stop's silence. speaches handles client events in order, so its reply
# (session.updated) follows every speech event for the audio before it.
FLUSH_MARKER = json.dumps({"type": "session.update", "session": {}})
# Upper bound on finishing after a stop; exceeding it is a failure.
FLUSH_TIMEOUT_SECONDS = 30.0


class CloseCode(IntEnum):
    INVALID_AUDIO = 4400
    FAILED = 4502
    NOT_CONFIGURED = 4503


class UpstreamError(Exception):
    """The transcription server failed or ended the session."""


class ClientGone(Exception):
    """The browser disconnected."""


class InvalidAudio(Exception):
    """The browser sent audio in an unexpected format."""


@dataclass
class SessionState:
    in_speech: bool = False
    # Phrases that ended (speech_stopped) whose transcript hasn't arrived yet. Counted from
    # speech_stopped because speaches sends input_audio_buffer.committed later.
    pending: int = 0
    stopped: bool = False
    # speaches acknowledged the flush marker, so all speech events have been received.
    flushed: bool = False

    def finished(self) -> bool:
        return self.flushed and not self.in_speech and not self.pending


def upstream_url(settings: Settings) -> str:
    parts = urlsplit(settings.stt_url)
    scheme = "wss" if parts.scheme == "https" else "ws"
    query = {"model": settings.stt_model, "intent": "transcription"}
    if settings.stt_language:
        query["language"] = settings.stt_language
    path = parts.path.rstrip("/") + "/v1/realtime"
    return urlunsplit((scheme, parts.netloc, path, urlencode(query), ""))


def append_event(audio: bytes) -> str:
    return json.dumps(
        {"type": "input_audio_buffer.append", "audio": base64.b64encode(audio).decode()}
    )


def is_stop(text: str) -> bool:
    try:
        message = json.loads(text)
    except ValueError:
        return False
    return isinstance(message, dict) and message.get("type") == "stop"


async def forward_audio(ws: WebSocket, upstream: ClientConnection, state: SessionState) -> None:
    """Streams browser audio to speaches until the browser asks to stop."""
    while True:
        message = await ws.receive()
        if message["type"] == "websocket.disconnect":
            raise ClientGone
        if (audio := message.get("bytes")) is not None:
            if not audio or len(audio) > MAX_CHUNK_BYTES or len(audio) % 2:
                raise InvalidAudio
            await upstream.send(append_event(audio))
        elif is_stop(message.get("text") or ""):
            state.stopped = True
            await upstream.send(append_event(FLUSH_SILENCE))
            await upstream.send(FLUSH_MARKER)
            return


async def forward_events(ws: WebSocket, upstream: ClientConnection, state: SessionState) -> None:
    """Sends speaches results to the browser until every phrase is transcribed after a stop."""
    while not state.finished():
        event: dict[str, Any] = json.loads(await upstream.recv())
        match event.get("type"):
            case "input_audio_buffer.speech_started":
                state.in_speech = True
                await ws.send_json({"type": "speech_started"})
            case "input_audio_buffer.speech_stopped":
                state.in_speech = False
                state.pending += 1
            case "session.updated" if state.stopped:
                state.flushed = True
            case "conversation.item.input_audio_transcription.completed":
                state.pending = max(state.pending - 1, 0)
                if text := str(event.get("transcript") or "").strip():
                    await ws.send_json({"type": "transcript", "text": text})
            case "error" | "conversation.item.input_audio_transcription.failed":
                logger.error("Transcription server error: %s", event.get("error"))
                raise UpstreamError


async def relay(ws: WebSocket, settings: Settings) -> None:
    headers = {}
    if settings.stt_api_key:
        headers["Authorization"] = f"Bearer {settings.stt_api_key.get_secret_value()}"
    async with connect(
        upstream_url(settings), additional_headers=headers, open_timeout=10, max_size=2**20
    ) as upstream:
        created = json.loads(await asyncio.wait_for(upstream.recv(), timeout=10))
        if created.get("type") != "session.created":
            raise UpstreamError
        await ws.send_json({"type": "ready"})

        state = SessionState()
        audio = asyncio.create_task(forward_audio(ws, upstream, state))
        events = asyncio.create_task(forward_events(ws, upstream, state))
        try:
            await asyncio.wait({audio, events}, return_when=asyncio.FIRST_COMPLETED)
            if not audio.done():
                # Events only end on their own after a stop, so this is an upstream failure.
                events.result()
                raise UpstreamError
            audio.result()
            async with asyncio.timeout(FLUSH_TIMEOUT_SECONDS):
                await events
        finally:
            audio.cancel()
            events.cancel()
            await asyncio.gather(audio, events, return_exceptions=True)


def is_trusted_origin(origin: str | None, settings: Settings) -> bool:
    """CORS doesn't apply to WebSockets, so cross-site browser connections are rejected here.

    Browsers always send Origin on WebSocket handshakes; a missing one is a non-browser client,
    which can't act on behalf of a visitor. Origins are matched against CORS_ORIGINS rather than
    the Host header, which DNS rebinding could make match.
    """
    if origin is None:
        return True
    allowed = {o.rstrip("/").lower() for o in settings.cors_origins}
    return "*" in allowed or origin.lower() in allowed


async def close(ws: WebSocket, code: int = 1000, reason: str = "") -> None:
    # The browser may already be gone.
    with contextlib.suppress(RuntimeError, OSError, WebSocketDisconnect):
        await ws.close(code, reason)


@router.websocket("/transcribe")
async def transcribe(ws: WebSocket, settings: Annotated[Settings, Depends(get_settings)]) -> None:
    if not is_trusted_origin(ws.headers.get("origin"), settings):
        # Closing before accepting rejects the handshake with 403.
        await ws.close(code=1008)
        return
    # Accept before rejecting so the browser receives the close code.
    await ws.accept()
    if not settings.stt_url:
        await close(ws, CloseCode.NOT_CONFIGURED, "Speech-to-text is not configured")
        return
    try:
        await relay(ws, settings)
        await close(ws)
    except (ClientGone, WebSocketDisconnect):
        pass
    except InvalidAudio:
        await close(ws, CloseCode.INVALID_AUDIO, "Invalid audio")
    except (UpstreamError, TimeoutError, WebSocketException, OSError, ValueError):
        logger.exception("Transcription session failed")
        await close(ws, CloseCode.FAILED, "Transcription failed")
