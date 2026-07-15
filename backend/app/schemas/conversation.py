"""Conversation API schemas and the LLM structured-output contract.

``ModelTurn`` is the schema every generation is validated against (ARCHITECTURE.md §5).
Guided decoding produces it at the vLLM layer; Pydantic is the second gate here. Fields the
model reports about *risk* and *mode* are ADVISORY — authoritative values come from the
deterministic safety service and orchestrator. See ``orchestrator.py`` for how they merge.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.enums import (
    ConversationMode,
    EmotionalIntensity,
    RiskLevel,
    SafetyVerdict,
)


class ConversationStartRequest(BaseModel):
    purpose: str = Field(
        default="support",
        description="'support' | 'practice' — declared intent, informs default mode.",
    )


class ConversationResponse(BaseModel):
    conversation_id: str
    purpose: str
    created_at: datetime


class UserMessage(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class RolePlayStartRequest(BaseModel):
    # Explicit scenario selection is a *safety property*: role-play is never entered implicitly.
    scenario_id: str


# --- The model's structured output ---------------------------------------------------------


class ModelTurn(BaseModel):
    """Structured output the generative model MUST return (validated post-generation).

    Invalid output → one repair retry → safe templated fallback. The user never sees a raw
    model failure.
    """

    response_text: str = Field(min_length=1)
    detected_intent: str = Field(description="Model's read of the user's goal (advisory).")
    conversation_mode: ConversationMode = Field(
        description="Mode the model believes it responded in; must echo the assigned mode."
    )
    emotional_intensity: EmotionalIntensity = EmotionalIntensity.LOW
    # ADVISORY ONLY. The orchestrator takes max(classifier_risk, model_risk) to *escalate*,
    # never to de-escalate.
    risk_assessment: RiskLevel = RiskLevel.R0
    # Must reference a catalogue action ID or be null. Free-text invention is a validation
    # failure handled in the gateway.
    suggested_offline_action: str | None = None
    follow_up_question: str | None = None
    # The model may raise the escalation flag; it may never lower it.
    escalation_flag: bool = False
    boundary_note: str | None = Field(
        default=None, description="Internal: any limits the model stated ('I'm not a therapist')."
    )
    citations: list[str] = Field(
        default_factory=list, description="RAG chunk IDs actually used (audit + hallucination eval)."
    )


# --- What the client receives (after the safety post-pipeline) -----------------------------


class AssistantTurn(BaseModel):
    """The safety-checked turn delivered to the client."""

    conversation_id: str
    message_id: str
    response_text: str
    mode: ConversationMode
    risk_level: RiskLevel
    safety_verdict: SafetyVerdict
    suggested_action_id: str | None = None
    follow_up_question: str | None = None
    # Present only at R3/R4: structured crisis resources rendered by the FRONTEND, never
    # model prose.
    crisis_resources: list["CrisisResourceOut"] | None = None
    escalated: bool = False
    # Dependency-prevention signal: when the session budget is near, the UI winds down warmly.
    budget_warning: str | None = None
    created_at: datetime


class CrisisResourceOut(BaseModel):
    name: str
    contact: str
    hours: str
    languages: list[str]
    note: str | None = None


AssistantTurn.model_rebuild()
