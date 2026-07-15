"""Session & consent API schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.core.policy import AgeBand, ConsentType


class SessionStartRequest(BaseModel):
    age_band: AgeBand | None = None
    country: str | None = Field(default=None, description="ISO country code; coarse only")
    language: str = "en"


class SessionResponse(BaseModel):
    session_id: str
    token: str
    age_band: AgeBand
    policy_pack: str
    created_at: datetime
    expires_at: datetime


class ConsentRequest(BaseModel):
    consent_type: ConsentType
    granted: bool = True
    policy_version: str = "v1"


class ConsentState(BaseModel):
    consent_type: ConsentType
    granted: bool
    policy_version: str
    updated_at: datetime
