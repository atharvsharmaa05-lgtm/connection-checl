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
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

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
    # Dev: allow everything. Prod: allow the configured frontend origin(s) so the Vercel site
    # can call this API cross-origin (auth is a Bearer token, so no cookies/credentials).
    if settings.debug:
        cors_origins, cors_regex = ["*"], None
    else:
        cors_origins = settings.cors_origins_list
        cors_regex = settings.cors_allow_origin_regex or None
        # No explicit origins configured → permissive. Safe here: auth is a Bearer token in the
        # response body (no cookies/ambient credentials), so cross-origin JS can't do anything a
        # plain curl couldn't. Set CC_CORS_ALLOW_ORIGINS to lock it to your frontend.
        if not cors_origins and not cors_regex:
            cors_origins = ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_origin_regex=cors_regex,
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

    # Serve the single-file frontend when it's present (local dev / all-in-one image). In the
    # split deploy (frontend on Vercel, API on Render) index.html isn't in the image, so these
    # degrade to a small JSON pointer instead of 500-ing.
    frontend_file = Path(__file__).resolve().parents[2] / "index.html"

    @app.get("/app", include_in_schema=False)
    def frontend():
        if frontend_file.exists():
            return FileResponse(frontend_file)
        return JSONResponse(
            {"detail": "Frontend is hosted separately.", "api_docs": "/docs", "health": "/health"}
        )

    @app.get("/", include_in_schema=False)
    def root():
        if frontend_file.exists():
            return RedirectResponse(url="/app")
        return JSONResponse(
            {"service": settings.app_name + " API", "status": "ok",
             "docs": "/docs", "health": "/health"}
        )

    return app


app = create_app()
