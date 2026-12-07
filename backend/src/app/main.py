from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .mcp import get_mcp_servers
from .routers import chat, transcribe


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await get_mcp_servers().discover()  # discover MCP tools up front; failures only log
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health", tags=["meta"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/version", tags=["meta"])
    async def get_version() -> dict[str, str]:
        return {"version": version("backend"), "commit": settings.git_sha}

    app.include_router(chat.router)
    app.include_router(transcribe.router)
    return app


app = create_app()
