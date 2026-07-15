"""Data-rights endpoints (REST).

``DELETE /users/me`` runs the erasure cascade across the segregated stores keyed from the
session root (ARCHITECTURE.md §12). In production this is a Celery fan-out returning a job id;
here it runs inline and is fully synchronous. Minimal safety-audit records are retained per
the documented legal basis.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.database.base import get_db
from app.database.models import (
    ActionRecommendationRow,
    AnonymousSession,
    Assessment,
    AssessmentResultRow,
    ConsentRecord,
    ConversationMessage,
    ConversationSession,
    PeerMessage,
    PeerPresence,
    PeerWave,
    SafetyEvent,
    SyncCheckResultRow,
    UserFeedbackRow,
)
from app.schemas.common import Message

router = APIRouter(tags=["users"])


@router.delete("/users/me", response_model=Message)
def delete_my_data(
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> Message:
    sid = session.id

    # Conversations + messages (sensitive store).
    conv_ids = [c.id for c in db.query(ConversationSession).filter_by(session_id=sid).all()]
    if conv_ids:
        db.query(ConversationMessage).filter(
            ConversationMessage.conversation_id.in_(conv_ids)
        ).delete(synchronize_session=False)
        db.query(ConversationSession).filter_by(session_id=sid).delete(synchronize_session=False)

    # Assessments + results.
    assess_ids = [a.id for a in db.query(Assessment).filter_by(session_id=sid).all()]
    if assess_ids:
        db.query(AssessmentResultRow).filter(
            AssessmentResultRow.assessment_id.in_(assess_ids)
        ).delete(synchronize_session=False)
        db.query(Assessment).filter_by(session_id=sid).delete(synchronize_session=False)

    # Actions, sync results, feedback.
    db.query(ActionRecommendationRow).filter_by(session_id=sid).delete(synchronize_session=False)
    db.query(SyncCheckResultRow).filter_by(session_id=sid).delete(synchronize_session=False)
    db.query(UserFeedbackRow).filter_by(session_id=sid).delete(synchronize_session=False)

    # Peer presence, waves, and peer chat messages.
    match_ids = [
        w.match_id
        for w in db.query(PeerWave).filter(
            (PeerWave.from_session == sid) | (PeerWave.to_session == sid)
        ).all()
        if w.match_id
    ]
    if match_ids:
        db.query(PeerMessage).filter(PeerMessage.match_id.in_(match_ids)).delete(
            synchronize_session=False
        )
    db.query(PeerWave).filter(
        (PeerWave.from_session == sid) | (PeerWave.to_session == sid)
    ).delete(synchronize_session=False)
    db.query(PeerPresence).filter_by(session_id=sid).delete(synchronize_session=False)

    # Consent records + the session (PII root).
    db.query(ConsentRecord).filter_by(session_id=sid).delete(synchronize_session=False)

    # Safety events: retain minimal audit records (documented legal basis) but pseudonymise
    # the link so they can't be traced back to a deleted subject.
    for ev in db.query(SafetyEvent).filter_by(session_id=sid).all():
        ev.session_id = "deleted"
        ev.redacted_excerpt = None

    db.query(AnonymousSession).filter_by(id=sid).delete(synchronize_session=False)
    db.commit()
    return Message(detail="All personal data for this session has been deleted.")
