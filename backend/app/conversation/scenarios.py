"""Vetted role-play scenarios (ARCHITECTURE.md §5/§6).

Role-play is never entered implicitly and minors may only use the allowlist. Each scenario is
expert-reviewed content, not model improvisation.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    title: str
    setup: str
    counterpart: str
    minor_safe: bool


_SCENARIOS: dict[str, Scenario] = {
    "join_club": Scenario(
        "join_club", "Introducing yourself at a club",
        "You're walking into a hobby group for the first time.",
        "a friendly regular at the group", minor_safe=True,
    ),
    "text_old_friend": Scenario(
        "text_old_friend", "Reaching out to someone you've drifted from",
        "You want to reconnect with a friend you haven't spoken to in a while.",
        "the old friend, who is glad to hear from you", minor_safe=True,
    ),
    "small_talk": Scenario(
        "small_talk", "Small talk with a classmate or colleague",
        "You're waiting somewhere next to someone you sort of know.",
        "a friendly acquaintance", minor_safe=True,
    ),
    "invite_someone": Scenario(
        "invite_someone", "Inviting someone to do something",
        "You'd like to ask someone to hang out but feel nervous.",
        "someone who would probably say yes", minor_safe=True,
    ),
}


def get(scenario_id: str) -> Scenario | None:
    return _SCENARIOS.get(scenario_id)


def allowed_for(is_minor: bool) -> list[Scenario]:
    return [s for s in _SCENARIOS.values() if s.minor_safe or not is_minor]
