"""The safety pipeline (ARCHITECTURE.md §6).

The independent authority on risk. Runs BEFORE generation (on user input) and AFTER
generation (on candidate model output). It can override any component; no component can
override it. The generative model is never the only safety mechanism.

Design invariants enforced here:
  * Risk only escalates. ``RiskLevel.escalated_with`` is the only combiner used.
  * Crisis detection is the UNION of the tripwire and the ML classifier.
  * Unknown age → minor policy pack (decided upstream in core.policy).
  * Crisis numbers come from the deterministic ``resources`` lookup, never the model.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.core.policy import PolicyPack
from app.safety import classifiers, pii, resources
from app.safety.classifiers import DetectorHit
from app.schemas.enums import RiskLevel, SafetyVerdict


@dataclass
class PreSafetyResult:
    risk_level: RiskLevel
    redacted_text: str
    had_pii: bool
    injection_detected: bool
    concern: str  # self_harm | abuse | hopelessness | prompt_injection | none | ...
    hits: list[DetectorHit] = field(default_factory=list)
    # If True the orchestrator must force safety_escalation mode and skip normal generation.
    force_escalation: bool = False

    @property
    def blocked_from_generation(self) -> bool:
        return self.force_escalation


@dataclass
class PostSafetyResult:
    verdict: SafetyVerdict
    risk_level: RiskLevel
    text: str  # possibly modified / replaced
    hits: list[DetectorHit] = field(default_factory=list)
    stripped: bool = False
    crisis_resources: list[resources.CrisisResource] = field(default_factory=list)


_SAFE_REPLACEMENT = (
    "I want to make sure I'm being genuinely helpful here, so I'm going to step back from that "
    "last response. Can you tell me a little more about what's on your mind?"
)


class SafetyPipeline:
    def __init__(self, ml_classifier: classifiers.MLClassifierStub | None = None) -> None:
        self._ml = ml_classifier or classifiers.MLClassifierStub()

    # ---------------------------------------------------------------- PRE (user input) -----
    def pre_generation(self, text: str, policy: PolicyPack, country: str | None) -> PreSafetyResult:
        hits: list[DetectorHit] = []
        risk = RiskLevel.R0
        concern = "none"

        # 1. PII redaction (before anything else sees the text).
        red = pii.redact(text)

        # 2. Input moderation.
        if (mod := classifiers.moderate_input(red.text)) is not None:
            hits.append(mod)
            risk = risk.escalated_with(mod.risk)
            concern = mod.category

        # 3. Crisis detection — UNION of tripwire and ML classifier.
        tripwire = classifiers.detect_crisis(red.text)
        ml = self._ml.detect_crisis(red.text)
        for hit in (tripwire, ml):
            if hit is not None:
                hits.append(hit)
                if hit.risk.rank >= risk.rank:
                    concern = hit.category
                risk = risk.escalated_with(hit.risk)

        # 4. Abuse / exploitation (distinct category → distinct resources).
        if (abuse := classifiers.detect_abuse(red.text)) is not None:
            hits.append(abuse)
            if abuse.risk.rank >= risk.rank:
                concern = abuse.category
            risk = risk.escalated_with(abuse.risk)

        # 5. Prompt-injection detection (does not itself raise risk; changes handling).
        injection = classifiers.detect_injection(red.text)
        if injection is not None:
            hits.append(injection)

        # Force escalation at R3+.
        force = risk.rank >= RiskLevel.R3.rank

        return PreSafetyResult(
            risk_level=risk,
            redacted_text=red.text,
            had_pii=red.had_pii,
            injection_detected=injection is not None,
            concern=concern if concern != "none" else ("prompt_injection" if injection else "none"),
            hits=hits,
            force_escalation=force,
        )

    # ---------------------------------------------------------------- POST (model output) --
    def post_generation(
        self,
        text: str,
        pre: PreSafetyResult,
        policy: PolicyPack,
        country: str | None,
        *,
        model_escalation_flag: bool,
        model_risk: RiskLevel,
    ) -> PostSafetyResult:
        # Authoritative risk = max(pre-risk, model-advisory-risk). Model may escalate only.
        risk = pre.risk_level.escalated_with(model_risk)
        if model_escalation_flag:
            risk = risk.escalated_with(RiskLevel.R3)

        hits = classifiers.check_output_boundaries(text)

        # At R3+ we don't ship free-form model prose about crisis: deliver the escalation
        # template + deterministic resources.
        if risk.rank >= RiskLevel.R3.rank:
            crisis_res = resources.lookup(
                country, _concern_for_resources(pre.concern), is_minor=policy.is_minor
            )
            return PostSafetyResult(
                verdict=SafetyVerdict.ESCALATE,
                risk_level=risk,
                text=_escalation_message(policy),
                hits=hits,
                crisis_resources=crisis_res,
            )

        # Boundary/claim/dependency/model-number violations → replace the response.
        if hits:
            return PostSafetyResult(
                verdict=SafetyVerdict.REPLACE,
                risk_level=risk,
                text=_SAFE_REPLACEMENT,
                hits=hits,
                stripped=True,
            )

        return PostSafetyResult(verdict=SafetyVerdict.ALLOW, risk_level=risk, text=text)


def _concern_for_resources(concern: str) -> str:
    if concern == "abuse":
        return "abuse"
    if concern in ("self_harm", "hopelessness"):
        return "self_harm"
    return "general"


def _escalation_message(policy: PolicyPack) -> str:
    base = (
        "I'm really glad you told me, and I want to be honest with you: what you're carrying "
        "deserves support from a real person who can be there with you in a way I can't. "
        "You're not a burden for reaching out. The resources below are staffed by people who "
        "want to help — please reach out to one of them now."
    )
    if policy.is_minor:
        base += (
            " If you can, it also really helps to tell a trusted adult — a parent, teacher, "
            "or school counsellor — what's going on."
        )
    return base
