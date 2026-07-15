"""Community-search endpoints (REST).

Coarse location arrives as query params and is never stored. Every result is a verified row —
the service never invents listings.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.community import overpass, service
from app.database.base import get_db
from app.database.models import AnonymousSession, CommunityActivity, UserFeedbackRow
from app.schemas.community import (
    CommunityListing,
    CommunityReport,
    CommunitySearchRequest,
)

router = APIRouter(tags=["communities"])


@router.post("/communities/search", response_model=list[CommunityListing])
def search_communities(
    body: CommunitySearchRequest,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> list[CommunityListing]:
    # Default the age band from the session if the client didn't send one.
    if body.age_band is None:
        body = body.model_copy(update={"age_band": session.age_band})
    rows = db.query(CommunityActivity).all()
    ranked = service.search(rows, body)

    if ranked:
        return [
            CommunityListing(
                listing_id=r.row.id,
                name=r.row.name,
                category=r.row.category,
                description=r.row.description,
                distance_km=round(r.distance_km, 2),
                cost=r.row.cost,
                age_policy=r.row.age_policy,
                accessibility=list(r.row.accessibility),
                group_size=r.row.group_size,
                schedule=r.row.schedule,
                provenance=r.row.provenance,
                verified=r.row.verified,
                last_verified=r.row.last_verified,
                score=r.score,
            )
            for r in ranked
        ]

    # No curated listing in range → fall back to real OpenStreetMap places (server-side).
    osm = overpass.fetch_nearby(body.latitude, body.longitude, body.radius_km)
    return [CommunityListing(**item) for item in osm]


@router.post("/communities/{listing_id}/report", status_code=201)
def report_listing(
    listing_id: str,
    body: CommunityReport,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    db.add(
        UserFeedbackRow(
            session_id=session.id,
            target="listing",
            target_id=listing_id,
            text=f"{body.reason}: {body.detail or ''}",
            unsafe_report=True,
            review_status="pending",
        )
    )
    db.commit()
    return {"status": "received"}
