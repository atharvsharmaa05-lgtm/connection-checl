"""Sync Check schemas.

Raw video never leaves the device. The client streams pose LANDMARKS (or a locally computed
score) only. See ARCHITECTURE.md §11.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class SyncCheckStartRequest(BaseModel):
    exercise_type: str = Field(default="mirror", description="'mirror' | 'imitation' | 'solo'")


class SyncCheckSession(BaseModel):
    sync_session_id: str
    exercise_type: str
    # Config the browser uses to run MediaPipe locally.
    target_fps: int
    min_landmark_confidence: float
    duration_seconds: int


class LandmarkFrame(BaseModel):
    """One frame of pose landmarks. 33 keypoints (MediaPipe Pose)."""

    t_ms: int
    # Two people in booth mode → two skeletons; solo → one.
    people: list[list[list[float]]] = Field(
        description="people[person][keypoint] = [x, y, visibility]"
    )


class SyncMetricsIn(BaseModel):
    """Aggregated, non-identifying movement metrics computed on-device. No landmarks, no video.

    Feeds the neutral movement summary only; every field is optional so an older client still
    works. Values are normalised 0..1 where noted.
    """

    people: int | None = Field(default=None, ge=0, le=8)
    duration_seconds: int | None = Field(default=None, ge=0, le=600)
    head_movement: float | None = Field(default=None, ge=0, le=1)
    gesture_activity: float | None = Field(default=None, ge=0, le=1)
    detection_quality: float | None = Field(default=None, ge=0, le=1)
    timing_alignment: float | None = Field(default=None, ge=-1, le=1)
    rhythm_change: str | None = Field(
        default=None, description="'more_consistent' | 'less_consistent' | 'steady'"
    )


class SyncCheckSubmission(BaseModel):
    """Either a landmark series (server scores it) or a client-computed score, plus optional
    aggregate movement metrics for the neutral summary."""

    frames: list[LandmarkFrame] | None = None
    client_score: float | None = Field(default=None, ge=0, le=100)
    metrics: SyncMetricsIn | None = None


class SyncCheckResult(BaseModel):
    sync_session_id: str
    score: float
    quality_ok: bool
    quality_note: str | None = None
    badge_awarded: bool
    badge_name: str | None = None
    # Short, neutral movement recap (model-phrased when a provider is configured, else templated).
    summary: str | None = None
