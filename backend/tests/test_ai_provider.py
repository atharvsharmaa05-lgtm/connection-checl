"""LLM provider / gateway tests (ARCHITECTURE.md §3, spec §17 "AI").

Groq is exercised with a MOCKED client — these tests never need a real GROQ_API_KEY or network.
They lock in the provider abstraction: selection by config, a clean error on misconfiguration,
structured-output parsing, and the gateway's repair/fallback behaviour on bad model output.
"""

from __future__ import annotations

import asyncio

import pytest

from app.ai.gateway import LLMGateway
from app.ai.providers import GenerationContext, GroqProvider, ScriptedProvider
from app.core.config import Settings
from app.schemas.conversation import ModelTurn
from app.schemas.enums import ConversationMode


def _ctx(mode: ConversationMode = ConversationMode.REFLECTIVE_LISTENING) -> GenerationContext:
    return GenerationContext(
        mode=mode,
        user_text="I want to text my old friend but I feel like they forgot me",
        age_band="25-39",
        tier=None,
        themes=[],
        catalogue_ids=["act_one_small_contact"],
        rag_snippets=[],
        history=[],
    )


class _FakeGroqClient:
    """Stands in for groq.AsyncGroq — records the request and returns canned JSON content."""

    def __init__(self, content: str) -> None:
        self._content = content
        self.last_kwargs: dict | None = None
        self.chat = self  # so client.chat.completions works
        self.completions = self

    async def create(self, **kwargs):
        self.last_kwargs = kwargs
        msg = type("M", (), {"content": self._content})
        choice = type("C", (), {"message": msg})
        return type("R", (), {"choices": [choice]})


_VALID_JSON = (
    '{"response_text":"Reaching out sounds kind. Most people are glad to hear from an old '
    'friend.","detected_intent":"seeking_connection","conversation_mode":"reflective_listening",'
    '"emotional_intensity":"moderate","risk_assessment":"R0","suggested_offline_action":null,'
    '"follow_up_question":"What would you want to say first?","escalation_flag":false,'
    '"boundary_note":null,"citations":[]}'
)


def _groq_provider_with(content: str) -> GroqProvider:
    p = GroqProvider(api_key="gsk_test_fake", model="llama-3.3-70b-versatile", timeout=5.0)
    p._client = _FakeGroqClient(content)  # swap the real SDK client for the fake
    return p


# --- provider selection --------------------------------------------------------------------


def test_gateway_selects_groq_when_key_present():
    gw = LLMGateway(Settings(llm_provider="groq", groq_api_key="gsk_test_fake"))
    assert gw.provider_name == "groq"


def test_gateway_falls_back_to_scripted_without_key():
    # Misconfiguration (provider=groq, no key) must stay runnable via the scripted provider.
    gw = LLMGateway(Settings(llm_provider="groq", groq_api_key=""))
    assert gw.provider_name == "scripted"


def test_bare_env_aliases_are_honored(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_from_bare_env")
    monkeypatch.setenv("GROQ_MODEL", "llama-3.1-8b-instant")
    s = Settings(llm_provider="groq")
    assert s.groq_api_key == "gsk_from_bare_env"
    assert s.groq_model == "llama-3.1-8b-instant"


def test_groq_provider_requires_key():
    with pytest.raises(ValueError):
        GroqProvider(api_key="", model="x", timeout=5.0)


# --- structured output ---------------------------------------------------------------------


def test_groq_parses_valid_structured_output():
    p = _groq_provider_with(_VALID_JSON)
    turn = asyncio.run(p.generate(_ctx()))
    assert isinstance(turn, ModelTurn)
    assert turn.conversation_mode == ConversationMode.REFLECTIVE_LISTENING
    assert turn.response_text
    # JSON mode must be requested from Groq.
    assert p._client.last_kwargs["response_format"] == {"type": "json_object"}


def test_groq_invalid_json_raises_and_gateway_falls_back():
    # A provider returning junk raises inside generate(); the gateway swallows it and, after a
    # repair attempt, serves a safe scripted turn — the user never sees a raw failure.
    gw = LLMGateway(Settings(llm_provider="groq", groq_api_key="gsk_test_fake"))
    gw._primary = _groq_provider_with("this is not json at all")
    turn = asyncio.run(gw.generate(_ctx()))
    assert isinstance(turn, ModelTurn)
    assert turn.response_text  # scripted fallback content
    assert turn.conversation_mode == ConversationMode.REFLECTIVE_LISTENING


def test_gateway_rejects_invented_action_id():
    # suggested_offline_action must reference the catalogue; invention is a validation failure.
    bad = _VALID_JSON.replace('"suggested_offline_action":null', '"suggested_offline_action":"act_made_up"')
    gw = LLMGateway(Settings(llm_provider="groq", groq_api_key="gsk_test_fake"))
    gw._primary = _groq_provider_with(bad)
    turn = asyncio.run(gw.generate(_ctx()))
    # Fell back to scripted, which never invents an unknown id.
    from app.assessment import catalogue

    assert turn.suggested_offline_action is None or catalogue.exists(turn.suggested_offline_action)


def test_scripted_provider_always_valid_for_every_mode():
    sp = ScriptedProvider()
    for mode in ConversationMode:
        turn = asyncio.run(sp.generate(_ctx(mode)))
        assert isinstance(turn, ModelTurn)
        assert turn.response_text
