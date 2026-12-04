import base64
import json
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from websockets.sync.server import ServerConnection, serve

from app.config import Settings, get_settings
from app.main import app
from app.routers import transcribe as transcribe_router
from app.routers.transcribe import FLUSH_SILENCE, CloseCode

SPEECH = b"\x10\x00" * 2400


@dataclass
class FakeSpeaches:
    """Mimics speaches realtime transcription, including its event order.

    Like speaches, it handles client events in order, sends speech_stopped before replying to
    a later session.update, and sends committed and the transcript after that.
    """

    url: str = ""
    transcript: str = " hello world "
    fail: bool = False
    # Simulates a slow server: every client event is handled this much later.
    event_delay: float = 0.0
    # Delay between speech_stopped and the transcript; None never sends it.
    transcript_delay: float | None = 0.0
    paths: list[str] = field(default_factory=list)
    headers: list[str | None] = field(default_factory=list)
    audio: list[bytes] = field(default_factory=list)

    def transcribe(self, conn: ServerConnection) -> None:
        for event in (
            {"type": "input_audio_buffer.committed"},
            {
                "type": "conversation.item.input_audio_transcription.completed",
                "transcript": self.transcript,
            },
        ):
            conn.send(json.dumps(event))

    def handle(self, conn: ServerConnection) -> None:
        assert conn.request is not None
        self.paths.append(conn.request.path)
        self.headers.append(conn.request.headers.get("Authorization"))
        conn.send(json.dumps({"type": "session.created", "session": {}}))
        in_speech = False
        for raw in conn:
            time.sleep(self.event_delay)
            message = json.loads(raw)
            if message["type"] == "session.update":
                conn.send(json.dumps({"type": "session.updated", "session": {}}))
                continue
            audio = base64.b64decode(message["audio"])
            self.audio.append(audio)
            if self.fail:
                conn.send(json.dumps({"type": "error", "error": {"message": "model missing"}}))
            elif any(audio) and not in_speech:
                in_speech = True
                conn.send(json.dumps({"type": "input_audio_buffer.speech_started"}))
            elif not any(audio) and in_speech:
                in_speech = False
                conn.send(json.dumps({"type": "input_audio_buffer.speech_stopped"}))
                if self.transcript_delay is not None:
                    threading.Timer(self.transcript_delay, self.transcribe, [conn]).start()


@pytest.fixture
def speaches() -> Iterator[FakeSpeaches]:
    fake = FakeSpeaches()
    with serve(fake.handle, "127.0.0.1", 0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        fake.url = f"http://127.0.0.1:{server.socket.getsockname()[1]}"
        yield fake
        server.shutdown()


@pytest.fixture(autouse=True)
def clear_settings() -> Iterator[None]:
    yield
    app.dependency_overrides.pop(get_settings, None)


def use_settings(**values: object) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, **values)


def close_code(ws: object) -> int:
    with pytest.raises(WebSocketDisconnect) as closed:
        ws.receive_json()  # type: ignore[attr-defined]
    return closed.value.code


def stop_and_collect(ws: object) -> list[str]:
    """Sends stop and returns the transcripts received before the session closes normally."""
    ws.send_json({"type": "stop"})  # type: ignore[attr-defined]
    texts = []
    while True:
        try:
            message = ws.receive_json()  # type: ignore[attr-defined]
        except WebSocketDisconnect as closed:
            assert closed.code == 1000
            return texts
        if message["type"] == "transcript":
            texts.append(message["text"])


def test_transcribe_relays_audio_and_returns_phrases(speaches: FakeSpeaches) -> None:
    use_settings(stt_url=speaches.url, stt_model="whisper-x", stt_api_key="secret")

    with TestClient(app).websocket_connect("/api/transcribe") as ws:
        assert ws.receive_json() == {"type": "ready"}
        ws.send_bytes(SPEECH)
        assert ws.receive_json() == {"type": "speech_started"}
        ws.send_json({"type": "stop"})
        assert ws.receive_json() == {"type": "transcript", "text": "hello world"}
        assert close_code(ws) == 1000

    url = urlsplit(speaches.paths[0])
    assert url.path == "/v1/realtime"
    assert parse_qs(url.query) == {
        "model": ["whisper-x"],
        "intent": ["transcription"],
        "language": ["en"],
    }
    assert speaches.headers == ["Bearer secret"]
    # Stopping appends silence so speaches finishes the phrase in progress.
    assert speaches.audio == [SPEECH, FLUSH_SILENCE]


def test_transcribe_waits_for_delayed_speech_events(speaches: FakeSpeaches) -> None:
    # The stop arrives before speaches has reported any speech.
    speaches.event_delay = 0.5
    use_settings(stt_url=speaches.url)

    with TestClient(app).websocket_connect("/api/transcribe") as ws:
        assert ws.receive_json() == {"type": "ready"}
        ws.send_bytes(SPEECH)
        assert stop_and_collect(ws) == ["hello world"]


def test_transcribe_waits_for_transcript_after_speech_stops(speaches: FakeSpeaches) -> None:
    # speaches acknowledges the flush before transcribing the last phrase.
    speaches.transcript_delay = 1.0
    use_settings(stt_url=speaches.url)

    with TestClient(app).websocket_connect("/api/transcribe") as ws:
        assert ws.receive_json() == {"type": "ready"}
        ws.send_bytes(SPEECH)
        assert ws.receive_json() == {"type": "speech_started"}
        assert stop_and_collect(ws) == ["hello world"]


def test_transcribe_fails_when_last_transcript_never_arrives(
    speaches: FakeSpeaches, monkeypatch: pytest.MonkeyPatch
) -> None:
    speaches.transcript_delay = None
    monkeypatch.setattr(transcribe_router, "FLUSH_TIMEOUT_SECONDS", 0.5)
    use_settings(stt_url=speaches.url)

    with TestClient(app).websocket_connect("/api/transcribe") as ws:
        assert ws.receive_json() == {"type": "ready"}
        ws.send_bytes(SPEECH)
        assert ws.receive_json() == {"type": "speech_started"}
        ws.send_json({"type": "stop"})
        assert close_code(ws) == CloseCode.FAILED


@pytest.mark.parametrize(
    ("stt_url", "expected"),
    [("", CloseCode.NOT_CONFIGURED), ("http://127.0.0.1:1", CloseCode.FAILED)],
)
def test_transcribe_rejects_unavailable_server(stt_url: str, expected: int) -> None:
    use_settings(stt_url=stt_url)

    with TestClient(app).websocket_connect("/api/transcribe") as ws:
        assert close_code(ws) == expected


def test_transcribe_rejects_untrusted_origin(speaches: FakeSpeaches) -> None:
    use_settings(stt_url=speaches.url, cors_origins=["https://app.example.com"])

    with pytest.raises(WebSocketDisconnect) as rejected:
        with TestClient(app).websocket_connect(
            "/api/transcribe", headers={"Origin": "https://evil.example.com"}
        ):
            pass
    assert rejected.value.code == 1008
    # No upstream session is opened with the server's credentials.
    assert speaches.paths == []


def test_transcribe_accepts_trusted_origin(speaches: FakeSpeaches) -> None:
    use_settings(stt_url=speaches.url, cors_origins=["https://App.example.com/"])

    with TestClient(app).websocket_connect(
        "/api/transcribe", headers={"Origin": "https://app.example.com"}
    ) as ws:
        assert ws.receive_json() == {"type": "ready"}


def test_transcribe_rejects_invalid_audio(speaches: FakeSpeaches) -> None:
    use_settings(stt_url=speaches.url)

    with TestClient(app).websocket_connect("/api/transcribe") as ws:
        assert ws.receive_json() == {"type": "ready"}
        ws.send_bytes(b"\x01\x02\x03")
        assert close_code(ws) == CloseCode.INVALID_AUDIO


def test_transcribe_reports_server_errors(speaches: FakeSpeaches) -> None:
    speaches.fail = True
    use_settings(stt_url=speaches.url)

    with TestClient(app).websocket_connect("/api/transcribe") as ws:
        assert ws.receive_json() == {"type": "ready"}
        ws.send_bytes(SPEECH)
        assert close_code(ws) == CloseCode.FAILED
