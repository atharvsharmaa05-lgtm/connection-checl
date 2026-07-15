"""Assessment API schemas.

The result is computed entirely by deterministic Python (ARCHITECTURE.md §4). The LLM only
*narrates* the already-computed fields; it cannot change score, tier, or themes.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.enums import AssessmentTier


class QuestionnaireItem(BaseModel):
    item_id: str
    text: str
    reverse_scored: bool
    themes: list[str]


class QuestionnaireAnchor(BaseModel):
    label: str
    value: int


class Questionnaire(BaseModel):
    questionnaire_version: str
    title: str
    instrument_note: str
    anchors: list[QuestionnaireAnchor]
    items: list[QuestionnaireItem]
    min_score: int
    max_score: int


class AssessmentAnswer(BaseModel):
    item_id: str
    value: int = Field(ge=1, le=4, description="Raw Likert value (1=Never … 4=Often)")


class AssessmentSubmission(BaseModel):
    questionnaire_version: str
    answers: list[AssessmentAnswer]


class ThemeScore(BaseModel):
    theme: str
    label: str
    score: float
    triggered: bool


class RecommendedAction(BaseModel):
    action_id: str
    title: str
    reframe: str
    action: str
    why_it_works: str


class AssessmentResult(BaseModel):
    assessment_id: str
    questionnaire_version: str
    scoring_config_hash: str
    total_score: int
    min_score: int
    max_score: int
    tier: AssessmentTier
    themes: list[ThemeScore]
    recommended_action: RecommendedAction
    show_support_resources: bool
    # Narrative is filled lazily by the LLM after deterministic computation; may be null.
    narrative: str | None = None
    created_at: datetime
