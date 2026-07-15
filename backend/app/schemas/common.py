"""Common response envelopes."""

from __future__ import annotations

from pydantic import BaseModel


class Message(BaseModel):
    detail: str


class JobRef(BaseModel):
    """Returned by endpoints that kick off a background (Celery) task."""

    job_id: str
    status: str = "accepted"
