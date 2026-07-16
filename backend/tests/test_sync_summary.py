"""Sync movement-summary tests (product safety §12).

The summary must NEVER surface a psychological/diagnostic claim, whatever the model returns.
Groq is mocked — no real key or network. Covers: safe passthrough, unsafe filtering, provider
failure, and the no-LLM (scripted) path.
"""

from __future__ import annotations

import asyncio

from app.ai.gateway import LLMGateway
from app.ai.providers import GroqProvider
from app.core.config import Settings
from app.sync_check.summary import (
    deterministic_summary,
    is_safe,
    summarize_movement,
)

TWO_PERSON = {
    "people": 2, "duration_seconds": 60, "head_movement": 0.05, "gesture_activity": 0.06,
    "detection_quality": 0.82, "timing_alignment": 0.61, "rhythm_change": "more_consistent",
}
SOLO = {
    "people": 1, "duration_seconds": 60, "head_movement": 0.01, "gesture_activity": 0.0,
    "detection_quality": 0.8, "rhythm_change": "steady",
}


class _FakeGroqClient:
    def __init__(self, content: str) -> None:
        self._content = content
        self.chat = self
        self.completions = self

    async def create(self, **kwargs):
        msg = type("M", (), {"content": self._content})
        choice = type("C", (), {"message": msg})
        return type("R", (), {"choices": [choice]})


def _gw_groq(content: str) -> LLMGateway:
    gw = LLMGateway(Settings(llm_provider="groq", groq_api_key="gsk_fake"))
    assert isinstance(gw._primary, GroqProvider)
    gw._primary._client = _FakeGroqClient(content)
    return gw


# --- the safety filter itself --------------------------------------------------------------


def test_is_safe_allows_movement_language():
    assert is_safe("Your head and hand movements lined up closely in timing.")


def test_is_safe_blocks_psychological_terms():
    assert not is_safe("You seemed confident and relaxed.")
    assert not is_safe("A bit anxious at first, then calmer.")
    assert not is_safe("Great rapport between you two.")


# --- deterministic template ----------------------------------------------------------------


def test_template_is_neutral_and_nonempty():
    for m in (TWO_PERSON, SOLO):
        s = deterministic_summary(m)
        assert s and is_safe(s)


def test_template_low_quality_flagged():
    m = dict(TWO_PERSON, detection_quality=0.2)
    assert "rough reading" in deterministic_summary(m)


# --- end-to-end summarize_movement ---------------------------------------------------------


def test_safe_model_text_passes_through():
    txt = "Your head moved a fair bit and your gestures were active; your timing lined up more as it went on."
    out = asyncio.run(summarize_movement(TWO_PERSON, _gw_groq(txt)))
    assert out == txt


def test_unsafe_model_text_is_replaced_with_template():
    unsafe = "You looked anxious and shy but grew more confident."
    out = asyncio.run(summarize_movement(TWO_PERSON, _gw_groq(unsafe)))
    assert is_safe(out)
    assert "anxious" not in out and "confident" not in out


def test_scripted_provider_uses_template():
    gw = LLMGateway(Settings(llm_provider="scripted"))
    out = asyncio.run(summarize_movement(SOLO, gw))
    assert out == deterministic_summary(SOLO)


def test_provider_exception_falls_back(monkeypatch):
    gw = LLMGateway(Settings(llm_provider="groq", groq_api_key="gsk_fake"))

    async def boom(*a, **k):
        raise RuntimeError("network down")

    monkeypatch.setattr(gw._primary, "summarize", boom)
    out = asyncio.run(summarize_movement(TWO_PERSON, gw))
    assert is_safe(out) and out == deterministic_summary(TWO_PERSON)
