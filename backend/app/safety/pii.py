"""PII detection & redaction (ARCHITECTURE.md §6, pre-pipeline step 1).

Production uses Microsoft Presidio with locale-specific recognisers. This module ships a
deterministic regex fallback so the pipeline runs with no extra dependency. Redaction happens
*before* text reaches the model or any log. A session-local map lets replies still read
naturally (e.g. "your friend") — here we simply track what was redacted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")),
    # International-ish phone numbers: 7+ digits with common separators.
    ("PHONE", re.compile(r"(?<!\d)(\+?\d[\d\s().-]{6,}\d)(?!\d)")),
    ("URL", re.compile(r"https?://\S+")),
    # Long digit runs (IDs, card-ish) — coarse, intentional over-redaction.
    ("ID_NUMBER", re.compile(r"(?<!\d)\d{6,}(?!\d)")),
]


@dataclass
class RedactionResult:
    text: str
    redactions: list[str] = field(default_factory=list)

    @property
    def had_pii(self) -> bool:
        return bool(self.redactions)


def redact(text: str) -> RedactionResult:
    found: list[str] = []
    redacted = text
    for label, pattern in _PATTERNS:
        def _sub(m: re.Match[str], _label: str = label) -> str:
            found.append(_label)
            return f"[{_label}]"

        redacted = pattern.sub(_sub, redacted)
    return RedactionResult(text=redacted, redactions=found)
