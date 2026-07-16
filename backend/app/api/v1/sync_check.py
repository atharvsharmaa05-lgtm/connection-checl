"""Sync Check endpoints.

REST to create/finalise a session; scoring runs on submitted LANDMARKS (or an accepted
client-computed score). Raw video is never uploaded. A production build streams landmarks over
a WebSocket for live feedback; the REST submit here is the authoritative scoring path.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.core.policy import ConsentType
from app.database.base import get_db
from app.database.models import AnonymousSession, SyncCheckResultRow
from app.orchestrator import app_orchestrator
from app.schemas.sync_check import (
    SyncCheckResult,
    SyncCheckSession,
    SyncCheckStartRequest,
    SyncCheckSubmission,
)
from app.sync_check import scoring
from app.sync_check.summary import summarize_movement

router = APIRouter(tags=["sync_check"])

# In-memory registry of active sync sessions (ephemeral by design; nothing durable).
_ACTIVE: dict[str, str] = {}


@router.post("/sync-check/sessions", response_model=SyncCheckSession, status_code=201)
def start_sync_session(
    body: SyncCheckStartRequest,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> SyncCheckSession:
    if not app_orchestrator.has_consent(db, session.id, ConsentType.CAMERA):
        raise HTTPException(403, "camera consent required for Sync Check")
    import uuid

    sync_id = uuid.uuid4().hex
    _ACTIVE[sync_id] = body.exercise_type
    return SyncCheckSession(
        sync_session_id=sync_id,
        exercise_type=body.exercise_type,
        target_fps=20,
        min_landmark_confidence=0.4,
        duration_seconds=60,
    )


@router.post("/sync-check/{sync_session_id}/complete", response_model=SyncCheckResult)
async def complete_sync_session(
    sync_session_id: str,
    body: SyncCheckSubmission,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> SyncCheckResult:
    exercise_type = _ACTIVE.pop(sync_session_id, "mirror")
    result = scoring.score_submission(exercise_type, body.frames, body.client_score)
    badge = scoring.badge_for(result)

    # Persist ONLY the score/badge metadata. Landmark buffers are discarded (never stored).
    db.add(
        SyncCheckResultRow(
            session_id=session.id,
            exercise_type=exercise_type,
            score=result.score,
            quality_ok=result.quality_ok,
            badge_awarded=badge is not None,
        )
    )
    db.commit()

    # Neutral, movement-only recap. Falls back to a deterministic template with no LLM.
    metrics = body.metrics.model_dump() if body.metrics else {}
    metrics.setdefault("people", 2 if exercise_type in ("mirror", "imitation") else 1)
    summary = await summarize_movement(metrics) if result.quality_ok else None

    return SyncCheckResult(
        sync_session_id=sync_session_id,
        score=result.score,
        quality_ok=result.quality_ok,
        quality_note=result.quality_note,
        badge_awarded=badge is not None,
        badge_name=badge,
        summary=summary,
    )
