import asyncio

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import get_settings
from app.database import connect_with_retry, get_database_url

HOST = "db.example.internal"


@pytest.fixture
def database_url(monkeypatch):
    def set_url(url: str) -> None:
        monkeypatch.setenv("DATABASE_URL", url)
        get_settings.cache_clear()

    yield set_url
    get_settings.cache_clear()


def test_valid_url_with_encoded_password(database_url):
    database_url(f"postgresql+asyncpg://chat:p%40ss%2Fw%3Fd@{HOST}:5432/chat")
    url = get_database_url()
    assert (url.host, url.password, url.database) == (HOST, "p@ss/w?d", "chat")


@pytest.mark.parametrize("password", ["Zq9@Xk7/Wm3", "Zq9@Xk7", "Zq9?Xk7@Wm3/Rt5"])
def test_unencoded_password_is_rejected_without_leaking_it(database_url, password):
    database_url(f"postgresql+asyncpg://chat:{password}@{HOST}:5432/chat")
    with pytest.raises(RuntimeError, match="URL-encode") as exc:
        get_database_url()
    for part in ("Zq9", "Xk7", "Wm3", "Rt5"):
        assert part not in str(exc.value)


def test_missing_url(database_url):
    database_url("")
    with pytest.raises(RuntimeError, match="must be configured"):
        get_database_url()


def test_unresolvable_host_retries_then_names_host(caplog):
    engine = create_async_engine("postgresql+asyncpg://chat:secret@nonexistent.invalid:5432/chat")
    with pytest.raises(RuntimeError, match=r"nonexistent\.invalid:5432 within 1\.5s") as exc:
        asyncio.run(connect_with_retry(engine, 1.5))
    assert "secret" not in str(exc.value)
    assert "retrying" in caplog.text
