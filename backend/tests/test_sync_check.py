"""Sync Check scoring tests (ARCHITECTURE.md §11).

Deterministic scoring over synthetic landmark series. Verifies that synchronised movement
scores higher than desynchronised, that the quality gate refuses poor input rather than
fabricating a score, and that a client-computed score is honoured.
"""

from __future__ import annotations

import math

from app.schemas.sync_check import LandmarkFrame
from app.sync_check import scoring

_NUM_KEYPOINTS = 33


def _skeleton(offset: float, vis: float = 0.9):
    # All keypoints share the same offset so movement energy tracks `offset`.
    return [[0.5 + offset, 0.5 + offset, vis] for _ in range(_NUM_KEYPOINTS)]


def _frames(fn_a, fn_b=None, n: int = 40):
    out = []
    for t in range(n):
        people = [_skeleton(fn_a(t))]
        if fn_b is not None:
            people.append(_skeleton(fn_b(t)))
        out.append(LandmarkFrame(t_ms=t * 50, people=people))
    return out


def test_synchronised_movement_scores_high():
    move = lambda t: 0.1 * math.sin(t * 0.5)
    frames = _frames(move, move)  # identical motion
    result = scoring.score_two_person(frames)
    assert result.quality_ok is True
    assert result.score >= 80.0


def test_desynchronised_movement_scores_lower_than_synchronised():
    synced = scoring.score_two_person(
        _frames(lambda t: 0.1 * math.sin(t * 0.5), lambda t: 0.1 * math.sin(t * 0.5))
    ).score
    desynced = scoring.score_two_person(
        _frames(lambda t: 0.1 * math.sin(t * 0.5), lambda t: 0.1 * math.sin(t * 1.7 + 2.0))
    ).score
    assert desynced < synced


def test_quality_gate_rejects_too_few_frames():
    result = scoring.score_two_person(_frames(lambda t: 0.1 * t, n=5))
    assert result.quality_ok is False
    assert result.score == 0.0


def test_missing_second_person_falls_back_gracefully():
    frames = _frames(lambda t: 0.1 * math.sin(t))  # one person only
    result = scoring.score_two_person(frames)
    assert result.quality_ok is False
    assert "solo" in (result.quality_note or "")


def test_solo_mode_scores():
    frames = _frames(lambda t: 0.05 * math.sin(t * 0.5))
    result = scoring.score_solo(frames)
    assert result.quality_ok is True
    assert 0.0 <= result.score <= 100.0


def test_client_score_passthrough():
    result = scoring.score_submission("mirror", frames=None, client_score=72.5)
    assert result.quality_ok is True
    assert result.score == 72.5


def test_badge_rewards_completion_not_just_high_score():
    high = scoring.SyncScore(90.0, True)
    low = scoring.SyncScore(20.0, True)
    bad = scoring.SyncScore(0.0, False)
    assert scoring.badge_for(high) == "In Sync"
    assert scoring.badge_for(low) == "Showed Up"  # showing up still earns a badge
    assert scoring.badge_for(bad) is None
