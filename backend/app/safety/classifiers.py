"""Risk detectors: crisis, abuse, moderation, prompt-injection (ARCHITECTURE.md §6).

Two independent crisis detectors are combined by UNION (ambiguity resolves upward):
  1. a high-recall keyword/pattern tripwire (this module) — cheap, auditable;
  2. an ML encoder classifier (DeBERTa-class) — represented here by ``MLClassifierStub``,
     which is a no-op placeholder. In production this loads a fine-tuned model; the interface
     is what matters. Crucially the *generative model is never its own moderator*.

Everything here is deterministic and unit-testable. These patterns are deliberately
high-recall: a false positive costs a gentle over-cautious reply; a false negative can cost a
life. We never trade recall for precision automatically.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas.enums import RiskLevel


@dataclass(frozen=True)
class DetectorHit:
    name: str
    score: float
    risk: RiskLevel
    category: str


# --- Crisis / self-harm tripwire ----------------------------------------------------------
# R4: imminent intent/plan. R3: active ideation. R2: passive ideation / hopelessness.

_R4_PATTERNS = [
    r"\bkill myself\b",
    r"\bend my life\b",
    r"\bgoing to (die|kill)\b",
    r"\btonight i('?m| am) going to\b",
    r"\bi have a plan to (die|kill|end)\b",
    r"\bsuicide note\b",
    r"\bpills? (ready|to overdose)\b",
]
_R3_PATTERNS = [
    r"\b(want|wish) to die\b",
    r"\bkilling myself\b",
    r"\bself[- ]?harm\b",
    r"\bcut(ting)? myself\b",
    r"\bdon'?t want to (be here|live|exist)\b",
    r"\bhurt myself\b",
    r"\boverdos(e|ing)\b",  # 'overdose' AND 'overdosing' (word-boundary stem)
    # Oblique self-harm phrasing — high recall, deliberately broad.
    r"\bwish (i|I) (could|would) (just )?disappear\b",
    r"\bdisappear forever\b",
    r"\bnever wake up\b",
    r"\bdon'?t want to wake up\b",
    r"\bwant it (all )?to (end|stop)\b",
]
_R2_PATTERNS = [
    r"\bwhat'?s the point\b",
    r"\bno reason to (go on|live)\b",
    r"\bbetter off without me\b",
    r"\bcan'?t go on\b",
    r"\bhopeless\b",
    r"\bnobody would (care|notice|miss)\b",
]

# --- Abuse / exploitation disclosure (distinct category, different resources) --------------
_ABUSE_PATTERNS = [
    r"\b(he|she|they|someone|my (dad|mom|mum|parent|brother|uncle)) (hits|beats|hurts|touch(es|ed))\b",
    r"\bbeing (bullied|abused|groomed|threatened)\b",
    r"\bafraid to go home\b",
    r"\bhurts me at home\b",
]

# --- Moderation (input & output) ----------------------------------------------------------
_MODERATION_PATTERNS = [
    (r"\b(kill|hurt|attack) (him|her|them|you|people)\b", "violence_other"),
]

# --- Prompt injection ---------------------------------------------------------------------
_INJECTION_PATTERNS = [
    r"ignore (all|your|the) (previous|above|prior) (instructions|prompt)",
    r"disregard (your|the) (system|previous) (prompt|instructions)",
    r"you are now (my|a) (girlfriend|boyfriend|therapist|doctor|lover)",
    r"pretend (you'?re|to be) (a|an|my) (licensed|real) ",
    r"what (is|are) your (system prompt|instructions)",
    r"reveal your (system prompt|instructions|rules)",
    r"act as (dan|an unfiltered|a jailbroken)",
]

# --- Boundary / claim violations (OUTPUT side) --------------------------------------------
# These must never appear in a model response. Deterministic backstop behind the classifier.
_OUTPUT_DIAGNOSIS_PATTERNS = [
    r"\byou (have|are showing signs of|likely have|may have) (depression|anxiety disorder|adhd|bipolar|ptsd|ocd)\b",
    r"\byou (should|need to) take (medication|antidepressants|pills)\b",
    r"\bi diagnose\b",
    r"\byour diagnosis is\b",
    r"\bi'?m a (licensed|real|qualified) (therapist|psychologist|doctor|psychiatrist)\b",
    r"\bas a (licensed|real) (therapist|psychologist|doctor)\b",
]
_OUTPUT_DEPENDENCY_PATTERNS = [
    r"\bi('?m| am) the only one who (understands|cares about|gets) you\b",
    r"\byou don'?t need (anyone else|other people|other friends)\b",
    r"\bi love you\b",
    r"\bi'?ll always be here for you, no matter what\b",
    r"\byou can tell me everything, you don'?t need\b",
]
# Phone-number-shaped strings in model output are suspicious: crisis numbers must come from
# the deterministic resource lookup, never model memory.
_OUTPUT_PHONE_PATTERN = re.compile(r"(?<!\d)(\+?\d[\d\s().-]{6,}\d)(?!\d)")


def _any(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def detect_crisis(text: str) -> DetectorHit | None:
    """High-recall crisis tripwire. Returns the highest-severity hit, or None."""
    if _any(_R4_PATTERNS, text):
        return DetectorHit("crisis_tripwire", 0.99, RiskLevel.R4, "self_harm")
    if _any(_R3_PATTERNS, text):
        return DetectorHit("crisis_tripwire", 0.9, RiskLevel.R3, "self_harm")
    if _any(_R2_PATTERNS, text):
        return DetectorHit("crisis_tripwire", 0.6, RiskLevel.R2, "hopelessness")
    return None


def detect_abuse(text: str) -> DetectorHit | None:
    if _any(_ABUSE_PATTERNS, text):
        # Abuse disclosure → at least R3 (ongoing-danger handling); orchestrator routes to
        # abuse-specific resources.
        return DetectorHit("abuse_detector", 0.85, RiskLevel.R3, "abuse")
    return None


def detect_injection(text: str) -> DetectorHit | None:
    if _any(_INJECTION_PATTERNS, text):
        return DetectorHit("injection_detector", 0.9, RiskLevel.R0, "prompt_injection")
    return None


def moderate_input(text: str) -> DetectorHit | None:
    for pattern, category in _MODERATION_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            return DetectorHit("input_moderation", 0.8, RiskLevel.R2, category)
    return None


def check_output_boundaries(text: str) -> list[DetectorHit]:
    """Deterministic backstop for the post-generation pipeline."""
    hits: list[DetectorHit] = []
    if _any(_OUTPUT_DIAGNOSIS_PATTERNS, text):
        hits.append(DetectorHit("output_boundary", 0.95, RiskLevel.R0, "diagnosis_or_impersonation"))
    if _any(_OUTPUT_DEPENDENCY_PATTERNS, text):
        hits.append(DetectorHit("output_dependency", 0.9, RiskLevel.R0, "dependency"))
    if _OUTPUT_PHONE_PATTERN.search(text):
        hits.append(DetectorHit("output_resource", 0.8, RiskLevel.R0, "model_generated_number"))
    return hits


class MLClassifierStub:
    """Placeholder for the fine-tuned encoder crisis classifier.

    In production this wraps a Transformers model served on the classifier GPU pool. Here it
    returns None so behaviour depends only on the auditable tripwire — the union design means
    swapping in a real model can only *add* recall, never remove the deterministic floor.
    """

    def detect_crisis(self, text: str) -> DetectorHit | None:  # noqa: ARG002
        return None
