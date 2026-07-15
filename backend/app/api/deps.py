"""Shared FastAPI dependencies.

Auth here is deliberately minimal for the reference: the session token *is* the session id
(anonymous-first, matching the booth heritage). Production swaps this for signed JWTs issued
by the auth service — the dependency signature stays the same.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.database.base import get_db
from app.database.models import AnonymousSession


def get_session(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> AnonymousSession:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    session = db.get(AnonymousSession, token)
    if session is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid session")
    if session.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "session expired")
    return session
