"""Mounts all v1 routers under /api/v1."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    actions,
    assessments,
    communities,
    conversations,
    feedback,
    peers,
    sessions,
    sync_check,
    users,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(sessions.router)
api_router.include_router(users.router)
api_router.include_router(assessments.router)
api_router.include_router(conversations.router)
api_router.include_router(actions.router)
api_router.include_router(communities.router)
api_router.include_router(sync_check.router)
api_router.include_router(peers.router)
api_router.include_router(feedback.router)
