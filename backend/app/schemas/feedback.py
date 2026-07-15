"""Feedback and unsafe-output reporting schemas."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel


class FeedbackTarget(str, Enum):
    MESSAGE = "message"
    ACTION = "action"
    LISTING = "listing"
    RESULT = "result"
    GENERAL = "general"


class FeedbackSubmission(BaseModel):
    target: FeedbackTarget = FeedbackTarget.GENERAL
    target_id: str | None = None
    rating: int | None = None  # -1 | +1 style, or 1..5
    text: str | None = None


class UnsafeOutputReport(BaseModel):
    message_id: str
    reason: str
    detail: str | None = None
