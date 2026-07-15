"""Test configuration.

Points the DB at a throwaway SQLite file BEFORE any app module is imported (the engine is
bound at import time). Keeps the LLM on the scripted provider so tests are deterministic and
offline.
"""

from __future__ import annotations

import os
import tempfile

# Must be set before importing anything under app.*
_TMP_DB = os.path.join(tempfile.gettempdir(), "cc_test.db")
if os.path.exists(_TMP_DB):
    os.remove(_TMP_DB)
os.environ["CC_DATABASE_URL"] = f"sqlite:///{_TMP_DB}"
os.environ["CC_LLM_PROVIDER"] = "scripted"
os.environ["CC_ENVIRONMENT"] = "dev"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture()
def client():
    # `with` triggers lifespan → init_db() + seed_communities().
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def auth_session(client):
    """Return (headers, session_id) for an adult session."""
    resp = client.post("/api/v1/sessions", json={"age_band": "25-39", "country": "GB"})
    assert resp.status_code == 201
    token = resp.json()["token"]
    return {"Authorization": f"Bearer {token}"}, resp.json()["session_id"]
