"""Offline-action recommendation schemas."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel


class ActionStatus(str, Enum):
    SUGGESTED = "suggested"
    COMMITTED = "committed"
    COMPLETED = "completed"
    DECLINED = "declined"


class OfflineAction(BaseModel):
    action_id: str
    title: str
    reframe: str
    action: str
    why_it_works: str
    exposure_level: int  # 1 = lowest-pressure … 5 = highest; the graded-exposure ladder
    themes: list[str]
    # LLM-written explanation of why THIS action fits THIS user (over structured fields only).
    personalised_reason: str | None = None


class ActionStatusUpdate(BaseModel):
    status: ActionStatus
    feedback: str | None = None
