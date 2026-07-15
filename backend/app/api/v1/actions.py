"""Offline-action endpoints (REST)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.actions import engine as action_engine
from app.api.deps import get_session
from app.database.base import get_db
from app.database.models import ActionRecommendationRow, AnonymousSession
from app.orchestrator import app_orchestrator
from app.schemas.action import ActionStatusUpdate, OfflineAction
from app.schemas.enums import AssessmentTier

router = APIRouter(tags=["actions"])


@router.get("/actions/recommendations", response_model=list[OfflineAction])
def get_recommendations(
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> list[OfflineAction]:
    policy = app_orchestrator.policy_for_session(session)
    result = app_orchestrator.latest_assessment(db, session.id)
    tier = AssessmentTier(result.tier) if result else None
    themes = [t["theme"] for t in (result.themes or []) if t.get("triggered")] if result else []

    actions = action_engine.recommend(tier=tier, themes=themes, is_minor=policy.is_minor)
    # Record what we suggested (feeds personalisation + north-star metrics).
    for a in actions:
        db.add(
            ActionRecommendationRow(
                session_id=session.id, action_id=a.action_id, source="assessment"
            )
        )
    db.commit()
    return [
        OfflineAction(
            action_id=a.action_id,
            title=a.title,
            reframe=a.reframe,
            action=a.action,
            why_it_works=a.why_it_works,
            exposure_level=a.exposure_level,
            themes=list(a.themes),
        )
        for a in actions
    ]


@router.post("/actions/{action_id}/status", status_code=204)
def update_action_status(
    action_id: str,
    body: ActionStatusUpdate,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> None:
    row = (
        db.query(ActionRecommendationRow)
        .filter(
            ActionRecommendationRow.session_id == session.id,
            ActionRecommendationRow.action_id == action_id,
        )
        .order_by(ActionRecommendationRow.created_at.desc())
        .first()
    )
    if row is None:
        raise HTTPException(404, "no such recommendation for this session")
    row.status = body.status.value
    row.feedback = body.feedback
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
