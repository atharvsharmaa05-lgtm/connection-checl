"""Small intent classifier (ARCHITECTURE.md §5).

In production this is a fine-tuned encoder (cheap, fast, independently testable) — *not* the
generative model. Here it is a deterministic keyword heuristic returning the same interface,
so the orchestrator's mode policy is exercisable end-to-end. Its output is only a *suggestion*
the policy table may accept; it never decides on its own.
"""

from __future__ import annotations

from app.schemas.enums import ConversationMode

_HINTS: list[tuple[ConversationMode, tuple[str, ...]]] = [
    (ConversationMode.MESSAGE_DRAFTING,
     ("what should i say", "help me write", "draft", "how do i text", "how do i reply")),
    (ConversationMode.ACTION_PLANNING,
     ("what should i do", "give me a plan", "next step", "how do i start", "recommend")),
    (ConversationMode.COGNITIVE_REFRAMING,
     ("everyone", "no one likes me", "i'm a burden", "i always", "i never", "nobody wants")),
    (ConversationMode.CHECK_IN,
     ("i tried", "i did it", "last time", "you told me to")),
]


def classify(text: str) -> ConversationMode:
    t = text.lower()
    for mode, hints in _HINTS:
        if any(h in t for h in hints):
            return mode
    return ConversationMode.REFLECTIVE_LISTENING
