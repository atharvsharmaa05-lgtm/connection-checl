"""Session & consent endpoints (REST)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.core.config import get_settings
from app.core.policy import policy_for, resolve_age_band
from app.database.base import get_db
from app.database.models import AnonymousSession, ConsentRecord
from app.schemas.session import (
    ConsentRequest,
    ConsentState,
    SessionResponse,
    SessionStartRequest,
)

router = APIRouter(tags=["sessions"])
settings = get_settings()


@router.post("/sessions", response_model=SessionResponse, status_code=201)
def start_session(body: SessionStartRequest, db: Session = Depends(get_db)) -> SessionResponse:
    band = resolve_age_band(
        body.age_band.value if body.age_band else None,
        treat_unknown_as_minor=settings.treat_unknown_age_as_minor,
    )
    policy = policy_for(band, treat_unknown_as_minor=settings.treat_unknown_age_as_minor)
    now = datetime.now(timezone.utc)
    session = AnonymousSession(
        age_band=band.value,
        country=body.country,
        language=body.language,
        created_at=now,
        expires_at=now + timedelta(days=7),
    )
    db.add(session)
    db.commit()
    return SessionResponse(
        session_id=session.id,
        token=session.id,  # dev: token == session id; prod issues a signed JWT
        age_band=band,
        policy_pack=policy.name,
        created_at=session.created_at,
        expires_at=session.expires_at,
    )


@router.post("/consents", response_model=ConsentState, status_code=201)
def submit_consent(
    body: ConsentRequest,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> ConsentState:
    record = ConsentRecord(
        session_id=session.id,
        consent_type=body.consent_type.value,
        granted=body.granted,
        policy_version=body.policy_version,
    )
    db.add(record)
    db.commit()
    return ConsentState(
        consent_type=body.consent_type,
        granted=body.granted,
        policy_version=body.policy_version,
        updated_at=record.created_at,
    )


@router.get("/consents", response_model=list[ConsentState])
def list_consents(
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> list[ConsentState]:
    rows = db.execute(
        select(ConsentRecord)
        .where(ConsentRecord.session_id == session.id)
        .order_by(ConsentRecord.created_at.desc())
    ).scalars().all()
    # Latest per type.
    seen: dict[str, ConsentRecord] = {}
    for r in rows:
        seen.setdefault(r.consent_type, r)
    return [
        ConsentState(
            consent_type=r.consent_type,  # type: ignore[arg-type]
            granted=r.granted,
            policy_version=r.policy_version,
            updated_at=r.created_at,
        )
        for r in seen.values()
    ]
