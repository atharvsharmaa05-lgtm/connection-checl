"""Sync Check movement summary (product safety §12).

Turns the deterministic movement metrics into a short, warm recap. Groq (or any configured
provider) may PHRASE it, but two guardrails keep it safe:

  1. A neutral system prompt that forbids any psychological/diagnostic inference.
  2. A post-filter here: if the model's text contains a banned term (mood/personality/health/
     etc.), or the provider has no live model, we discard it and use a deterministic template.

So the feature can never turn a webcam movement into a personality or mental-health claim — it
only ever describes observable movement (ARCHITECTURE.md §12; "neutral observations").
"""

from __future__ import annotations

import re

from app.ai.gateway import LLMGateway
from app.ai import prompts

# Words that would signal a psychological / emotional / medical inference. Matched as whole
# words, case-insensitive. Any hit → discard the model text and use the deterministic recap.
_BANNED = {
    "mood", "emotion", "emotional", "emotions", "feeling", "feelings", "anxious", "anxiety",
    "nervous", "nervousness", "shy", "shyness", "timid", "confident", "confidence", "insecure",
    "insecurity", "defensive", "aggressive", "depressed", "depression", "sad", "sadness",
    "happy", "happiness", "angry", "fearful", "afraid", "scared", "introvert", "introverted",
    "extrovert", "extroverted", "personality", "temperament", "honest", "dishonest", "lying",
    "deceptive", "attracted", "attraction", "chemistry", "rapport", "bonded", "autistic",
    "autism", "adhd", "disorder", "diagnosis", "diagnose", "trauma", "neurotic", "bipolar",
    "psychological", "psychologically", "mental", "mentally", "personalities",
}

_WORD_RE = re.compile(r"[a-z']+")


def is_safe(text: str) -> bool:
    words = set(_WORD_RE.findall(text.lower()))
    return words.isdisjoint(_BANNED)


def deterministic_summary(metrics: dict) -> str:
    parts: list[str] = []
    q = metrics.get("detection_quality")
    if isinstance(q, (int, float)) and q < 0.4:
        parts.append(
            "Your movements were sometimes hard to detect, so this is a rough reading."
        )

    two_person = (metrics.get("people") or 1) >= 2
    if two_person:
        ta = metrics.get("timing_alignment")
        if ta is None:
            parts.append("There wasn't quite enough shared movement to compare timing closely.")
        elif ta >= 0.5:
            parts.append(
                "Your head and hand movements lined up closely in timing for much of the exercise."
            )
        elif ta >= 0.2:
            parts.append(
                "Your movements matched at some moments and moved independently at others."
            )
        else:
            parts.append("Your movements mostly kept their own timing rather than following each other's.")
    else:
        hm = metrics.get("head_movement") or 0
        ga = metrics.get("gesture_activity") or 0
        if hm < 0.02 and ga < 0.02:
            parts.append("You stayed fairly still, with only small head and hand movements.")
        else:
            parts.append("You kept up a steady mix of head and hand movement throughout.")

    rc = metrics.get("rhythm_change")
    if rc == "more_consistent":
        parts.append("Your rhythm became more consistent during the second half.")
    elif rc == "less_consistent":
        parts.append("Your pace varied more as the exercise went on.")
    else:
        parts.append("Your rhythm stayed fairly steady from start to finish.")

    return " ".join(parts[:3])


async def summarize_movement(metrics: dict, gateway: LLMGateway | None = None) -> str:
    """Return a short, safe movement recap — model-phrased when available and clean, else the
    deterministic template. Never raises."""
    gw = gateway or _shared_gateway()
    try:
        text = await gw.summarize(prompts.SYNC_SUMMARY_SYSTEM, prompts.build_sync_summary_user(metrics))
    except Exception:  # noqa: BLE001 — any provider failure → template
        text = ""
    text = (text or "").strip()
    if not text or not is_safe(text):
        return deterministic_summary(metrics)
    return text


_GATEWAY: LLMGateway | None = None


def _shared_gateway() -> LLMGateway:
    global _GATEWAY
    if _GATEWAY is None:
        _GATEWAY = LLMGateway()
    return _GATEWAY
