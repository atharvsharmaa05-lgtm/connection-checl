"""Assessment endpoints (REST).

Scoring is synchronous and deterministic (milliseconds). The narrative is generated lazily by
the LLM *after* the deterministic result exists and can never change the score/tier/themes.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.assessment import catalogue, engine
from app.assessment.configs import active_version, get_config
from app.database.base import get_db
from app.database.models import (
    AnonymousSession,
    Assessment,
    AssessmentResultRow,
)
from app.schemas.assessment import (
    AssessmentResult,
    AssessmentSubmission,
    Questionnaire,
    QuestionnaireAnchor,
    QuestionnaireItem,
    RecommendedAction,
    ThemeScore,
)
from app.schemas.enums import AssessmentTier

router = APIRouter(tags=["assessment"])


@router.get("/assessments/questionnaire", response_model=Questionnaire)
def get_questionnaire(version: str | None = None) -> Questionnaire:
    config = get_config(version or active_version())
    return Questionnaire(
        questionnaire_version=config.questionnaire_version,
        title=config.title,
        instrument_note=config.instrument_note,
        anchors=[QuestionnaireAnchor(label=a.label, value=a.value) for a in config.anchors],
        items=[
            QuestionnaireItem(
                item_id=i.item_id, text=i.text, reverse_scored=i.reverse_scored, themes=i.themes
            )
            for i in config.items
        ],
        min_score=config.min_score,
        max_score=config.max_score,
    )


@router.post("/assessments", response_model=AssessmentResult, status_code=201)
def submit_assessment(
    body: AssessmentSubmission,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> AssessmentResult:
    answers = {a.item_id: a.value for a in body.answers}
    try:
        scored = engine.score(body.questionnaire_version, answers)
    except (KeyError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc

    assessment = Assessment(
        session_id=session.id,
        questionnaire_version=scored.questionnaire_version,
        scoring_config_hash=scored.scoring_config_hash,
        answers=[{"item_id": k, "value": v} for k, v in answers.items()],
    )
    db.add(assessment)
    db.flush()

    result_row = AssessmentResultRow(
        assessment_id=assessment.id,
        total_score=scored.total_score,
        tier=scored.tier,
        themes=[
            {"theme": t.theme, "label": t.label, "score": t.score, "triggered": t.triggered}
            for t in scored.themes
        ],
        recommended_action_id=scored.recommended_action_id,
        show_support_resources=scored.show_support_resources,
    )
    db.add(result_row)
    db.commit()

    return _to_result_schema(result_row, scored_hash=scored.scoring_config_hash,
                             version=scored.questionnaire_version,
                             min_score=scored.min_score, max_score=scored.max_score)


@router.get("/assessments/{assessment_id}/result", response_model=AssessmentResult)
def get_result(
    assessment_id: str,
    session: AnonymousSession = Depends(get_session),
    db: Session = Depends(get_db),
) -> AssessmentResult:
    assessment = db.get(Assessment, assessment_id)
    if assessment is None or assessment.session_id != session.id:
        raise HTTPException(404, "assessment not found")
    result_row = assessment.result
    if result_row is None:
        raise HTTPException(404, "result not computed")
    config = get_config(assessment.questionnaire_version)
    return _to_result_schema(
        result_row, scored_hash=assessment.scoring_config_hash,
        version=assessment.questionnaire_version,
        min_score=config.min_score, max_score=config.max_score,
    )


def _to_result_schema(
    row: AssessmentResultRow, *, scored_hash: str, version: str, min_score: int, max_score: int
) -> AssessmentResult:
    action = catalogue.get_action(row.recommended_action_id)
    return AssessmentResult(
        assessment_id=row.assessment_id,
        questionnaire_version=version,
        scoring_config_hash=scored_hash,
        total_score=row.total_score,
        min_score=min_score,
        max_score=max_score,
        tier=AssessmentTier(row.tier),
        themes=[ThemeScore(**t) for t in row.themes],
        recommended_action=RecommendedAction(
            action_id=action.action_id,
            title=action.title,
            reframe=action.reframe,
            action=action.action,
            why_it_works=action.why_it_works,
        ),
        show_support_resources=row.show_support_resources,
        narrative=row.narrative,
        created_at=row.created_at,
    )
