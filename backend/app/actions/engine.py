"""Offline-action recommendation engine (ARCHITECTURE.md §3.9/§10).

Deterministic selection from the curated catalogue, ordered by the graded-exposure ladder.
The LLM never invents an action; it may only phrase one. Lower tiers of comfort get
lower-exposure actions ranked first (the ladder applies to actions as it does to communities).
"""

from __future__ import annotations

from app.assessment import catalogue
from app.assessment.catalogue import CatalogueAction
from app.schemas.enums import AssessmentTier

# Tier → the exposure ceiling we start the user at (they can climb later).
_TIER_EXPOSURE_CEILING = {
    AssessmentTier.HIGH: 1,
    AssessmentTier.ELEVATED: 2,
    AssessmentTier.MODERATE: 3,
    AssessmentTier.LOW: 3,
}


def recommend(
    *,
    tier: AssessmentTier | None,
    themes: list[str],
    is_minor: bool,
    limit: int = 3,
) -> list[CatalogueAction]:
    """Rank catalogue actions for this user. Pure and testable."""
    ceiling = _TIER_EXPOSURE_CEILING.get(tier, 3) if tier else 3
    theme_set = set(themes)

    scored: list[tuple[float, CatalogueAction]] = []
    for action in catalogue.all_actions():
        if is_minor and not action.minor_safe:
            continue
        # Respect the exposure ceiling for higher-risk tiers (don't over-face someone).
        exposure_penalty = max(0, action.exposure_level - ceiling) * 2.0
        theme_match = len(theme_set & set(action.themes))
        # Higher theme match, lower exposure (gentler first) → higher rank.
        score = theme_match * 3.0 - action.exposure_level * 0.5 - exposure_penalty
        scored.append((score, action))

    scored.sort(key=lambda pair: (-pair[0], pair[1].exposure_level))
    return [a for _, a in scored[:limit]]
