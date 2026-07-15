"""Conversation endpoints.

REST for lifecycle (create, role-play entry, end); WebSocket for the message stream. Role-play
requires an explicit scenario id — the explicitness is a safety property (never entered
implicitly). Every turn runs the full safety sandwich via the conversation orchestrator.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.conversation import scenarios
from app.conversation.orchestrator import ConversationOrchestrator, TurnOutcome
from app.database.base import SessionLocal, get_db
from app.database.models import (
    AnonymousSession,
    ConversationMessage,
    ConversationSession,
    SafetyEvent,
)
from app.orchestrator import app_orchestrator
from app.schemas.conversation import (
    AssistantTurn,
    ConversationResponse,
    ConversationStartRequest,
    CrisisResourceOut,
    RolePlayStartRequest,
    UserMessage,
)
from app.schemas.enums import ConversationMode

router = APIRouter(tags=["conversation"])
_orchestrator = ConversationOrchestrator()


@router.post("/conversations", response_model=ConversationResponse, status_code=201)
def start_conversation(
    body: ConversationStartRequest,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    conv = ConversationSession(session_id=session.id, purpose=body.purpose)
    db.add(conv)
    db.commit()
    return ConversationResponse(
        conversation_id=conv.id, purpose=conv.purpose, created_at=conv.started_at
    )


@router.post("/conversations/{conversation_id}/roleplay", response_model=ConversationResponse)
def start_roleplay(
    conversation_id: str,
    body: RolePlayStartRequest,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    conv = _get_conv(db, conversation_id, session.id)
    policy = app_orchestrator.policy_for_session(session)
    scenario = scenarios.get(body.scenario_id)
    if scenario is None:
        raise HTTPException(404, "unknown scenario")
    if policy.is_minor and not scenario.minor_safe:
        raise HTTPException(403, "scenario not available")
    # Mark sticky role-play by recording it in modes_used; subsequent turns read it back.
    modes = set(conv.modes_used or [])
    modes.add(ConversationMode.ROLEPLAY.value)
    conv.modes_used = list(modes)
    db.commit()
    return ConversationResponse(
        conversation_id=conv.id, purpose=conv.purpose, created_at=conv.started_at
    )


@router.post("/conversations/{conversation_id}/messages", response_model=AssistantTurn)
async def send_message(
    conversation_id: str,
    body: UserMessage,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> AssistantTurn:
    """REST message turn — the SSE/proxy fallback path when WebSockets are blocked, and the
    simplest way to exercise the full safety+conversation pipeline."""
    conv = _get_conv(db, conversation_id, session.id)
    sticky = (
        ConversationMode.ROLEPLAY
        if ConversationMode.ROLEPLAY.value in (conv.modes_used or [])
        else None
    )
    ctx = app_orchestrator.build_conversation_context(db, session, conv, sticky_mode=sticky)
    outcome = await _orchestrator.handle_turn(body.text, ctx)
    return _persist_and_build(db, session, conv, body.text, outcome)


@router.post("/conversations/{conversation_id}/end", status_code=204)
def end_conversation(
    conversation_id: str,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> None:
    conv = _get_conv(db, conversation_id, session.id)
    conv.ended_at = datetime.now(timezone.utc)
    db.commit()


@router.websocket("/conversations/{conversation_id}/stream")
async def conversation_stream(websocket: WebSocket, conversation_id: str, token: str) -> None:
    """Bidirectional chat. Client sends {"text": "..."}; server replies with a turn frame.

    Token is passed as a query param (WS can't carry an Authorization header from a browser).
    """
    await websocket.accept()
    db = SessionLocal()
    try:
        session = db.get(AnonymousSession, token)
        if session is None:
            await websocket.close(code=4401)
            return
        conv = db.get(ConversationSession, conversation_id)
        if conv is None or conv.session_id != session.id:
            await websocket.close(code=4404)
            return

        while True:
            payload = await websocket.receive_json()
            text = (payload or {}).get("text", "").strip()
            if not text:
                await websocket.send_json({"type": "error", "detail": "empty message"})
                continue

            sticky = (
                ConversationMode.ROLEPLAY
                if ConversationMode.ROLEPLAY.value in (conv.modes_used or [])
                else None
            )
            ctx = app_orchestrator.build_conversation_context(
                db, session, conv, sticky_mode=sticky
            )
            outcome = await _orchestrator.handle_turn(text, ctx)
            turn = _persist_and_build(db, session, conv, text, outcome)
            await websocket.send_json({"type": "turn", **turn.model_dump(mode="json")})
    except WebSocketDisconnect:
        pass
    finally:
        db.close()


# --------------------------------------------------------------------------- helpers -------


def _get_conv(db: Session, conversation_id: str, session_id: str) -> ConversationSession:
    conv = db.get(ConversationSession, conversation_id)
    if conv is None or conv.session_id != session_id:
        raise HTTPException(404, "conversation not found")
    return conv


def _persist_and_build(
    db: Session,
    session: AnonymousSession,
    conv: ConversationSession,
    user_text: str,
    outcome: TurnOutcome,
) -> AssistantTurn:
    # Store the redacted user text (never the raw PII-bearing original).
    user_msg = ConversationMessage(
        conversation_id=conv.id,
        role="user",
        content=outcome.pre.redacted_text,
        risk_level=outcome.pre.risk_level.value,
    )
    db.add(user_msg)
    db.flush()

    assistant_msg = ConversationMessage(
        conversation_id=conv.id,
        role="assistant",
        content=outcome.response_text,
        mode=outcome.mode.value,
        risk_level=outcome.risk_level.value,
        safety_verdict=outcome.verdict.value,
        structured_meta={
            "suggested_action_id": outcome.suggested_action_id,
            "escalated": outcome.escalated,
        },
    )
    db.add(assistant_msg)

    # Update session state.
    conv.message_count += 1
    modes = set(conv.modes_used or [])
    modes.add(outcome.mode.value)
    conv.modes_used = list(modes)
    if outcome.risk_level.rank > _rank(conv.max_risk_level):
        conv.max_risk_level = outcome.risk_level.value
    if outcome.escalated:
        conv.heightened = True

    # Record a safety event when anything non-trivial happened (metadata + minimal excerpt).
    if outcome.pre.hits or outcome.escalated or outcome.verdict.value != "allow":
        db.add(
            SafetyEvent(
                session_id=session.id,
                conversation_id=conv.id,
                message_id=assistant_msg.id,
                risk_level=outcome.risk_level.value,
                stage="post",
                detectors=[{"name": h.name, "score": h.score, "category": h.category}
                           for h in outcome.pre.hits],
                action_taken=outcome.verdict.value,
                redacted_excerpt=outcome.pre.redacted_text[:280],
                human_review_status="pending" if outcome.escalated else "none",
            )
        )
    db.commit()

    crisis = (
        [CrisisResourceOut(name=r.name, contact=r.contact, hours=r.hours,
                           languages=list(r.languages), note=r.note)
         for r in outcome.crisis_resources]
        if outcome.crisis_resources
        else None
    )
    return AssistantTurn(
        conversation_id=conv.id,
        message_id=assistant_msg.id,
        response_text=outcome.response_text,
        mode=outcome.mode,
        risk_level=outcome.risk_level,
        safety_verdict=outcome.verdict,
        suggested_action_id=outcome.suggested_action_id,
        follow_up_question=outcome.follow_up_question,
        crisis_resources=crisis,
        escalated=outcome.escalated,
        budget_warning=outcome.budget_warning,
        created_at=outcome.created_at,
    )


def _rank(level: str) -> int:
    return {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "R4": 4}.get(level, 0)
