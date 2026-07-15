"""Peer presence & connection service ("see each other on the map").

Privacy-first by construction (the product is safety-first and serves minors elsewhere, so
this feature is adults-only and location is deliberately coarse):

  * **18+ only.** Minors can never join presence or see peers (enforced in the API layer).
  * **Opt-in per session**, and requires location consent.
  * **Approximate location only.** The exact position is never stored. On join we round to a
    ~1 km grid and add a *stable per-session* jitter, so repeated updates can't be averaged
    back to the true point. Others only ever see the fuzzy point + a coarse distance band.
  * **Mutual opt-in to talk.** You send a wave; a private chat unlocks only if they accept.
  * **Every peer message passes the safety pipeline** (PII redaction + moderation + crisis).

Presence is polled by the client (simple and robust); a production build could push updates
over WebSockets, but the privacy/matching logic here is unchanged.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import PeerMessage, PeerPresence, PeerWave

PRESENCE_TTL_MINUTES = 30
_GRID_DECIMALS = 2  # ~1.1 km at the equator
_MAX_JITTER_DEG = 0.006  # ~600 m


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stable_jitter(session_id: str) -> tuple[float, float]:
    """Deterministic per-session offset so a user's fuzzy point doesn't wander (which would
    leak the true centre via averaging)."""
    h = hashlib.sha256(session_id.encode()).digest()
    fx = int.from_bytes(h[0:4], "big") / 0xFFFFFFFF  # 0..1
    fy = int.from_bytes(h[4:8], "big") / 0xFFFFFFFF
    return (fx * 2 - 1) * _MAX_JITTER_DEG, (fy * 2 - 1) * _MAX_JITTER_DEG


def approximate(session_id: str, lat: float, lon: float) -> tuple[float, float]:
    """Round to a coarse grid, then apply the stable per-session jitter."""
    jx, jy = _stable_jitter(session_id)
    return round(lat, _GRID_DECIMALS) + jy, round(lon, _GRID_DECIMALS) + jx


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def distance_band(km: float) -> str:
    if km < 1:
        return "within 1 km"
    if km < 2:
        return "about 2 km away"
    if km < 5:
        return "a few km away"
    return "over 5 km away"


@dataclass
class NearbyPeer:
    peer_id: str
    handle: str
    interests: list
    shared_interests: list
    approx_lat: float
    approx_lon: float
    distance_km: float
    band: str


# --------------------------------------------------------------------------- presence ------


def join(
    db: Session, session_id: str, age_band: str, handle: str, interests: list,
    comfort_level: str | None, lat: float, lon: float,
) -> PeerPresence:
    alat, alon = approximate(session_id, lat, lon)
    existing = _active_presence(db, session_id)
    if existing:
        existing.handle = handle
        existing.interests = interests
        existing.comfort_level = comfort_level
        existing.approx_lat = alat
        existing.approx_lon = alon
        existing.active = True
        existing.expires_at = _now() + timedelta(minutes=PRESENCE_TTL_MINUTES)
        db.commit()
        return existing
    row = PeerPresence(
        session_id=session_id, handle=handle, age_band=age_band, interests=interests,
        comfort_level=comfort_level, approx_lat=alat, approx_lon=alon, active=True,
        expires_at=_now() + timedelta(minutes=PRESENCE_TTL_MINUTES),
    )
    db.add(row)
    db.commit()
    return row


def leave(db: Session, session_id: str) -> None:
    row = _active_presence(db, session_id)
    if row:
        row.active = False
        db.commit()


def _active_presence(db: Session, session_id: str) -> PeerPresence | None:
    return db.execute(
        select(PeerPresence).where(
            PeerPresence.session_id == session_id, PeerPresence.active.is_(True)
        )
    ).scalars().first()


def nearby(db: Session, session_id: str, radius_km: float = 10.0) -> list[NearbyPeer]:
    me = _active_presence(db, session_id)
    if me is None:
        return []
    my_interests = {i.lower() for i in (me.interests or [])}
    rows = db.execute(
        select(PeerPresence).where(
            PeerPresence.active.is_(True),
            PeerPresence.session_id != session_id,
            PeerPresence.expires_at > _now(),
        )
    ).scalars().all()

    out: list[NearbyPeer] = []
    for r in rows:
        dist = haversine_km(me.approx_lat, me.approx_lon, r.approx_lat, r.approx_lon)
        if dist > radius_km:
            continue
        shared = sorted(my_interests & {i.lower() for i in (r.interests or [])})
        out.append(
            NearbyPeer(
                peer_id=r.id, handle=r.handle, interests=list(r.interests or []),
                shared_interests=shared, approx_lat=r.approx_lat, approx_lon=r.approx_lon,
                distance_km=round(dist, 2), band=distance_band(dist),
            )
        )
    # Most shared interests first, then closest.
    out.sort(key=lambda p: (-len(p.shared_interests), p.distance_km))
    return out


# ------------------------------------------------------------------------------ waves ------


def send_wave(db: Session, from_session: str, from_handle: str, peer_id: str) -> PeerWave | None:
    target = db.get(PeerPresence, peer_id)
    if target is None or not target.active:
        return None
    # De-dupe an existing pending/accepted wave in either direction.
    existing = db.execute(
        select(PeerWave).where(
            PeerWave.from_session == from_session,
            PeerWave.to_session == target.session_id,
            PeerWave.status.in_(("pending", "accepted")),
        )
    ).scalars().first()
    if existing:
        return existing
    wave = PeerWave(
        from_session=from_session, to_session=target.session_id,
        from_handle=from_handle, status="pending",
    )
    db.add(wave)
    db.commit()
    return wave


def incoming_waves(db: Session, session_id: str) -> list[PeerWave]:
    return db.execute(
        select(PeerWave).where(
            PeerWave.to_session == session_id, PeerWave.status == "pending"
        ).order_by(PeerWave.created_at.desc())
    ).scalars().all()


def respond_wave(db: Session, session_id: str, wave_id: str, accept: bool) -> PeerWave | None:
    wave = db.get(PeerWave, wave_id)
    if wave is None or wave.to_session != session_id or wave.status != "pending":
        return None
    if accept:
        import uuid

        wave.status = "accepted"
        wave.match_id = uuid.uuid4().hex
    else:
        wave.status = "declined"
    db.commit()
    return wave


def matches_for(db: Session, session_id: str) -> list[tuple[str, str]]:
    """Return [(match_id, other_handle)] for accepted waves involving this session."""
    rows = db.execute(
        select(PeerWave).where(
            PeerWave.status == "accepted",
            (PeerWave.from_session == session_id) | (PeerWave.to_session == session_id),
        )
    ).scalars().all()
    out = []
    for w in rows:
        if w.from_session == session_id:
            # We sent it; the other party is to_session — look up their current handle.
            other = _handle_of(db, w.to_session, fallback=w.from_handle)
        else:
            other = w.from_handle
        out.append((w.match_id, other))
    return out


def _handle_of(db: Session, session_id: str, fallback: str) -> str:
    p = db.execute(
        select(PeerPresence).where(PeerPresence.session_id == session_id)
        .order_by(PeerPresence.created_at.desc())
    ).scalars().first()
    return p.handle if p else fallback


def match_participants(db: Session, match_id: str) -> tuple[str, str] | None:
    w = db.execute(
        select(PeerWave).where(PeerWave.match_id == match_id, PeerWave.status == "accepted")
    ).scalars().first()
    if w is None:
        return None
    return w.from_session, w.to_session


# --------------------------------------------------------------------------- peer chat -----


def store_message(db: Session, match_id: str, from_session: str, redacted_text: str,
                  risk_level: str) -> PeerMessage:
    msg = PeerMessage(
        match_id=match_id, from_session=from_session, content=redacted_text, risk_level=risk_level
    )
    db.add(msg)
    db.commit()
    return msg


def messages_for(db: Session, match_id: str) -> list[PeerMessage]:
    return db.execute(
        select(PeerMessage).where(PeerMessage.match_id == match_id)
        .order_by(PeerMessage.created_at.asc())
    ).scalars().all()
