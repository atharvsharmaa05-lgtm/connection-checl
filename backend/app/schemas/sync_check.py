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


class SyncCheckSubmission(BaseModel):
    """Either a landmark series (server scores it) or a client-computed score."""

    frames: list[LandmarkFrame] | None = None
    client_score: float | None = Field(default=None, ge=0, le=100)


class SyncCheckResult(BaseModel):
    sync_session_id: str
    score: float
    quality_ok: bool
    quality_note: str | None = None
    badge_awarded: bool
    badge_name: str | None = None
