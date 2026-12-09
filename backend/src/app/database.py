import asyncio
import logging
from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from .config import get_settings

logger = logging.getLogger(__name__)

_ENCODING_HINT = (
    "URL-encode special characters in the password, e.g. "
    "python -c 'import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=\"\"))' PW"
)


def get_database_url() -> URL:
    """Parse DATABASE_URL, failing with errors that never include the password."""
    raw = get_settings().database_url.get_secret_value()
    if not raw:
        raise RuntimeError("DATABASE_URL must be configured")
    try:
        url = make_url(raw)
    except (ArgumentError, ValueError):
        raise RuntimeError(f"DATABASE_URL could not be parsed. {_ENCODING_HINT}") from None
    # An unencoded '@', '/', '?' or '#' in the password shifts parts of it into the host or
    # database name; don't echo those parts back since they may contain the password.
    if not url.host or "@" in url.host or any(c in (url.database or "") for c in "@/"):
        raise RuntimeError(f"DATABASE_URL is malformed. {_ENCODING_HINT}")
    return url


async def connect_with_retry(engine: AsyncEngine, timeout: float) -> AsyncConnection:
    """Connect, retrying network errors (unresolvable host, refused) for up to `timeout`s."""
    url = engine.url
    target = f"{url.host}:{url.port or 5432}"
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    delay = 1.0
    while True:
        try:
            return await asyncio.wait_for(
                engine.connect(), timeout=max(0.0, deadline - loop.time())
            )
        except (OSError, asyncio.TimeoutError) as e:
            if loop.time() + delay > deadline:
                raise RuntimeError(
                    f"Could not connect to the database at {target} within {timeout:g}s: {e}. "
                    "Check that the DATABASE_URL host is correct and the database is running."
                ) from e
            logger.warning("Database at %s unavailable (%s); retrying in %gs", target, e, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 10.0)


@lru_cache
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    settings = get_settings()
    engine = create_async_engine(
        get_database_url(),
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_pre_ping=True,
    )
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with get_session_factory()() as session:
        yield session
