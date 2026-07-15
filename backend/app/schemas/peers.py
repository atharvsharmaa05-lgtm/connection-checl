"""Peer-connection schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class PeerJoinRequest(BaseModel):
    handle: str = Field(min_length=1, max_length=40)
    interests: list[str] = Field(default_factory=list, max_length=8)
    comfort_level: str | None = None
    latitude: float
    longitude: float


class PeerPresenceOut(BaseModel):
    peer_id: str
    handle: str
    # Your OWN fuzzy point, echoed back so the client can render it.
    approx_lat: float
    approx_lon: float
    active: bool


class NearbyPeerOut(BaseModel):
    peer_id: str
    handle: str
    interests: list[str]
    shared_interests: list[str]
    approx_lat: float
    approx_lon: float
    distance_km: float
    band: str


class WaveOut(BaseModel):
    wave_id: str
    from_handle: str
    status: str
    match_id: str | None = None


class MatchOut(BaseModel):
    match_id: str
    peer_handle: str


class PeerMessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class PeerMessageOut(BaseModel):
    message_id: str | None
    match_id: str
    from_me: bool
    text: str
    created_at: datetime | None = None
    # Set when the safety pipeline blocked or redirected the message.
    blocked: bool = False
    notice: str | None = None
    crisis_resources: list | None = None
