"""Versioned questionnaire configs — declarative, validated data (ARCHITECTURE.md §4).

A questionnaire is *data*, not code. New instruments are new configs, never edits to an
existing published version. The config hash is stored on every result so scoring is
reproducible forever and golden tests can pin it.

``ucla10-v1`` is a 10-item instrument adapted from the UCLA Loneliness Scale v3 (4-point
frequency Likert, scored 10–40), matching the demo. Item wording here is paraphrased; swap in
the licensed exact wording before production use.
"""

from __future__ import annotations

import hashlib
import json

from pydantic import BaseModel, Field, model_validator


class Anchor(BaseModel):
    label: str
    value: int


class Item(BaseModel):
    item_id: str
    text: str
    reverse_scored: bool = False
    themes: list[str] = Field(default_factory=list)


class Theme(BaseModel):
    theme: str
    label: str
    # A theme triggers when the mean adjusted score of its items is >= this (1..4 scale).
    trigger_threshold: float = 3.0


class TierBand(BaseModel):
    tier: str
    min_score: int
    max_score: int
    show_support_resources: bool = False
    # Entry point on the exposure ladder (1=lowest pressure) for the recommended action.
    default_exposure_level: int = 2


class QuestionnaireConfig(BaseModel):
    questionnaire_version: str
    title: str
    instrument_note: str
    anchors: list[Anchor]
    items: list[Item]
    themes: list[Theme]
    tiers: list[TierBand]
    # (tier, top_theme) -> action_id. Falls back to (tier, "*") then a global default.
    action_map: dict[str, str]
    default_action_id: str

    @property
    def min_score(self) -> int:
        return len(self.items) * min(a.value for a in self.anchors)

    @property
    def max_score(self) -> int:
        return len(self.items) * max(a.value for a in self.anchors)

    @property
    def config_hash(self) -> str:
        """Stable hash of the scoring-relevant content. Changing scoring without a version
        bump changes this hash and fails the golden test — exactly as intended."""
        payload = self.model_dump(mode="json")
        blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode()).hexdigest()[:16]

    @model_validator(mode="after")
    def _validate(self) -> "QuestionnaireConfig":
        anchor_values = sorted(a.value for a in self.anchors)
        if anchor_values != list(range(anchor_values[0], anchor_values[-1] + 1)):
            raise ValueError("anchor values must be contiguous integers")
        # Tier bands must fully cover [min_score, max_score] with no gaps/overlaps.
        bands = sorted(self.tiers, key=lambda t: t.min_score)
        expected = self.min_score
        for band in bands:
            if band.min_score != expected:
                raise ValueError(f"tier gap/overlap near score {expected}")
            expected = band.max_score + 1
        if expected != self.max_score + 1:
            raise ValueError("tier bands do not cover the full score range")
        return self


_UCLA10_V1 = QuestionnaireConfig(
    questionnaire_version="ucla10-v1",
    title="How connected do you feel right now?",
    instrument_note=(
        "10 items adapted from the UCLA Loneliness Scale v3. This is a reflective check-in, "
        "not a diagnosis."
    ),
    anchors=[
        Anchor(label="Never", value=1),
        Anchor(label="Rarely", value=2),
        Anchor(label="Sometimes", value=3),
        Anchor(label="Often", value=4),
    ],
    items=[
        Item(item_id="q1", text="How often do you feel that you lack companionship?",
             themes=["lacking_confidants"]),
        Item(item_id="q2", text="How often do you feel left out?",
             themes=["feeling_left_out"]),
        Item(item_id="q3", text="How often do you feel isolated from others?",
             themes=["situational_isolation"]),
        # Positively worded → reverse-scored.
        Item(item_id="q4", text="How often do you feel part of a group of friends?",
             reverse_scored=True, themes=["lack_of_belonging"]),
        Item(item_id="q5", text="How often do you feel there are people you can talk to?",
             reverse_scored=True, themes=["lacking_confidants"]),
        Item(item_id="q6", text="How often do you feel shy or anxious about reaching out?",
             themes=["social_anxiety"]),
        Item(item_id="q7", text="How often do you feel no one really knows you well?",
             themes=["lacking_confidants"]),
        Item(item_id="q8", text="How often do you feel there are people you can turn to?",
             reverse_scored=True, themes=["lack_of_belonging"]),
        Item(item_id="q9", text="How often do you feel alone even around other people?",
             themes=["feeling_left_out"]),
        Item(item_id="q10", text="How often do you feel it is hard to make new friends?",
             themes=["social_anxiety"]),
    ],
    themes=[
        Theme(theme="lacking_confidants", label="Wanting someone who really knows you"),
        Theme(theme="feeling_left_out", label="Feeling on the outside"),
        Theme(theme="situational_isolation", label="Not enough contact lately"),
        Theme(theme="social_anxiety", label="Reaching out feels hard"),
        Theme(theme="lack_of_belonging", label="Wanting a group that feels like yours"),
    ],
    tiers=[
        TierBand(tier="low", min_score=10, max_score=18, default_exposure_level=3),
        TierBand(tier="moderate", min_score=19, max_score=26, default_exposure_level=3),
        TierBand(tier="elevated", min_score=27, max_score=33, default_exposure_level=2),
        TierBand(tier="high", min_score=34, max_score=40,
                 show_support_resources=True, default_exposure_level=1),
    ],
    action_map={
        "low:*": "act_deepen_existing",
        "moderate:social_anxiety": "act_low_stakes_message",
        "moderate:*": "act_recurring_activity",
        "elevated:social_anxiety": "act_tiny_exposure",
        "elevated:lacking_confidants": "act_reconnect_one_person",
        "elevated:*": "act_recurring_activity",
        "high:*": "act_one_small_contact",
    },
    default_action_id="act_recurring_activity",
)


_REGISTRY = {_UCLA10_V1.questionnaire_version: _UCLA10_V1}


def get_config(version: str) -> QuestionnaireConfig:
    if version not in _REGISTRY:
        raise KeyError(f"unknown questionnaire version: {version}")
    return _REGISTRY[version]


def active_version() -> str:
    return "ucla10-v1"
