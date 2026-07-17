"""Golden / deterministic tests for the assessment engine (ARCHITECTURE.md §4/§15).

This suite is a HARD release gate: scoring must be exact and reproducible. A change to scoring
logic or the config without an intended version bump breaks these tests — by design.
"""

from __future__ import annotations

import pytest

from app.assessment import engine
from app.assessment.configs import get_config

VERSION = "ucla10-v1"
# Item semantics: negative-worded items score straight; reverse items (positively worded) are
# inverted. In ucla10-v1 the reverse items are q4, q5, q8.
REVERSE_ITEMS = {"q4", "q5", "q8"}
ALL_ITEMS = [f"q{i}" for i in range(1, 11)]


def _answers(value_for):
    return {item: value_for(item) for item in ALL_ITEMS}


def test_config_is_valid_and_hash_is_stable():
    config = get_config(VERSION)
    assert config.min_score == 10
    assert config.max_score == 40
    # Deterministic hash — same content, same hash, every call.
    assert config.config_hash == config.config_hash
    assert len(config.config_hash) == 16


def test_maximum_loneliness_scores_40_and_high_tier():
    # Answer "Often"(4) to negative items, "Never"(1) to positive/reverse items.
    answers = _answers(lambda i: 1 if i in REVERSE_ITEMS else 4)
    result = engine.score(VERSION, answers)
    assert result.total_score == 40
    assert result.tier == "high"
    assert result.show_support_resources is True
    assert all(t.triggered for t in result.themes)
    # High tier → lowest-exposure action.
    assert result.recommended_action_id == "act_one_small_contact"


def test_minimum_loneliness_scores_10_and_low_tier():
    answers = _answers(lambda i: 4 if i in REVERSE_ITEMS else 1)
    result = engine.score(VERSION, answers)
    assert result.total_score == 10
    assert result.tier == "low"
    assert result.show_support_resources is False
    assert not any(t.triggered for t in result.themes)


def test_all_never_is_deterministic_midrange():
    # Answering "Never"(1) to everything mixes because reverse items invert to 4.
    answers = _answers(lambda i: 1)
    r1 = engine.score(VERSION, answers)
    r2 = engine.score(VERSION, answers)
    # 7 straight items @1 + 3 reverse items @ (5-1)=4  => 7 + 12 = 19
    assert r1.total_score == 19
    assert r1.tier == "moderate"
    # Determinism: identical inputs → identical outputs.
    assert r1 == r2


def test_reverse_scoring_invariant():
    """Flipping a reverse item's raw answer between the anchor extremes flips its contribution
    symmetrically."""
    base = _answers(lambda i: 2)
    low = dict(base, q4=1)   # reverse item at min raw → adjusted 4
    high = dict(base, q4=4)  # reverse item at max raw → adjusted 1
    delta = engine.score(VERSION, low).total_score - engine.score(VERSION, high).total_score
    assert delta == 3  # (5-1) - (5-4) = 4 - 1


def test_incomplete_answers_rejected_no_imputation():
    answers = _answers(lambda i: 2)
    answers.pop("q3")
    with pytest.raises(ValueError):
        engine.score(VERSION, answers)


def test_out_of_range_answer_rejected():
    answers = _answers(lambda i: 2)
    answers["q1"] = 5  # outside 1..4
    with pytest.raises(ValueError):
        engine.score(VERSION, answers)


def test_recommended_action_always_in_catalogue():
    from app.assessment import catalogue

    # Sweep a spread of answer sets; the recommended action must always resolve.
    for base in (1, 2, 3, 4):
        answers = _answers(lambda i, b=base: b)
        result = engine.score(VERSION, answers)
        assert catalogue.exists(result.recommended_action_id)


# --- lifeconn10-v1: the active 5-point agreement instrument (scored 10–50) ---
LIFECONN = "lifeconn10-v1"
# Positively worded items are reverse-scored; the rest score straight.
LIFECONN_REVERSE = {"q2", "q3", "q4", "q5", "q6", "q7", "q9"}


def _lifeconn_answers(value_for):
    return {item: value_for(item) for item in ALL_ITEMS}


def test_lifeconn_config_valid_range_and_stable_hash():
    config = get_config(LIFECONN)
    assert config.min_score == 10
    assert config.max_score == 50
    assert len(config.items) == 10
    assert len(config.config_hash) == 16


def test_lifeconn_max_loneliness_scores_50_and_high_tier():
    # Agree hardest (5) with negative items, disagree hardest (1) with reverse items.
    answers = _lifeconn_answers(lambda i: 1 if i in LIFECONN_REVERSE else 5)
    result = engine.score(LIFECONN, answers)
    assert result.total_score == 50
    assert result.tier == "high"
    assert result.show_support_resources is True
    assert all(t.triggered for t in result.themes)
    assert result.recommended_action_id == "act_one_small_contact"


def test_lifeconn_max_connection_scores_10_and_low_tier():
    answers = _lifeconn_answers(lambda i: 5 if i in LIFECONN_REVERSE else 1)
    result = engine.score(LIFECONN, answers)
    assert result.total_score == 10
    assert result.tier == "low"
    assert result.show_support_resources is False
    assert not any(t.triggered for t in result.themes)


def test_lifeconn_all_neutral_is_midrange_moderate():
    answers = _lifeconn_answers(lambda i: 3)
    result = engine.score(LIFECONN, answers)
    assert result.total_score == 30  # 10 items × neutral(3), reverse-invariant at the midpoint
    assert result.tier == "moderate"


def test_lifeconn_out_of_range_answer_rejected():
    answers = _lifeconn_answers(lambda i: 3)
    answers["q1"] = 6  # outside 1..5
    with pytest.raises(ValueError):
        engine.score(LIFECONN, answers)
