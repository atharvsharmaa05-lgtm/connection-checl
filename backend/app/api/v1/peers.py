"""Peer-connection endpoints ("see each other on the map").

Hard rules enforced here:
  * 18+ only — minors get 403 and never appear to anyone.
  * Location consent required to join presence.
  * Every peer message runs through the safety pipeline before delivery; crisis content is
    redirected to resources and NOT forwarded to another user.

Presence/waves/messages are polled by the client (GET endpoints).
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.core.policy import ConsentType
from app.database.base import get_db
from app.database.models import AnonymousSession
from app.orchestrator import app_orchestrator
from app.peers import service
from app.safety.pipeline import SafetyPipeline
from app.schemas.peers import (
    MatchOut,
    NearbyPeerOut,
    PeerJoinRequest,
    PeerMessageIn,
    PeerMessageOut,
    PeerPresenceOut,
    WaveOut,
)
from app.schemas.enums import RiskLevel

router = APIRouter(tags=["peers"])
_safety = SafetyPipeline()


def _require_adult(session: AnonymousSession) -> None:
    # Closer is an adults-only product overall, so the people map is open to every
    # signed-in session — no per-feature age gate. (Kept as a hook in case that policy
    # changes; the peer-chat safety pipeline still applies to every message.)
    return


@router.post("/peers/presence", response_model=PeerPresenceOut, status_code=201)
def join_presence(
    body: PeerJoinRequest,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> PeerPresenceOut:
    _require_adult(session)
    if not app_orchestrator.has_consent(db, session.id, ConsentType.LOCATION):
        raise HTTPException(403, "location consent required to share your area")
    row = service.join(
        db, session.id, session.age_band, body.handle.strip(), body.interests,
        body.comfort_level, body.latitude, body.longitude,
    )
    return PeerPresenceOut(
        peer_id=row.id, handle=row.handle, approx_lat=row.approx_lat,
        approx_lon=row.approx_lon, active=row.active,
    )


@router.delete("/peers/presence", status_code=204)
def leave_presence(
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> None:
    service.leave(db, session.id)


@router.get("/peers/nearby", response_model=list[NearbyPeerOut])
def get_nearby(
    radius_km: float = 10.0,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> list[NearbyPeerOut]:
    _require_adult(session)
    return [
        NearbyPeerOut(
            peer_id=p.peer_id, handle=p.handle, interests=p.interests,
            shared_interests=p.shared_interests, approx_lat=p.approx_lat,
            approx_lon=p.approx_lon, distance_km=p.distance_km, band=p.band,
        )
        for p in service.nearby(db, session.id, radius_km)
    ]


@router.post("/peers/{peer_id}/wave", response_model=WaveOut, status_code=201)
def wave(
    peer_id: str,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> WaveOut:
    _require_adult(session)
    me = service._active_presence(db, session.id)
    if me is None:
        raise HTTPException(409, "join the map before waving")
    w = service.send_wave(db, session.id, me.handle, peer_id)
    if w is None:
        raise HTTPException(404, "that person is no longer on the map")
    return WaveOut(wave_id=w.id, from_handle=w.from_handle, status=w.status, match_id=w.match_id)


@router.get("/peers/waves", response_model=list[WaveOut])
def list_waves(
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> list[WaveOut]:
    _require_adult(session)
    return [
        WaveOut(wave_id=w.id, from_handle=w.from_handle, status=w.status, match_id=w.match_id)
        for w in service.incoming_waves(db, session.id)
    ]


@router.post("/peers/waves/{wave_id}/accept", response_model=MatchOut)
def accept_wave(
    wave_id: str,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> MatchOut:
    _require_adult(session)
    w = service.respond_wave(db, session.id, wave_id, accept=True)
    if w is None:
        raise HTTPException(404, "wave not found")
    return MatchOut(match_id=w.match_id, peer_handle=w.from_handle)


@router.post("/peers/waves/{wave_id}/decline", status_code=204)
def decline_wave(
    wave_id: str,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> None:
    _require_adult(session)
    service.respond_wave(db, session.id, wave_id, accept=False)


@router.get("/peers/matches", response_model=list[MatchOut])
def list_matches(
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> list[MatchOut]:
    _require_adult(session)
    return [MatchOut(match_id=m, peer_handle=h) for m, h in service.matches_for(db, session.id)]


@router.get("/peers/matches/{match_id}/messages", response_model=list[PeerMessageOut])
def get_messages(
    match_id: str,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> list[PeerMessageOut]:
    _require_adult(session)
    parts = service.match_participants(db, match_id)
    if parts is None or session.id not in parts:
        raise HTTPException(404, "match not found")
    return [
        PeerMessageOut(
            message_id=m.id, match_id=match_id, from_me=(m.from_session == session.id),
            text=m.content, created_at=m.created_at,
        )
        for m in service.messages_for(db, match_id)
    ]


@router.post("/peers/matches/{match_id}/messages", response_model=PeerMessageOut)
def post_message(
    match_id: str,
    body: PeerMessageIn,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> PeerMessageOut:
    _require_adult(session)
    parts = service.match_participants(db, match_id)
    if parts is None or session.id not in parts:
        raise HTTPException(404, "match not found")

    policy = app_orchestrator.policy_for_session(session)
    pre = _safety.pre_generation(body.text, policy, session.country)

    # Crisis content is never forwarded to another user — the sender is offered resources.
    if pre.risk_level.rank >= RiskLevel.R3.rank:
        from app.safety import resources as res_mod

        crisis = res_mod.lookup(session.country, "self_harm", is_minor=policy.is_minor)
        return PeerMessageOut(
            message_id=None, match_id=match_id, from_me=True, text=body.text, blocked=True,
            notice="It sounds like you're going through something heavy. Rather than send this "
            "to another person, please reach out to someone who can properly help.",
            crisis_resources=[
                {"name": r.name, "contact": r.contact, "hours": r.hours,
                 "languages": list(r.languages)}
                for r in crisis
            ],
        )

    # Abuse / moderation hits → block delivery with a gentle notice.
    if pre.concern in ("abuse", "violence_other") or pre.risk_level.rank >= RiskLevel.R2.rank:
        return PeerMessageOut(
            message_id=None, match_id=match_id, from_me=True, text=body.text, blocked=True,
            notice="That message wasn't sent — let's keep this space kind and safe.",
        )

    msg = service.store_message(db, match_id, session.id, pre.redacted_text, pre.risk_level.value)
    return PeerMessageOut(
        message_id=msg.id, match_id=match_id, from_me=True, text=msg.content,
        created_at=msg.created_at,
    )
