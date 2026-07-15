"""Application orchestrator (ARCHITECTURE.md §3.3).

Owns the user-state machine and consent enforcement, and builds the per-turn
``ConversationContext`` from persisted state (latest assessment tier/themes, conversation
history, sticky mode, message budget). This is the only place that stitches feature state
together; feature engines stay unaware of each other.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.conversation.orchestrator import ConversationContext
from app.core.config import get_settings
from app.core.policy import (
    AgeBand,
    ConsentType,
    PolicyPack,
    policy_for,
    resolve_age_band,
)
from app.database.models import (
    AnonymousSession,
    AssessmentResultRow,
    Assessment,
    ConsentRecord,
    ConversationMessage,
    ConversationSession,
)
from app.schemas.enums import ConversationMode

settings = get_settings()


def policy_for_session(session: AnonymousSession) -> PolicyPack:
    band = resolve_age_band(session.age_band, treat_unknown_as_minor=settings.treat_unknown_age_as_minor)
    return policy_for(band, treat_unknown_as_minor=settings.treat_unknown_age_as_minor)


def has_consent(db: Session, session_id: str, consent_type: ConsentType) -> bool:
    """Latest consent record for a type wins (records are append-only)."""
    row = db.execute(
        select(ConsentRecord)
        .where(ConsentRecord.session_id == session_id, ConsentRecord.consent_type == consent_type.value)
        .order_by(ConsentRecord.created_at.desc())
    ).scalars().first()
    return bool(row and row.granted)


def latest_assessment(db: Session, session_id: str) -> AssessmentResultRow | None:
    return db.execute(
        select(AssessmentResultRow)
        .join(Assessment, Assessment.id == AssessmentResultRow.assessment_id)
        .where(Assessment.session_id == session_id)
        .order_by(AssessmentResultRow.created_at.desc())
    ).scalars().first()


def build_conversation_context(
    db: Session,
    session: AnonymousSession,
    conv: ConversationSession,
    *,
    explicit_mode: ConversationMode | None = None,
    sticky_mode: ConversationMode | None = None,
    history_limit: int = 8,
) -> ConversationContext:
    policy = policy_for_session(session)

    result = latest_assessment(db, session.id)
    tier = result.tier if result else None
    themes = [t["theme"] for t in (result.themes or []) if t.get("triggered")] if result else []

    msgs = db.execute(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conv.id)
        .order_by(ConversationMessage.created_at.desc())
        .limit(history_limit)
    ).scalars().all()
    history = [
        {"role": m.role, "content": m.content}
        for m in reversed(msgs)
    ]

    return ConversationContext(
        age_band=session.age_band,
        policy=policy,
        country=session.country,
        tier=tier,
        themes=themes,
        history=history,
        sticky_mode=sticky_mode,
        explicit_mode=explicit_mode,
        message_count=conv.message_count,
    )
