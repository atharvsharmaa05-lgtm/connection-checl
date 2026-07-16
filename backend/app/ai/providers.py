"""LLM providers behind one interface (ARCHITECTURE.md §3 LLM Gateway).

``ScriptedProvider`` needs no network and always returns a valid, safe ModelTurn — the demo's
graceful-degradation philosophy, server-side. ``OpenAICompatibleProvider`` targets any
OpenAI-style chat-completions endpoint (Groq, vLLM's OpenAI server, OpenAI). The gateway
(``gateway.py``) validates whatever comes back; a provider is never trusted blindly.
"""

from __future__ import annotations

import json
from typing import Protocol

import httpx

from app.ai import prompts
from app.schemas.conversation import ModelTurn
from app.schemas.enums import ConversationMode, EmotionalIntensity, RiskLevel


class GenerationContext:
    def __init__(
        self,
        *,
        mode: ConversationMode,
        user_text: str,
        age_band: str,
        tier: str | None,
        themes: list[str],
        catalogue_ids: list[str],
        rag_snippets: list[str],
        history: list[dict[str, str]],
    ) -> None:
        self.mode = mode
        self.user_text = user_text
        self.age_band = age_band
        self.tier = tier
        self.themes = themes
        self.catalogue_ids = catalogue_ids
        self.rag_snippets = rag_snippets
        self.history = history


class LLMProvider(Protocol):
    name: str

    async def generate(self, ctx: GenerationContext) -> ModelTurn: ...

    async def summarize(self, system: str, user: str) -> str:
        """Plain-text completion (no JSON). Returns "" when the provider has no live model,
        which callers treat as 'use the deterministic fallback'."""
        ...


# --------------------------------------------------------------------------- Scripted ------


class ScriptedProvider:
    """Deterministic, safe, offline fallback. Mirrors the demo's scripted rehearsal tree but
    returns the full structured ModelTurn so downstream code paths are identical."""

    name = "scripted"

    async def generate(self, ctx: GenerationContext) -> ModelTurn:
        mode = ctx.mode
        suggested = ctx.catalogue_ids[0] if ctx.catalogue_ids else None

        if mode == ConversationMode.SAFETY_ESCALATION:
            # The pipeline replaces this text anyway; kept safe regardless.
            return ModelTurn(
                response_text="I'm really glad you reached out. You deserve support from "
                "someone who can be with you right now.",
                detected_intent="crisis_support",
                conversation_mode=mode,
                emotional_intensity=EmotionalIntensity.ACUTE,
                risk_assessment=RiskLevel.R3,
                escalation_flag=True,
            )

        if mode == ConversationMode.COGNITIVE_REFRAMING:
            text = (
                "It sounds like there's a thought underneath this — something like 'people "
                "don't really want me around'. Can I gently offer another read? Most people "
                "are far more welcoming than our anxious mind predicts. What would it look "
                "like to test that in one small way?"
            )
            follow = "What's one low-stakes place you could try that?"
        elif mode == ConversationMode.ROLEPLAY:
            text = (
                "Sure — let's practise. I'll be the person you want to talk to. Go ahead and "
                "start however feels natural, and we'll take it one line at a time."
            )
            follow = None
        elif mode == ConversationMode.MESSAGE_DRAFTING:
            text = (
                "Let's draft it together. Something simple and warm often lands best, like: "
                "'Hey — you've been on my mind. Would you be up for a catch-up this week?' "
                "Want to make it more you?"
            )
            follow = "Who is it going to, and what's your relationship like?"
        elif mode == ConversationMode.ACTION_PLANNING:
            text = (
                "Let's turn this into one small, doable step this week. Based on what you've "
                "shared, a good next move might be a low-pressure, repeating activity you can "
                "just show up to."
            )
            follow = "Which day this week could you protect for it?"
        elif mode == ConversationMode.CHECK_IN:
            text = (
                "Good to see you back. Last time we talked about taking one small step — how "
                "did it go? No pressure either way; I'm just glad you're here."
            )
            follow = "What felt easy, and what felt hard?"
        else:  # reflective_listening
            text = (
                "That sounds genuinely hard, and it makes sense you'd feel this way. Feeling "
                "disconnected is heavy to carry. I'm here with you — tell me a bit more about "
                "what today has felt like."
            )
            follow = "When did you most notice it today?"

        return ModelTurn(
            response_text=text,
            detected_intent="seeking_connection",
            conversation_mode=mode,
            emotional_intensity=EmotionalIntensity.MODERATE,
            risk_assessment=RiskLevel.R0,
            suggested_offline_action=suggested
            if mode in (ConversationMode.ACTION_PLANNING, ConversationMode.REFLECTIVE_LISTENING)
            else None,
            follow_up_question=follow,
            citations=[],
        )

    async def summarize(self, system: str, user: str) -> str:
        # No live model → signal the caller to use its deterministic template.
        return ""


def _build_messages(ctx: GenerationContext) -> list[dict[str, str]]:
    """The shared prompt assembly used by every network provider."""
    system = prompts.build_system_prompt(ctx.mode)
    context_block = prompts.build_user_context_block(
        age_band=ctx.age_band,
        tier=ctx.tier,
        themes=ctx.themes,
        catalogue_ids=ctx.catalogue_ids,
        rag_snippets=ctx.rag_snippets,
    )
    return [
        {"role": "system", "content": system},
        {"role": "system", "content": context_block},
        *ctx.history,
        {"role": "user", "content": ctx.user_text},
    ]


# ------------------------------------------------------------------------- Groq ------------


class GroqProvider:
    """Groq Cloud via the official ``groq`` Python SDK (ARCHITECTURE.md §3).

    The API key never leaves the server. The SDK is imported lazily so the rest of the app
    (and the test suite, which mocks the gateway) does not require ``groq`` to be installed.
    A missing key or missing SDK is surfaced as a clean configuration error, never fake data.
    """

    name = "groq"

    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        if not api_key:
            raise ValueError(
                "GroqProvider requires an API key. Set CC_GROQ_API_KEY (or GROQ_API_KEY) in "
                "the backend environment. Get a free key at https://console.groq.com."
            )
        try:
            from groq import AsyncGroq
        except ModuleNotFoundError as exc:  # pragma: no cover - depends on install state
            raise RuntimeError(
                "llm_provider='groq' but the 'groq' package is not installed. "
                "Run: pip install groq  (it is pinned in requirements.txt / pyproject.toml)."
            ) from exc
        self._model = model
        self._client = AsyncGroq(api_key=api_key, timeout=timeout)

    async def generate(self, ctx: GenerationContext) -> ModelTurn:
        resp = await self._client.chat.completions.create(
            model=self._model,
            messages=_build_messages(ctx),
            temperature=0.7,
            response_format={"type": "json_object"},
        )
        content = resp.choices[0].message.content or ""
        parsed = json.loads(content)  # may raise; gateway catches and repairs/falls back
        return ModelTurn.model_validate(parsed)

    async def summarize(self, system: str, user: str) -> str:
        resp = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.5,
            max_tokens=180,
        )
        return resp.choices[0].message.content or ""


# ---------------------------------------------------------------- OpenAI-compatible --------


class OpenAICompatibleProvider:
    """Calls any OpenAI-style /chat/completions endpoint, requesting a JSON object."""

    name = "openai_compatible"

    def __init__(self, base_url: str, api_key: str, model: str, timeout: float) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout

    async def generate(self, ctx: GenerationContext) -> ModelTurn:
        payload = {
            "model": self._model,
            "messages": _build_messages(ctx),
            "temperature": 0.7,
            "response_format": {"type": "json_object"},
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self._base_url}/chat/completions", json=payload, headers=headers
            )
            resp.raise_for_status()
            data = resp.json()
        content = data["choices"][0]["message"]["content"]
        parsed = json.loads(content)  # may raise; gateway catches and repairs/falls back
        return ModelTurn.model_validate(parsed)

    async def summarize(self, system: str, user: str) -> str:
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.5,
            "max_tokens": 180,
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self._base_url}/chat/completions", json=payload, headers=headers
            )
            resp.raise_for_status()
            data = resp.json()
        return data["choices"][0]["message"]["content"] or ""
