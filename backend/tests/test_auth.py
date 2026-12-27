import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import anyio
import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException, Request
from pydantic import SecretStr

from app import auth
from app.auth import _store_github_credential, get_github_access_token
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


def test_nonrefreshable_expired_credential_is_removed() -> None:
    key = Fernet.generate_key()
    cipher = Fernet(key)
    user_id = uuid.uuid4()
    settings = Settings(github_token_encryption_key=SecretStr(key.decode()))
    credential = type(
        "Credential",
        (),
        {
            "access_token": cipher.encrypt(b"token").decode(),
            "refresh_token": None,
            "expires_at": datetime.now(UTC) - timedelta(seconds=1),
        },
    )()
    session = AsyncMock()
    session.get.return_value = credential

    async def run():
        return await get_github_access_token(session, user_id, settings)

    assert anyio.run(run) is None
    session.delete.assert_awaited_once_with(credential)
    session.commit.assert_awaited_once()


def test_nonrefreshable_unexpired_credential_is_reused() -> None:
    key = Fernet.generate_key()
    settings = Settings(github_token_encryption_key=SecretStr(key.decode()))
    credential = type(
        "Credential",
        (),
        {
            "access_token": Fernet(key).encrypt(b"token").decode(),
            "refresh_token": None,
            "expires_at": datetime.now(UTC) + timedelta(seconds=30),
        },
    )()
    session = AsyncMock()
    session.get.return_value = credential

    async def run():
        return await get_github_access_token(session, uuid.uuid4(), settings)

    assert anyio.run(run) == "token"
    session.delete.assert_not_awaited()


def test_disabled_account_access_rejects_sessions_and_new_login(monkeypatch) -> None:
    settings = Settings(auth_account_access_enabled=False)
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    request = Request(
        {"type": "http", "headers": [(b"cookie", b"cloned_chat_session=session-token")]}
    )

    async def run():
        with pytest.raises(HTTPException) as current:
            await auth.get_optional_user(request)
        assert current.value.status_code == 503
        with pytest.raises(HTTPException) as login:
            await auth._start_flow("github", "login", None, AsyncMock(), settings)
        assert login.value.status_code == 503

    anyio.run(run)
