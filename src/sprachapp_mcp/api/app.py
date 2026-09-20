"""FastAPI application exposing local practice and stack stats."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from threading import Lock

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from sprachapp_mcp.api.routes.grammar import router as grammar_router
from sprachapp_mcp.api.routes.stats import router as stats_router
from sprachapp_mcp.config import get_settings
from sprachapp_mcp.db.schema import create_all, upgrade_head
from sprachapp_mcp.db.session import init_db

_initialized = False
_initialization_lock = Lock()


def _ensure_initialized() -> None:
    global _initialized
    if _initialized:
        return
    with _initialization_lock:
        if _initialized:
            return
        settings = get_settings()
        init_db(settings)
        try:
            upgrade_head(settings.database_url)
        except Exception:
            create_all(init_db(settings))
        _initialized = True


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    _ensure_initialized()
    yield


def create_app() -> FastAPI:
    """Build the FastAPI app with CORS, stats, and grammar catalog routes."""
    settings = get_settings()
    app = FastAPI(
        title="SprachApp Stats API",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.api_cors_origins,
        allow_credentials=True,
        allow_methods=["GET"],
        allow_headers=["*"],
    )
    app.include_router(stats_router)
    app.include_router(grammar_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()


def main() -> None:
    """Run the local stats HTTP API with uvicorn."""
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "sprachapp_mcp.api.app:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=False,
    )


if __name__ == "__main__":
    main()
