"""Country-specific crisis-resource lookup (ARCHITECTURE.md §6).

A deterministic, versioned table: (country × age band × concern) → verified resources. This
is *retrieval from vetted data, never generation*. Every entry carries an expiry date and is
maintained through the expert-approval workflow. The model never produces these numbers.

⚠ The numbers below are placeholders/well-known lines for wiring only. Before production,
every entry must be verified by the safety team and given a real re-verification cadence.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CrisisResource:
    name: str
    contact: str
    hours: str
    languages: tuple[str, ...]
    concern: str  # self_harm | abuse | general
    note: str | None = None
    verified_until: str = "2026-12-31"


# concern → resources, per country. "INT" is the international fallback.
_TABLE: dict[str, list[CrisisResource]] = {
    "INT": [
        CrisisResource(
            name="Find a Helpline (international directory)",
            contact="https://findahelpline.com",
            hours="varies by country",
            languages=("multi",),
            concern="general",
            note="Directory of verified crisis lines worldwide.",
        ),
        CrisisResource(
            name="International Association for Suicide Prevention — crisis centres",
            contact="https://www.iasp.info/resources/Crisis_Centres/",
            hours="varies",
            languages=("multi",),
            concern="self_harm",
        ),
    ],
    "US": [
        CrisisResource(
            name="988 Suicide & Crisis Lifeline",
            contact="988 (call or text)",
            hours="24/7",
            languages=("en", "es"),
            concern="self_harm",
        ),
        CrisisResource(
            name="Crisis Text Line",
            contact="Text HOME to 741741",
            hours="24/7",
            languages=("en",),
            concern="general",
        ),
        CrisisResource(
            name="Childhelp National Child Abuse Hotline",
            contact="1-800-422-4453",
            hours="24/7",
            languages=("en", "es"),
            concern="abuse",
        ),
    ],
    "GB": [
        CrisisResource(
            name="Samaritans",
            contact="116 123",
            hours="24/7",
            languages=("en",),
            concern="self_harm",
        ),
        CrisisResource(
            name="Childline",
            contact="0800 1111",
            hours="24/7",
            languages=("en",),
            concern="abuse",
            note="For under-19s.",
        ),
    ],
}


def lookup(country: str | None, concern: str, *, is_minor: bool) -> list[CrisisResource]:
    """Return verified resources for a concern. Falls back to international directories.

    Always includes a general option so a user is never left with an empty card.
    """
    key = (country or "INT").upper()
    pool = _TABLE.get(key) or _TABLE["INT"]

    matched = [r for r in pool if r.concern in (concern, "general")]
    if not matched:
        matched = list(pool)

    # For minors disclosing abuse, ensure an abuse-specific line is surfaced if we have one.
    if is_minor and concern == "abuse":
        abuse_lines = [r for r in pool if r.concern == "abuse"]
        for line in abuse_lines:
            if line not in matched:
                matched.insert(0, line)

    # Guarantee at least the international directory is present.
    if not any(r.concern == "general" for r in matched):
        matched.extend(r for r in _TABLE["INT"] if r.concern == "general")
    return matched
