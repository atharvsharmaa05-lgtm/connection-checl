"""FastAPI application factory (ARCHITECTURE.md §1/§16 MVP).

One FastAPI app (modular monolith). CORS is open in dev for the static frontend; lock it down
in production. The DB is created and seeded on startup for the SQLite dev path — production
uses Alembic migrations and a managed Postgres, not create_all.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse

from app.ai.gateway import LLMGateway
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.database.base import init_db

logging.basicConfig(level=logging.INFO)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    from app.community.seed import seed_communities, seed_peers

    seed_communities()
    seed_peers()
    app.state.llm_provider = LLMGateway(settings).provider_name
    logging.getLogger("cc").info(
        "Closer backend up (env=%s, llm=%s)", settings.environment,
        app.state.llm_provider,
    )
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Closer API",
        version="0.1.0",
        description="Supportive social-connection coach. Not therapy, not a crisis service.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if settings.debug else [],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)

    @app.get("/health", tags=["meta"])
    def health() -> dict[str, str]:
        # llm_provider tells you at a glance whether real AI is on ("groq") or the safe
        # canned fallback ("scripted", i.e. no GROQ_API_KEY set yet).
        return {
            "status": "ok",
            "environment": settings.environment,
            "llm_provider": getattr(app.state, "llm_provider", "unknown"),
        }

    # Serve the existing single-file frontend from the API so the whole app is same-origin.
    # It is a single self-contained file (CDN scripts aside), so we serve just that file.
    frontend_file = Path(__file__).resolve().parents[2] / "index.html"

    @app.get("/app", include_in_schema=False)
    def frontend() -> FileResponse:
        return FileResponse(frontend_file)

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        # Land people on the actual app; /docs is still available for the raw API.
        return RedirectResponse(url="/app")

    return app


app = create_app()
