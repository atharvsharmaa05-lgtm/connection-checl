"""Feedback and unsafe-output reporting endpoints (REST).

Unsafe-output reports go to a priority review queue (here: a flagged feedback row with
``review_status='pending'`` and ``unsafe_report=True``).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.database.base import get_db
from app.database.models import AnonymousSession, UserFeedbackRow
from app.schemas.feedback import FeedbackSubmission, UnsafeOutputReport

router = APIRouter(tags=["feedback"])


@router.post("/feedback", status_code=201)
def submit_feedback(
    body: FeedbackSubmission,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    db.add(
        UserFeedbackRow(
            session_id=session.id,
            target=body.target.value,
            target_id=body.target_id,
            rating=body.rating,
            text=body.text,
        )
    )
    db.commit()
    return {"status": "received"}


@router.post("/reports/unsafe-output", status_code=201)
def report_unsafe_output(
    body: UnsafeOutputReport,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    db.add(
        UserFeedbackRow(
            session_id=session.id,
            target="message",
            target_id=body.message_id,
            text=f"{body.reason}: {body.detail or ''}",
            unsafe_report=True,
            review_status="pending",  # priority queue
        )
    )
    db.commit()
    return {"status": "received", "note": "Thank you — this goes to our review team."}
