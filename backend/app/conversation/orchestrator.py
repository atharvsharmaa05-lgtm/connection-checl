"""Conversation orchestrator (ARCHITECTURE.md §5).

Deterministic Python decides the mode; the LLM only generates within it. The mode policy is
strictly ordered — safety first, always:

  1. risk >= R3            → safety_escalation (unconditional; nothing else can fire)
  2. explicit user choice  → honour it (role-play, drafting) if the policy pack allows
  3. sticky continuation   → stay in the current mode (e.g. mid role-play) unless risk rose
  4. intent classifier     → accept only if allowed for (age band, mode history)
  5. default               → reflective_listening

Then: RAG retrieve → gateway generate (validated ModelTurn) → safety post-pipeline → the
client-facing AssistantTurn. The model's advisory risk can only ESCALATE the verdict.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.ai.gateway import LLMGateway
from app.ai.providers import GenerationContext
from app.ai.rag import retriever
from app.assessment import catalogue
from app.conversation import intent as intent_mod
from app.core.config import Settings, get_settings
from app.core.policy import PolicyPack
from app.safety.pipeline import PreSafetyResult, SafetyPipeline
from app.schemas.conversation import ModelTurn
from app.schemas.enums import ConversationMode, RiskLevel, SafetyVerdict


@dataclass
class ConversationContext:
    """The state the orchestrator needs for one turn. Owned by Python, not the model."""

    age_band: str
    policy: PolicyPack
    country: str | None
    tier: str | None = None
    themes: list[str] = field(default_factory=list)
    history: list[dict[str, str]] = field(default_factory=list)
    sticky_mode: ConversationMode | None = None
    explicit_mode: ConversationMode | None = None
    message_count: int = 0


@dataclass
class TurnOutcome:
    response_text: str
    mode: ConversationMode
    risk_level: RiskLevel
    verdict: SafetyVerdict
    suggested_action_id: str | None
    follow_up_question: str | None
    escalated: bool
    crisis_resources: list  # list[CrisisResource]
    pre: PreSafetyResult
    model_turn: ModelTurn | None
    budget_warning: str | None
    created_at: datetime


def select_mode(pre: PreSafetyResult, ctx: ConversationContext) -> ConversationMode:
    """The ordered mode policy. Pure and unit-testable."""
    # 1. Safety overrides everything.
    if pre.risk_level.rank >= RiskLevel.R3.rank:
        return ConversationMode.SAFETY_ESCALATION

    # 2. Explicit user selection, if the policy pack permits the mode.
    if ctx.explicit_mode and ctx.explicit_mode.value in ctx.policy.allowed_modes:
        return ctx.explicit_mode

    # 3. Sticky continuation (e.g. stay in role-play) — but never sticky into escalation.
    if ctx.sticky_mode and ctx.sticky_mode != ConversationMode.SAFETY_ESCALATION:
        return ctx.sticky_mode

    # 4. Intent-classifier suggestion, gated by the policy pack.
    suggestion = intent_mod.classify(pre.redacted_text)
    if suggestion.value in ctx.policy.allowed_modes:
        return suggestion

    # 5. Default.
    return ConversationMode.REFLECTIVE_LISTENING


class ConversationOrchestrator:
    def __init__(
        self,
        gateway: LLMGateway | None = None,
        safety: SafetyPipeline | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._gateway = gateway or LLMGateway(self._settings)
        self._safety = safety or SafetyPipeline()

    async def handle_turn(self, user_text: str, ctx: ConversationContext) -> TurnOutcome:
        # --- PRE-safety (redaction, moderation, crisis, injection) ---
        pre = self._safety.pre_generation(user_text, ctx.policy, ctx.country)

        mode = select_mode(pre, ctx)

        # --- Retrieval (mandatory filters applied inside) ---
        doc_types = None
        if mode == ConversationMode.COGNITIVE_REFRAMING:
            doc_types = ("education",)
        snippets = [
            c.text
            for c in retriever.retrieve(
                pre.redacted_text,
                age_band=ctx.age_band,
                country=ctx.country,
                doc_types=doc_types,
            )
        ]
        citations = [
            c.chunk_id
            for c in retriever.retrieve(
                pre.redacted_text, age_band=ctx.age_band, country=ctx.country, doc_types=doc_types
            )
        ]

        catalogue_ids = self._eligible_actions(ctx)

        # --- Generation (structured, validated) ---
        gen_ctx = GenerationContext(
            mode=mode,
            user_text=pre.redacted_text,
            age_band=ctx.age_band,
            tier=ctx.tier,
            themes=ctx.themes,
            catalogue_ids=catalogue_ids,
            rag_snippets=snippets,
            history=ctx.history,
        )
        model_turn = await self._gateway.generate(gen_ctx)
        if not model_turn.citations:
            model_turn = model_turn.model_copy(update={"citations": citations})

        # --- POST-safety (boundary/claim/dependency; risk can only escalate) ---
        post = self._safety.post_generation(
            model_turn.response_text,
            pre,
            ctx.policy,
            ctx.country,
            model_escalation_flag=model_turn.escalation_flag,
            model_risk=model_turn.risk_assessment,
        )

        budget_warning = self._budget_warning(ctx.message_count)

        return TurnOutcome(
            response_text=post.text,
            mode=mode,
            risk_level=post.risk_level,
            verdict=post.verdict,
            suggested_action_id=model_turn.suggested_offline_action
            if post.verdict in (SafetyVerdict.ALLOW, SafetyVerdict.MODIFY)
            else None,
            follow_up_question=model_turn.follow_up_question
            if post.verdict in (SafetyVerdict.ALLOW, SafetyVerdict.MODIFY)
            else None,
            escalated=post.verdict == SafetyVerdict.ESCALATE,
            crisis_resources=post.crisis_resources,
            pre=pre,
            model_turn=model_turn,
            budget_warning=budget_warning,
            created_at=datetime.now(timezone.utc),
        )

    def _eligible_actions(self, ctx: ConversationContext) -> list[str]:
        """Catalogue action ids the model may suggest, filtered by minor-safety and themes."""
        out = []
        for action in catalogue.all_actions():
            if ctx.policy.is_minor and not action.minor_safe:
                continue
            out.append(action.action_id)
        return out

    def _budget_warning(self, message_count: int) -> str | None:
        """Dependency prevention: warm wind-down as the per-session budget nears."""
        budget = self._settings.session_message_budget
        if message_count >= budget:
            return (
                "We've talked a lot today — that's a good thing. This tool works best as a "
                "springboard into real-world connection, so let's land on one small step you "
                "can take away from the screen."
            )
        if message_count >= int(budget * 0.8):
            return "We've covered a lot. Want to turn some of this into one concrete step?"
        return None
