"""Community-search schemas.

The LLM may explain a recommendation but never invents a club or event — every result here
is a verified listing from the curated store (ARCHITECTURE.md §10).
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class CommunitySearchRequest(BaseModel):
    # Coarse location only — never precise coordinates stored.
    latitude: float
    longitude: float
    radius_km: float = Field(default=10.0, ge=0.5, le=50.0)
    age_band: str | None = None
    interests: list[str] = Field(default_factory=list)
    max_budget: float | None = None
    preferred_group_size: str | None = None  # "small" | "medium" | "large" | "any"
    accessibility_needs: list[str] = Field(default_factory=list)
    comfort_level: str | None = None  # "low" | "moderate" | "high"


class CommunityListing(BaseModel):
    listing_id: str
    name: str
    category: str
    description: str
    distance_km: float
    cost: str
    age_policy: str
    accessibility: list[str]
    group_size: str
    schedule: str
    provenance: str
    verified: bool
    last_verified: str
    score: float
    # LLM-written 'why this fits you' line over the structured fields above.
    explanation: str | None = None


class CommunityReport(BaseModel):
    reason: str
    detail: str | None = None
