"""Age and consent policy packs (deterministic).

Policy is data, not model behaviour. The orchestrator and safety pipeline consult these
packs to decide what is permitted for a given user. "Unknown age is treated as a minor"
(ARCHITECTURE.md §6) is enforced here, in one place.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class AgeBand(str, Enum):
    A13_15 = "13-15"
    A16_17 = "16-17"
    A18_24 = "18-24"
    A25_39 = "25-39"
    A40_PLUS = "40+"
    UNKNOWN = "unknown"


MINOR_BANDS = {AgeBand.A13_15, AgeBand.A16_17}


class ConsentType(str, Enum):
    PROCESSING = "processing"      # baseline data processing — required to use the product
    CAMERA = "camera"              # Sync Check
    LOCATION = "location"          # community search
    TRAINING_OPT_IN = "training_opt_in"  # separate, never bundled
    PARENTAL = "parental"          # required for some minor flows


@dataclass(frozen=True)
class PolicyPack:
    """What a class of user is permitted to do. Deterministic gate for every feature."""

    name: str
    is_minor: bool
    allow_romantic_content: bool
    allow_adult_venues: bool                 # bars, gambling, unmoderated adult meetups
    roleplay_scenarios_allowlist_only: bool  # minors: only vetted scenarios
    prefer_school_resources: bool
    require_parental_consent_for_account: bool
    # Conversation modes a user may explicitly enter.
    allowed_modes: frozenset[str] = field(default_factory=frozenset)


_ALL_MODES = frozenset(
    {
        "reflective_listening",
        "cognitive_reframing",
        "roleplay",
        "message_drafting",
        "action_planning",
        "check_in",
        # safety_escalation is never user-selectable; the safety service forces it.
    }
)

_MINOR_PACK = PolicyPack(
    name="minor",
    is_minor=True,
    allow_romantic_content=False,
    allow_adult_venues=False,
    roleplay_scenarios_allowlist_only=True,
    prefer_school_resources=True,
    require_parental_consent_for_account=True,
    allowed_modes=_ALL_MODES,
)

_ADULT_PACK = PolicyPack(
    name="adult",
    is_minor=False,
    allow_romantic_content=False,   # product scope: social connection, not dating coaching
    allow_adult_venues=True,
    roleplay_scenarios_allowlist_only=False,
    prefer_school_resources=False,
    require_parental_consent_for_account=False,
    allowed_modes=_ALL_MODES,
)


def resolve_age_band(raw: str | None, *, treat_unknown_as_minor: bool) -> AgeBand:
    if raw:
        try:
            return AgeBand(raw)
        except ValueError:
            pass
    return AgeBand.UNKNOWN


def policy_for(age_band: AgeBand, *, treat_unknown_as_minor: bool) -> PolicyPack:
    """Return the policy pack for an age band. Unknown → minor when configured (default)."""
    if age_band in MINOR_BANDS:
        return _MINOR_PACK
    if age_band == AgeBand.UNKNOWN and treat_unknown_as_minor:
        return _MINOR_PACK
    return _ADULT_PACK
