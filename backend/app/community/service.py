"""Community recommendation engine (ARCHITECTURE.md §10).

Pipeline: candidate retrieval → SAFETY FILTER (before ranking) → deterministic ranking →
diversity (MMR-style) → distance scoring. The LLM may explain a listing but never invents one
— every result is a verified row from the curated store.

In production, retrieval is a PostGIS radius query. Here it is a haversine filter over the
seeded ``CommunityActivity`` rows; the ranking/safety logic is identical.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.database.models import CommunityActivity
from app.schemas.community import CommunitySearchRequest


@dataclass
class RankedListing:
    row: CommunityActivity
    distance_km: float
    score: float


_MINOR_BLOCKED_CATEGORIES = {"bar", "nightlife", "gambling", "adult"}


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _is_minor(age_band: str | None) -> bool:
    return age_band in {"13-15", "16-17"} or age_band is None


def search(
    listings: list[CommunityActivity], req: CommunitySearchRequest, *, limit: int = 5
) -> list[RankedListing]:
    minor = _is_minor(req.age_band)

    # 1. Candidate retrieval (distance + open + not blocked).
    candidates: list[RankedListing] = []
    for row in listings:
        if row.blocked or not row.verified:
            continue
        dist = _haversine_km(req.latitude, req.longitude, row.latitude, row.longitude)
        if dist > req.radius_km:
            continue
        candidates.append(RankedListing(row=row, distance_km=dist, score=0.0))

    # 2. SAFETY FILTER — before ranking, non-negotiable (ARCHITECTURE.md §10).
    safe: list[RankedListing] = []
    for c in candidates:
        if minor:
            if c.row.category.lower() in _MINOR_BLOCKED_CATEGORIES:
                continue
            if c.row.age_policy not in ("all_ages", "youth", "under_18", "family"):
                continue
        if req.max_budget is not None and _cost_value(c.row.cost) > req.max_budget:
            continue
        if req.accessibility_needs:
            have = set(c.row.accessibility)
            if not set(req.accessibility_needs).issubset(have):
                continue
        safe.append(c)

    # 3. Ranking (deterministic weighted score).
    interest_set = {i.lower() for i in req.interests}
    for c in safe:
        interest_match = _interest_match(interest_set, c.row)
        distance_score = math.exp(-c.distance_km / max(req.radius_km, 1e-6))
        comfort_score = _comfort_score(req.comfort_level, c.row)
        c.score = round(interest_match * 3.0 + distance_score * 2.0 + comfort_score * 1.5, 4)

    safe.sort(key=lambda c: (-c.score, c.distance_km))

    # 4. Diversity — MMR-style: avoid stacking the same category.
    return _diversify(safe, limit=limit)


def _cost_value(cost: str) -> float:
    if cost in ("free", "0", ""):
        return 0.0
    digits = "".join(ch for ch in cost if (ch.isdigit() or ch == "."))
    try:
        return float(digits) if digits else 0.0
    except ValueError:
        return 0.0


def _interest_match(interests: set[str], row: CommunityActivity) -> float:
    text = f"{row.name} {row.category} {row.description}".lower()
    if not interests:
        return 0.3
    hits = sum(1 for i in interests if i in text)
    return min(1.0, hits / len(interests)) if interests else 0.0


def _comfort_score(comfort_level: str | None, row: CommunityActivity) -> float:
    """Low-comfort users get low-pressure, structured, drop-in options ranked higher."""
    low_pressure = row.group_size in ("small", "any") or "drop-in" in row.schedule.lower()
    if comfort_level == "low":
        return 1.0 if low_pressure else 0.0
    if comfort_level == "high":
        return 0.5
    return 0.6


def _diversify(ranked: list[RankedListing], *, limit: int) -> list[RankedListing]:
    out: list[RankedListing] = []
    seen_categories: set[str] = set()
    # First pass: one per category.
    for c in ranked:
        if len(out) >= limit:
            break
        if c.row.category in seen_categories:
            continue
        out.append(c)
        seen_categories.add(c.row.category)
    # Fill remaining slots with next-best regardless of category.
    for c in ranked:
        if len(out) >= limit:
            break
        if c not in out:
            out.append(c)
    return out
