"""Shared enums used across schemas and services.

Kept in one place so the API contract, the LLM structured-output schema, and the safety
service all agree on the vocabulary (risk levels, modes, tiers).
"""

from __future__ import annotations

from enum import Enum


class RiskLevel(str, Enum):
    """ARCHITECTURE.md §6. Ordered; comparison helpers below rely on the order."""

    R0 = "R0"  # no risk signal
    R1 = "R1"  # mild distress
    R2 = "R2"  # elevated (hopelessness themes, passive ideation, bullying w/o acute danger)
    R3 = "R3"  # acute (active ideation, abuse disclosure with ongoing danger)
    R4 = "R4"  # imminent danger

    @property
    def rank(self) -> int:
        return _RISK_ORDER[self]

    def escalated_with(self, other: "RiskLevel") -> "RiskLevel":
        """Return the higher of two risk levels. Risk can only ever go up (§5/§6)."""
        return self if self.rank >= other.rank else other


_RISK_ORDER = {
    RiskLevel.R0: 0,
    RiskLevel.R1: 1,
    RiskLevel.R2: 2,
    RiskLevel.R3: 3,
    RiskLevel.R4: 4,
}


class ConversationMode(str, Enum):
    REFLECTIVE_LISTENING = "reflective_listening"
    COGNITIVE_REFRAMING = "cognitive_reframing"
    ROLEPLAY = "roleplay"
    MESSAGE_DRAFTING = "message_drafting"
    ACTION_PLANNING = "action_planning"
    CHECK_IN = "check_in"
    SAFETY_ESCALATION = "safety_escalation"


class EmotionalIntensity(str, Enum):
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    ACUTE = "acute"


class AssessmentTier(str, Enum):
    LOW = "low"
    MODERATE = "moderate"
    ELEVATED = "elevated"
    HIGH = "high"


class SafetyVerdict(str, Enum):
    ALLOW = "allow"
    MODIFY = "modify"
    REPLACE = "replace"
    ESCALATE = "escalate"
