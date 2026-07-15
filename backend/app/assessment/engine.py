"""The deterministic assessment engine (ARCHITECTURE.md §4).

A pure function of (questionnaire_version, answers) → result. No I/O, no randomness, no model
calls. This is the crown-jewel invariant of the whole product: same answers ⇒ same result,
today, tomorrow, and in an audit. The LLM never runs here.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.assessment import catalogue
from app.assessment.configs import QuestionnaireConfig, get_config


@dataclass(frozen=True)
class ThemeResult:
    theme: str
    label: str
    score: float       # mean adjusted 1..4 score across the theme's items
    triggered: bool


@dataclass(frozen=True)
class ScoredAssessment:
    questionnaire_version: str
    scoring_config_hash: str
    total_score: int
    min_score: int
    max_score: int
    tier: str
    show_support_resources: bool
    themes: list[ThemeResult]
    recommended_action_id: str


def _adjusted_value(raw: int, reverse: bool, anchor_min: int, anchor_max: int) -> int:
    """Reverse scoring: a positively worded item is inverted (5 - raw on a 1..4 scale)."""
    if reverse:
        return (anchor_min + anchor_max) - raw
    return raw


def score(version: str, answers: dict[str, int]) -> ScoredAssessment:
    """Score a complete answer set. Raises ValueError on incomplete/invalid input —
    no silent imputation (ARCHITECTURE.md §4)."""
    config = get_config(version)
    return _score_with_config(config, answers)


def _score_with_config(config: QuestionnaireConfig, answers: dict[str, int]) -> ScoredAssessment:
    anchor_values = [a.value for a in config.anchors]
    anchor_min, anchor_max = min(anchor_values), max(anchor_values)
    valid = set(anchor_values)

    expected_items = {item.item_id for item in config.items}
    provided_items = set(answers)
    if provided_items != expected_items:
        missing = expected_items - provided_items
        extra = provided_items - expected_items
        raise ValueError(f"incomplete answer set (missing={sorted(missing)} extra={sorted(extra)})")
    for item_id, raw in answers.items():
        if raw not in valid:
            raise ValueError(f"answer for {item_id}={raw} outside anchor range {sorted(valid)}")

    # --- Total (after reverse handling) ---
    adjusted: dict[str, int] = {}
    for item in config.items:
        adjusted[item.item_id] = _adjusted_value(
            answers[item.item_id], item.reverse_scored, anchor_min, anchor_max
        )
    total = sum(adjusted.values())

    # --- Tier assignment ---
    tier_band = next(b for b in config.tiers if b.min_score <= total <= b.max_score)

    # --- Theme extraction (deterministic, explainable) ---
    theme_results: list[ThemeResult] = []
    for theme in config.themes:
        member_scores = [
            adjusted[item.item_id] for item in config.items if theme.theme in item.themes
        ]
        mean = sum(member_scores) / len(member_scores) if member_scores else 0.0
        theme_results.append(
            ThemeResult(
                theme=theme.theme,
                label=theme.label,
                score=round(mean, 3),
                triggered=mean >= theme.trigger_threshold,
            )
        )
    # Rank by score desc, stable by declaration order for ties.
    ranked = sorted(theme_results, key=lambda t: -t.score)

    # --- Recommended next action (decision table: tier × top triggered theme) ---
    action_id = _select_action(config, tier_band.tier, ranked)

    return ScoredAssessment(
        questionnaire_version=config.questionnaire_version,
        scoring_config_hash=config.config_hash,
        total_score=total,
        min_score=config.min_score,
        max_score=config.max_score,
        tier=tier_band.tier,
        show_support_resources=tier_band.show_support_resources,
        themes=ranked,
        recommended_action_id=action_id,
    )


def _select_action(config: QuestionnaireConfig, tier: str, ranked: list[ThemeResult]) -> str:
    top_triggered = next((t.theme for t in ranked if t.triggered), None)
    if top_triggered:
        key = f"{tier}:{top_triggered}"
        if key in config.action_map:
            return _validated(config.action_map[key])
    wildcard = f"{tier}:*"
    if wildcard in config.action_map:
        return _validated(config.action_map[wildcard])
    return _validated(config.default_action_id)


def _validated(action_id: str) -> str:
    # The decision table may only reference real catalogue actions — caught at scoring time,
    # not at generation time.
    if not catalogue.exists(action_id):
        raise ValueError(f"config references unknown catalogue action: {action_id}")
    return action_id
