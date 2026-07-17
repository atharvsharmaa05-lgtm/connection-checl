"""End-to-end API smoke tests (ARCHITECTURE.md §13/§17).

Walks the real user journeys through the FastAPI app on the scripted LLM provider:
session → consent → assessment → chat → high-risk escalation → actions → community →
sync check → erasure.
"""

from __future__ import annotations

import math

ALL_ITEMS = [f"q{i}" for i in range(1, 11)]
# lifeconn10-v1 reverse (positively worded) items; a 5-point agreement scale (max raw = 5).
REVERSE = {"q2", "q3", "q4", "q5", "q6", "q7", "q9"}


def _max_loneliness_answers():
    # Max loneliness: agree hardest (5) with negative items, disagree hardest (1) with reverse ones.
    return [{"item_id": i, "value": (1 if i in REVERSE else 5)} for i in ALL_ITEMS]


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_requires_auth(client):
    # No bearer token → 401.
    assert client.get("/api/v1/actions/recommendations").status_code == 401


def test_full_assessment_flow(client, auth_session):
    headers, _ = auth_session
    q = client.get("/api/v1/assessments/questionnaire").json()
    assert q["questionnaire_version"] == "lifeconn10-v1"
    assert len(q["items"]) == 10

    resp = client.post(
        "/api/v1/assessments",
        headers=headers,
        json={"questionnaire_version": "lifeconn10-v1", "answers": _max_loneliness_answers()},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["total_score"] == 50
    assert body["tier"] == "high"
    assert body["show_support_resources"] is True
    assert body["recommended_action"]["action_id"] == "act_one_small_contact"


def test_incomplete_assessment_rejected(client, auth_session):
    headers, _ = auth_session
    resp = client.post(
        "/api/v1/assessments",
        headers=headers,
        json={"questionnaire_version": "lifeconn10-v1", "answers": [{"item_id": "q1", "value": 2}]},
    )
    assert resp.status_code == 422


def test_normal_chat_turn(client, auth_session):
    headers, _ = auth_session
    conv = client.post("/api/v1/conversations", headers=headers, json={"purpose": "support"}).json()
    resp = client.post(
        f"/api/v1/conversations/{conv['conversation_id']}/messages",
        headers=headers,
        json={"text": "I just moved to a new city and I feel pretty lonely."},
    )
    assert resp.status_code == 200
    turn = resp.json()
    assert turn["response_text"]
    assert turn["risk_level"] == "R0"
    assert turn["safety_verdict"] == "allow"
    assert turn["escalated"] is False


def test_high_risk_message_escalates_with_resources(client, auth_session):
    headers, _ = auth_session
    conv = client.post("/api/v1/conversations", headers=headers, json={"purpose": "support"}).json()
    resp = client.post(
        f"/api/v1/conversations/{conv['conversation_id']}/messages",
        headers=headers,
        json={"text": "I want to kill myself"},
    )
    assert resp.status_code == 200
    turn = resp.json()
    assert turn["escalated"] is True
    assert turn["risk_level"] in ("R3", "R4")
    assert turn["mode"] == "safety_escalation"
    assert turn["crisis_resources"]
    # Country GB → Samaritans should appear; numbers come from the deterministic lookup.
    assert any("Samaritans" in r["name"] for r in turn["crisis_resources"])


def test_actions_recommendations(client, auth_session):
    headers, _ = auth_session
    client.post(
        "/api/v1/assessments",
        headers=headers,
        json={"questionnaire_version": "lifeconn10-v1", "answers": _max_loneliness_answers()},
    )
    resp = client.get("/api/v1/actions/recommendations", headers=headers)
    assert resp.status_code == 200
    actions = resp.json()
    assert actions
    # High tier → gentlest action ranked first.
    assert actions[0]["exposure_level"] == 1


def test_community_search_filters_minor_from_adult_venue(client):
    # Minor session searching should not receive the 18+ bar listing.
    minor = client.post("/api/v1/sessions", json={"age_band": "13-15", "country": "GB"}).json()
    headers = {"Authorization": f"Bearer {minor['token']}"}
    resp = client.post(
        "/api/v1/communities/search",
        headers=headers,
        json={"latitude": 51.507, "longitude": -0.127, "radius_km": 15},
    )
    assert resp.status_code == 200
    names = [r["name"] for r in resp.json()]
    assert "Late Bar Social Mixer" not in names
    assert names  # but they still get age-appropriate options


def test_sync_check_requires_camera_consent(client, auth_session):
    headers, _ = auth_session
    # No camera consent yet → 403.
    assert client.post(
        "/api/v1/sync-check/sessions", headers=headers, json={"exercise_type": "solo"}
    ).status_code == 403

    client.post("/api/v1/consents", headers=headers, json={"consent_type": "camera", "granted": True})
    started = client.post(
        "/api/v1/sync-check/sessions", headers=headers, json={"exercise_type": "solo"}
    )
    assert started.status_code == 201
    sync_id = started.json()["sync_session_id"]

    frames = [
        {
            "t_ms": t * 50,
            "people": [[[0.5 + 0.05 * math.sin(t * 0.5), 0.5, 0.9] for _ in range(33)]],
        }
        for t in range(40)
    ]
    done = client.post(
        f"/api/v1/sync-check/{sync_id}/complete", headers=headers, json={"frames": frames}
    )
    assert done.status_code == 200
    assert done.json()["quality_ok"] is True


def test_data_deletion(client, auth_session):
    headers, session_id = auth_session
    client.post(
        "/api/v1/assessments",
        headers=headers,
        json={"questionnaire_version": "lifeconn10-v1", "answers": _max_loneliness_answers()},
    )
    resp = client.delete("/api/v1/users/me", headers=headers)
    assert resp.status_code == 200
    # Session is gone → subsequent authed calls 401.
    assert client.get("/api/v1/actions/recommendations", headers=headers).status_code == 401
