"""LLM gateway — the single chokepoint for all generative calls (ARCHITECTURE.md §3).

Responsibilities:
  * pick the provider from settings (scripted / openai_compatible);
  * validate the structured output (Pydantic ModelTurn);
  * enforce that ``suggested_offline_action`` references a real catalogue id (invention =
    validation failure);
  * enforce that the echoed mode matches the assigned mode;
  * on any failure: one repair attempt, then a safe scripted fallback. The user never sees a
    raw model failure.
"""

from __future__ import annotations

import logging

from app.ai.providers import (
    GenerationContext,
    GroqProvider,
    LLMProvider,
    OpenAICompatibleProvider,
    ScriptedProvider,
)
from app.assessment import catalogue
from app.core.config import Settings, get_settings
from app.schemas.conversation import ModelTurn
from app.schemas.enums import ConversationMode

log = logging.getLogger("cc.gateway")


class LLMGateway:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._scripted = ScriptedProvider()
        self._primary: LLMProvider = self._build_primary()

    def _build_primary(self) -> LLMProvider:
        s = self._settings
        if s.llm_provider == "groq":
            if not s.groq_api_key:
                # Clean configuration error (logged, not fake data): the operator asked for Groq
                # but gave no key. We keep the app runnable by using scripted replies and say so.
                log.error(
                    "CC_LLM_PROVIDER=groq but no CC_GROQ_API_KEY/GROQ_API_KEY is set. "
                    "Falling back to scripted replies. Add a key from https://console.groq.com "
                    "to enable real AI conversation."
                )
                return self._scripted
            log.info("LLM provider: groq (model=%s)", s.groq_model)
            return GroqProvider(
                api_key=s.groq_api_key,
                model=s.groq_model,
                timeout=s.llm_timeout_seconds,
            )
        if s.llm_provider == "openai_compatible" and s.llm_base_url and s.llm_api_key:
            return OpenAICompatibleProvider(
                base_url=s.llm_base_url,
                api_key=s.llm_api_key,
                model=s.llm_model,
                timeout=s.llm_timeout_seconds,
            )
        return self._scripted

    @property
    def provider_name(self) -> str:
        return self._primary.name

    async def generate(self, ctx: GenerationContext) -> ModelTurn:
        turn = await self._try_provider(self._primary, ctx)
        if turn is not None and self._is_valid(turn, ctx.mode):
            return turn

        # Repair attempt (same provider), then scripted fallback.
        if self._primary is not self._scripted:
            turn = await self._try_provider(self._primary, ctx)
            if turn is not None and self._is_valid(turn, ctx.mode):
                return turn
            log.warning("primary provider failed validation twice; using scripted fallback")

        if self._settings.llm_fallback_to_scripted or self._primary is self._scripted:
            turn = await self._scripted.generate(ctx)
            return self._sanitise(turn, ctx.mode)

        raise RuntimeError("LLM generation failed and fallback is disabled")

    async def summarize(self, system: str, user: str) -> str:
        """Plain-text completion via the active provider. Returns "" if the provider has no
        live model or errors — callers fall back to a deterministic template."""
        try:
            return await self._primary.summarize(system, user)
        except Exception as exc:  # noqa: BLE001 — network/provider errors fall back
            log.warning("summarize failed on %s: %s", self._primary.name, exc)
            return ""

    async def _try_provider(self, provider: LLMProvider, ctx: GenerationContext) -> ModelTurn | None:
        try:
            return await provider.generate(ctx)
        except Exception as exc:  # noqa: BLE001 — provider/network/parse failures all fall back
            log.warning("provider %s raised: %s", provider.name, exc)
            return None

    def _is_valid(self, turn: ModelTurn, assigned_mode: ConversationMode) -> bool:
        # Invented action id → invalid.
        if turn.suggested_offline_action and not catalogue.exists(turn.suggested_offline_action):
            log.warning("model suggested unknown action id: %s", turn.suggested_offline_action)
            return False
        # Echoed mode must match the assigned mode (safety-forced modes especially).
        if turn.conversation_mode != assigned_mode:
            log.info("model mode %s != assigned %s", turn.conversation_mode, assigned_mode)
            return False
        return True

    def _sanitise(self, turn: ModelTurn, assigned_mode: ConversationMode) -> ModelTurn:
        """Force the scripted fallback into a guaranteed-valid shape."""
        data = turn.model_dump()
        data["conversation_mode"] = assigned_mode
        if data.get("suggested_offline_action") and not catalogue.exists(
            data["suggested_offline_action"]
        ):
            data["suggested_offline_action"] = None
        return ModelTurn.model_validate(data)
