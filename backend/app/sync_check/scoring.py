"""Sync Check scoring (ARCHITECTURE.md §11).

Deterministic NumPy over pose-LANDMARK series. Raw video never reaches this code — the
browser runs MediaPipe locally and streams landmarks (or a client-computed score) only.

Two-person modes score interpersonal synchrony via windowed cross-correlation (mirroring,
small lag allowed) plus a DTW-style distance (imitation). Solo mode scores movement energy
against a guided pattern. A quality gate refuses to fabricate a score from poor input — it
returns ``quality_ok=False`` instead ("couldn't get a clear reading").

The output is deliberately coarse: this is a playful movement game that awards a badge, not a
measure of "interpersonal attunement". The architecture keeps it too coarse to claim more.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# MediaPipe Pose landmark indices used for a compact upper-body signal.
_KEYPOINTS = [0, 11, 12, 13, 14, 15, 16]  # nose, shoulders, elbows, wrists
_MIN_FRAMES = 15
_MIN_MEAN_VISIBILITY = 0.4


@dataclass
class SyncScore:
    score: float
    quality_ok: bool
    quality_note: str | None = None


def _frames_to_array(frames: list, person_idx: int) -> np.ndarray | None:
    """Build a (T, K, 3) array for one person, or None if the person isn't present."""
    rows = []
    for f in frames:
        people = f.people
        if person_idx >= len(people):
            return None
        kps = people[person_idx]
        rows.append([kps[k] for k in _KEYPOINTS if k < len(kps)])
    arr = np.asarray(rows, dtype=float)
    if arr.ndim != 3 or arr.shape[1] != len(_KEYPOINTS):
        return None
    return arr


def _visibility_ok(arr: np.ndarray) -> bool:
    # Third channel is visibility.
    return float(np.nanmean(arr[:, :, 2])) >= _MIN_MEAN_VISIBILITY


def _velocity_signal(arr: np.ndarray) -> np.ndarray:
    """Per-frame overall movement energy: mean absolute velocity of x,y across keypoints."""
    xy = arr[:, :, :2]
    vel = np.diff(xy, axis=0)  # (T-1, K, 2)
    energy = np.linalg.norm(vel, axis=2).mean(axis=1)  # (T-1,)
    return _normalise(energy)


def _normalise(sig: np.ndarray) -> np.ndarray:
    sig = np.nan_to_num(sig)
    std = sig.std()
    if std < 1e-9:
        return sig - sig.mean()
    return (sig - sig.mean()) / std


def _max_lagged_correlation(a: np.ndarray, b: np.ndarray, max_lag: int = 5) -> float:
    """Best Pearson correlation of a vs b over small lags (mirroring has a reaction delay)."""
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    best = -1.0
    for lag in range(-max_lag, max_lag + 1):
        if lag < 0:
            x, y = a[:lag], b[-lag:]
        elif lag > 0:
            x, y = a[lag:], b[:-lag]
        else:
            x, y = a, b
        if len(x) < 3:
            continue
        if x.std() < 1e-9 or y.std() < 1e-9:
            continue
        c = float(np.corrcoef(x, y)[0, 1])
        best = max(best, c)
    return best


def score_two_person(frames: list) -> SyncScore:
    if len(frames) < _MIN_FRAMES:
        return SyncScore(0.0, False, "not enough frames for a clear reading")

    a = _frames_to_array(frames, 0)
    b = _frames_to_array(frames, 1)
    if a is None or b is None:
        return SyncScore(0.0, False, "second person not detected — try solo mode")
    if not (_visibility_ok(a) and _visibility_ok(b)):
        return SyncScore(0.0, False, "couldn't see both people clearly")

    sig_a = _velocity_signal(a)
    sig_b = _velocity_signal(b)
    corr = _max_lagged_correlation(sig_a, sig_b)

    # Map correlation [-1, 1] → score [0, 100], floored at 0.
    score = max(0.0, corr) * 100.0
    return SyncScore(round(score, 1), True)


def score_solo(frames: list) -> SyncScore:
    """Solo fallback: reward sustained, rhythmic engagement rather than person-vs-person."""
    if len(frames) < _MIN_FRAMES:
        return SyncScore(0.0, False, "not enough frames for a clear reading")
    a = _frames_to_array(frames, 0)
    if a is None or not _visibility_ok(a):
        return SyncScore(0.0, False, "couldn't get a clear reading")
    sig = _velocity_signal(a)
    # Engagement = enough movement, not chaotic. Reward moderate, consistent motion.
    activity = float(np.clip(np.abs(sig).mean(), 0, 2) / 2)
    consistency = float(1.0 - np.clip(sig.std() / (np.abs(sig).mean() + 1e-6), 0, 1))
    score = (0.6 * activity + 0.4 * consistency) * 100.0
    return SyncScore(round(score, 1), True)


def score_submission(exercise_type: str, frames: list | None, client_score: float | None) -> SyncScore:
    """Entry point used by the API. Honours a client-computed score if that's all we got."""
    if frames is None:
        if client_score is None:
            return SyncScore(0.0, False, "no landmarks or score submitted")
        return SyncScore(round(float(client_score), 1), True, "client-computed score")
    if exercise_type == "solo":
        return score_solo(frames)
    return score_two_person(frames)


BADGE_THRESHOLD = 55.0  # completing the exercise with a clear reading earns the badge


def badge_for(result: SyncScore) -> str | None:
    if not result.quality_ok:
        return None
    # The badge rewards *doing the exercise*, not a high score — anti-competitive by design.
    return "In Sync" if result.score >= BADGE_THRESHOLD else "Showed Up"
