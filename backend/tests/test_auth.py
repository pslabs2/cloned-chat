import uuid

import anyio
from cryptography.fernet import Fernet
from pydantic import SecretStr

from app.auth import _store_github_credential
from app.config import Settings


class _CaptureSession:
    def __init__(self) -> None:
        self.added = []

    def add(self, value) -> None:
        self.added.append(value)

    async def get(self, _model, _key):
        return self.added[0] if self.added else None


def test_github_oauth_tokens_are_encrypted_before_persistence() -> None:
    key = Fernet.generate_key()
    session = _CaptureSession()
    settings = Settings(github_token_encryption_key=SecretStr(key.decode()))
    user_id = uuid.uuid4()

    async def store(payload):
        await _store_github_credential(session, user_id, payload, settings)

    anyio.run(
        store, {"access_token": "github-access-token", "refresh_token": "github-refresh-token"}
    )
    credential = session.added[0]
    cipher = Fernet(key)
    assert credential.access_token != "github-access-token"
    assert credential.refresh_token != "github-refresh-token"
    assert cipher.decrypt(credential.access_token.encode()) == b"github-access-token"
    assert cipher.decrypt(credential.refresh_token.encode()) == b"github-refresh-token"

    anyio.run(store, {"access_token": "replacement-token"})
    assert len(session.added) == 1
    assert cipher.decrypt(credential.access_token.encode()) == b"replacement-token"
    assert credential.refresh_token is None
