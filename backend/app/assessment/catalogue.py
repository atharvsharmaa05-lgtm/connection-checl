"""The curated offline-action catalogue (ARCHITECTURE.md §9/§10).

The single source of truth for actions the product can recommend. The LLM may *phrase* and
*explain* these but may never invent one — the conversation gateway rejects any
``suggested_offline_action`` that is not a key here. Each action preserves the demo's
evidence-based triple: a cognitive reframe + a concrete action + why it works.
``exposure_level`` implements the graded-exposure ladder (1 = lowest pressure).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CatalogueAction:
    action_id: str
    title: str
    reframe: str
    action: str
    why_it_works: str
    exposure_level: int
    themes: tuple[str, ...]
    minor_safe: bool = True


_CATALOGUE: dict[str, CatalogueAction] = {
    "act_one_small_contact": CatalogueAction(
        action_id="act_one_small_contact",
        title="Send one small signal",
        reframe="\"No one wants to hear from me\" is a feeling, not a fact — most people are "
        "quietly glad to be thought of.",
        action="Send a two-line message to one person you already know: \"Was thinking of "
        "you — how have you been?\" No agenda.",
        why_it_works="A tiny, low-stakes reach-out breaks the withdrawal loop without asking "
        "you to perform. It targets the thought, not just the behaviour.",
        exposure_level=1,
        themes=("lacking_confidants", "feeling_left_out"),
    ),
    "act_tiny_exposure": CatalogueAction(
        action_id="act_tiny_exposure",
        title="One tiny bit of contact",
        reframe="Avoiding people lowers the anxiety now but raises it next time. Small doses "
        "do the opposite.",
        action="Have one brief, friendly exchange today — a barista, a neighbour, a "
        "cashier. Ten seconds counts.",
        why_it_works="Graded exposure retrains the 'reaching out is dangerous' prediction "
        "with evidence that it usually goes fine.",
        exposure_level=1,
        themes=("social_anxiety",),
    ),
    "act_reconnect_one_person": CatalogueAction(
        action_id="act_reconnect_one_person",
        title="Reconnect with one person",
        reframe="A lapsed friendship isn't a closed door; most people read a reach-out as a "
        "compliment.",
        action="Pick one person you've drifted from and send a specific memory: \"I still "
        "think about that trip — we should catch up.\"",
        why_it_works="Rekindling an existing tie is far easier than making a new one and "
        "gives loneliness the confidant it's actually missing.",
        exposure_level=2,
        themes=("lacking_confidants",),
    ),
    "act_low_stakes_message": CatalogueAction(
        action_id="act_low_stakes_message",
        title="A low-stakes message",
        reframe="You don't need the perfect thing to say — 'good enough and sent' beats "
        "'perfect and never'.",
        action="Message a group chat or acquaintance with something small: a meme, a "
        "question, a plan idea.",
        why_it_works="Lowering the bar for contact makes starting possible, which is the "
        "hardest part when reaching out feels heavy.",
        exposure_level=2,
        themes=("social_anxiety", "feeling_left_out"),
    ),
    "act_recurring_activity": CatalogueAction(
        action_id="act_recurring_activity",
        title="Find one recurring thing",
        reframe="Belonging comes from repeated low-pressure contact, not one big social leap.",
        action="Pick one activity that meets regularly — a class, a club, a volunteering "
        "slot — and go once this week.",
        why_it_works="Repetition builds familiarity, and familiarity is what turns strangers "
        "into a group that feels like yours.",
        exposure_level=3,
        themes=("lack_of_belonging", "situational_isolation"),
    ),
    "act_deepen_existing": CatalogueAction(
        action_id="act_deepen_existing",
        title="Deepen one connection you have",
        reframe="Connection isn't only about more people — it's about going one layer deeper "
        "with the ones you have.",
        action="Suggest a one-on-one with someone you already like: a walk, a coffee, a "
        "shared task.",
        why_it_works="Depth in an existing tie protects against loneliness more than a wide "
        "but shallow network.",
        exposure_level=3,
        themes=("lacking_confidants", "lack_of_belonging"),
    ),
}


def get_action(action_id: str) -> CatalogueAction:
    return _CATALOGUE[action_id]


def exists(action_id: str) -> bool:
    return action_id in _CATALOGUE


def all_actions() -> list[CatalogueAction]:
    return list(_CATALOGUE.values())
