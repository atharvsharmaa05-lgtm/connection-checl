"""Seed community listings for local dev (ARCHITECTURE.md §10).

Stands in for the curated store populated from OSM/Overpass imports, partner feeds, and
moderated submissions. All marked verified with provenance 'seed'. Coordinates cluster around
a demo origin (London) so the haversine search returns results.
"""

from __future__ import annotations

from app.database.base import SessionLocal
from app.database.models import CommunityActivity

_SEED = [
    dict(name="Riverside Library Reading Group", category="library", latitude=51.507, longitude=-0.127,
         description="A relaxed weekly book chat. Drop-in, no need to have finished the book.",
         cost="free", age_policy="all_ages", accessibility=["step_free", "quiet"],
         group_size="small", schedule="Thursdays 6pm, drop-in", last_verified="2026-06-01"),
    dict(name="Parkrun Saturday 5k", category="sport", latitude=51.512, longitude=-0.14,
         description="Free timed 5k walk or run. Friendly, all paces, walkers welcome.",
         cost="free", age_policy="all_ages", accessibility=["step_free"],
         group_size="large", schedule="Saturdays 9am", last_verified="2026-06-10"),
    dict(name="Community Chess Club", category="hobby", latitude=51.503, longitude=-0.12,
         description="Casual chess for all levels. Boards provided, beginners paired with regulars.",
         cost="free", age_policy="all_ages", accessibility=["step_free", "quiet"],
         group_size="small", schedule="Tuesdays 7pm, drop-in", last_verified="2026-05-20"),
    dict(name="Volunteer Community Garden", category="volunteering", latitude=51.515, longitude=-0.11,
         description="Help tend a shared garden. No experience needed, gentle pace.",
         cost="free", age_policy="all_ages", accessibility=["outdoor"],
         group_size="medium", schedule="Sundays 10am", last_verified="2026-06-15"),
    dict(name="Beginners Pottery Class", category="class", latitude=51.509, longitude=-0.132,
         description="Six-week beginners pottery. Small group, supportive teacher.",
         cost="£12 per session", age_policy="all_ages", accessibility=["step_free"],
         group_size="small", schedule="Wednesdays 6:30pm", last_verified="2026-06-05"),
    dict(name="Late Bar Social Mixer", category="bar", latitude=51.51, longitude=-0.13,
         description="Evening social mixer at a city bar. 18+.",
         cost="£5", age_policy="18_plus", accessibility=[],
         group_size="large", schedule="Fridays 9pm", last_verified="2026-06-01"),
]


def seed_communities() -> None:
    db = SessionLocal()
    try:
        if db.query(CommunityActivity).count() > 0:
            return
        for row in _SEED:
            db.add(CommunityActivity(**row, provenance="seed", verified=True, blocked=False))
        db.commit()
    finally:
        db.close()


# A few demo peers so the "people map" isn't empty in a solo walkthrough. Their locations are
# already-approximate points near the London demo origin. (Real peers are live users.)
_SEED_PEERS = [
    dict(session_id="demo-peer-1", handle="Sam", interests=["chess", "reading"],
         approx_lat=51.509, approx_lon=-0.118),
    dict(session_id="demo-peer-2", handle="Riley", interests=["running", "coffee"],
         approx_lat=51.515, approx_lon=-0.132),
    dict(session_id="demo-peer-3", handle="Jordan", interests=["pottery", "volunteering"],
         approx_lat=51.503, approx_lon=-0.13),
]


def seed_peers() -> None:
    from datetime import datetime, timedelta, timezone

    from app.database.models import PeerPresence

    db = SessionLocal()
    try:
        if db.query(PeerPresence).filter_by(session_id="demo-peer-1").count() > 0:
            return
        far = datetime.now(timezone.utc) + timedelta(days=3650)
        for p in _SEED_PEERS:
            db.add(PeerPresence(**p, age_band="25-39", comfort_level="low", active=True,
                                expires_at=far))
        db.commit()
    finally:
        db.close()
