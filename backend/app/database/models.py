"""SQLAlchemy models — the conceptual entities of ARCHITECTURE.md §12.

Grouped by data class in comments. Table names are prefixed by their store
(pii_, conv_, safety_, analytics_, training_) to make the segregation visible; in production
these map to separate schemas / databases with independent keys and retention.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


def _uuid() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


# =========================================================================================
# PII STORE  (encrypted at rest, strict access, erasure root)
# =========================================================================================


class AnonymousSession(Base):
    __tablename__ = "pii_anonymous_session"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("pii_user.id"), nullable=True)
    age_band: Mapped[str] = mapped_column(String(16), default="unknown")
    country: Mapped[str | None] = mapped_column(String(8), nullable=True)
    language: Mapped[str] = mapped_column(String(8), default="en")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    consents: Mapped[list["ConsentRecord"]] = relationship(back_populates="session")


class User(Base):
    __tablename__ = "pii_user"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    age_band: Mapped[str] = mapped_column(String(16), default="unknown")
    country: Mapped[str | None] = mapped_column(String(8), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ConsentRecord(Base):
    """Append-only. Revocation writes a new row; history is preserved."""

    __tablename__ = "pii_consent_record"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(ForeignKey("pii_anonymous_session.id"))
    consent_type: Mapped[str] = mapped_column(String(32))
    granted: Mapped[bool] = mapped_column(Boolean)
    policy_version: Mapped[str] = mapped_column(String(16), default="v1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    session: Mapped[AnonymousSession] = relationship(back_populates="consents")


# =========================================================================================
# ASSESSMENT  (result is immutable; sensitive but not free-text conversation)
# =========================================================================================


class Assessment(Base):
    __tablename__ = "assessment"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(String(32), index=True)
    questionnaire_version: Mapped[str] = mapped_column(String(32))
    scoring_config_hash: Mapped[str] = mapped_column(String(64))
    answers: Mapped[list] = mapped_column(JSON)  # [{item_id, value}]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    result: Mapped["AssessmentResultRow"] = relationship(back_populates="assessment")


class AssessmentResultRow(Base):
    """Immutable once written (ARCHITECTURE.md §4/§12)."""

    __tablename__ = "assessment_result"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    assessment_id: Mapped[str] = mapped_column(ForeignKey("assessment.id"))
    total_score: Mapped[int] = mapped_column(Integer)
    tier: Mapped[str] = mapped_column(String(16))
    themes: Mapped[list] = mapped_column(JSON)
    recommended_action_id: Mapped[str] = mapped_column(String(64))
    show_support_resources: Mapped[bool] = mapped_column(Boolean, default=False)
    narrative: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    assessment: Mapped[Assessment] = relationship(back_populates="result")


# =========================================================================================
# SENSITIVE CONVERSATION STORE  (encrypted; short retention; opt-in-only into training)
# =========================================================================================


class ConversationSession(Base):
    __tablename__ = "conv_session"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(String(32), index=True)
    purpose: Mapped[str] = mapped_column(String(16), default="support")
    modes_used: Mapped[list] = mapped_column(JSON, default=list)
    message_count: Mapped[int] = mapped_column(Integer, default=0)
    max_risk_level: Mapped[str] = mapped_column(String(4), default="R0")
    heightened: Mapped[bool] = mapped_column(Boolean, default=False)
    model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    messages: Mapped[list["ConversationMessage"]] = relationship(back_populates="session")


class ConversationMessage(Base):
    __tablename__ = "conv_message"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conv_session.id"))
    role: Mapped[str] = mapped_column(String(16))  # user | assistant
    content: Mapped[str] = mapped_column(Text)  # redacted before storage
    mode: Mapped[str | None] = mapped_column(String(32), nullable=True)
    risk_level: Mapped[str] = mapped_column(String(4), default="R0")
    safety_verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    structured_meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    adapter_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    session: Mapped[ConversationSession] = relationship(back_populates="messages")


# =========================================================================================
# SAFETY LOGS  (most restricted; access itself audited; fixed retention then hard delete)
# =========================================================================================


class SafetyEvent(Base):
    __tablename__ = "safety_event"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(String(32), index=True)  # pseudonymised in prod
    conversation_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    message_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    risk_level: Mapped[str] = mapped_column(String(4))
    stage: Mapped[str] = mapped_column(String(16))  # pre | post
    detectors: Mapped[list] = mapped_column(JSON)  # [{name, score}]
    action_taken: Mapped[str] = mapped_column(String(16))
    redacted_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)  # minimal
    human_review_status: Mapped[str] = mapped_column(String(16), default="none")
    policy_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


# =========================================================================================
# ACTIONS / COMMUNITY / SYNC / FEEDBACK
# =========================================================================================


class ActionRecommendationRow(Base):
    __tablename__ = "action_recommendation"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(String(32), index=True)
    action_id: Mapped[str] = mapped_column(String(64))  # catalogue ID
    source: Mapped[str] = mapped_column(String(16))  # assessment | conversation | check_in
    status: Mapped[str] = mapped_column(String(16), default="suggested")
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class CommunityActivity(Base):
    """Curated, verified listings. Seeded at startup from a fixture in dev."""

    __tablename__ = "community_activity"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    cost: Mapped[str] = mapped_column(String(32), default="free")
    age_policy: Mapped[str] = mapped_column(String(32), default="all_ages")
    accessibility: Mapped[list] = mapped_column(JSON, default=list)
    group_size: Mapped[str] = mapped_column(String(16), default="any")
    schedule: Mapped[str] = mapped_column(String(255), default="")
    provenance: Mapped[str] = mapped_column(String(64), default="seed")
    verified: Mapped[bool] = mapped_column(Boolean, default=True)
    last_verified: Mapped[str] = mapped_column(String(32), default="")
    blocked: Mapped[bool] = mapped_column(Boolean, default=False)


class SyncCheckResultRow(Base):
    __tablename__ = "sync_check_result"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(String(32), index=True)
    exercise_type: Mapped[str] = mapped_column(String(16))
    score: Mapped[float] = mapped_column(Float)
    quality_ok: Mapped[bool] = mapped_column(Boolean, default=True)
    badge_awarded: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class UserFeedbackRow(Base):
    __tablename__ = "user_feedback"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(String(32), index=True)
    target: Mapped[str] = mapped_column(String(16))
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    unsafe_report: Mapped[bool] = mapped_column(Boolean, default=False)
    review_status: Mapped[str] = mapped_column(String(16), default="none")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


# =========================================================================================
# VERSION REGISTRIES (mirrors of the model / prompt / KB registries)
# =========================================================================================


class ModelVersionRow(Base):
    __tablename__ = "model_version"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    base_model: Mapped[str] = mapped_column(String(128))
    stage: Mapped[str] = mapped_column(String(16), default="candidate")
    eval_report_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    deployed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# =========================================================================================
# PEER PRESENCE  ("see each other on the map" — opt-in, 18+ only, APPROXIMATE location)
# Location is stored already-jittered; the exact position is never persisted (§ privacy).
# =========================================================================================


class PeerPresence(Base):
    __tablename__ = "peer_presence"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(String(32), index=True)
    handle: Mapped[str] = mapped_column(String(40))
    age_band: Mapped[str] = mapped_column(String(16), default="unknown")
    interests: Mapped[list] = mapped_column(JSON, default=list)
    comfort_level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # ALREADY jittered/rounded — never the true coordinates.
    approx_lat: Mapped[float] = mapped_column(Float)
    approx_lon: Mapped[float] = mapped_column(Float)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PeerWave(Base):
    __tablename__ = "peer_wave"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    from_session: Mapped[str] = mapped_column(String(32), index=True)
    to_session: Mapped[str] = mapped_column(String(32), index=True)
    from_handle: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|accepted|declined
    match_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class PeerMessage(Base):
    __tablename__ = "peer_message"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    match_id: Mapped[str] = mapped_column(String(32), index=True)
    from_session: Mapped[str] = mapped_column(String(32))
    content: Mapped[str] = mapped_column(Text)  # redacted before storage
    risk_level: Mapped[str] = mapped_column(String(4), default="R0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
