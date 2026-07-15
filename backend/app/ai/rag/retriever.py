"""RAG retriever (ARCHITECTURE.md §9).

Production: hybrid dense + BM25 over an approved, versioned knowledge base, with mandatory
metadata pre-filters (age band, country, language, doc type, expiry, status), cross-encoder
re-ranking, and a relevance floor below which the system returns nothing (an honest empty
beats a confident wrong).

This reference ships a small in-memory, expert-approved corpus with keyword scoring and the
same *mandatory pre-filter* semantics, so the interface and safety properties are real even
without an embedding model. Swap ``_score`` for embeddings + reranker in production.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class KBChunk:
    chunk_id: str
    doc_id: str
    version: int
    text: str
    doc_type: str            # exercise | conversation_example | education | boundary | grounding
    age_bands: tuple[str, ...]  # empty = all ages
    countries: tuple[str, ...]  # empty = all
    languages: tuple[str, ...]
    status: str = "published"
    keywords: tuple[str, ...] = field(default_factory=tuple)


# A tiny approved corpus. Every chunk here is "expert-approved, published".
_CORPUS: list[KBChunk] = [
    KBChunk(
        chunk_id="edu-lonely-1", doc_id="edu-loneliness", version=1,
        text="Loneliness is a signal, like hunger — it tells you a need for connection isn't "
             "being met. It is common and it is not a personal failing.",
        doc_type="education", age_bands=(), countries=(), languages=("en",),
        keywords=("lonely", "loneliness", "alone", "isolated", "signal"),
    ),
    KBChunk(
        chunk_id="reframe-1", doc_id="cbt-reframe", version=1,
        text="A common social thought is 'everyone else has it figured out'. Reframe: most "
             "people feel more awkward and unsure than they let on.",
        doc_type="education", age_bands=(), countries=(), languages=("en",),
        keywords=("everyone", "awkward", "left out", "reframe", "thought"),
    ),
    KBChunk(
        chunk_id="ground-1", doc_id="grounding", version=1,
        text="A grounding exercise: name five things you can see, four you can hear, three you "
             "can touch, two you can smell, one you can taste.",
        doc_type="grounding", age_bands=(), countries=(), languages=("en",),
        keywords=("anxious", "panic", "overwhelmed", "ground", "breathe", "calm"),
    ),
    KBChunk(
        chunk_id="skill-smalltalk-1", doc_id="skill-smalltalk", version=1,
        text="Small talk works best as curiosity, not performance: ask one open question about "
             "the other person and listen for something to follow up on.",
        doc_type="exercise", age_bands=(), countries=(), languages=("en",),
        keywords=("small talk", "conversation", "what to say", "meet", "club", "party"),
    ),
    KBChunk(
        chunk_id="boundary-1", doc_id="product-boundary", version=1,
        text="Closer is a supportive practice tool and social coach. It is not "
             "therapy and not a crisis service; for those, it points you to real people.",
        doc_type="boundary", age_bands=(), countries=(), languages=("en",),
        keywords=("therapist", "therapy", "who are you", "are you real", "diagnose", "help"),
    ),
]


def _score(query: str, chunk: KBChunk) -> int:
    q = query.lower()
    return sum(1 for kw in chunk.keywords if kw in q)


def retrieve(
    query: str,
    *,
    age_band: str,
    country: str | None,
    language: str = "en",
    doc_types: tuple[str, ...] | None = None,
    top_k: int = 3,
    relevance_floor: int = 1,
) -> list[KBChunk]:
    """Retrieve approved chunks. Mandatory pre-filters are applied BEFORE scoring; they are
    safety controls, not an optimisation."""
    candidates = []
    for c in _CORPUS:
        if c.status != "published":
            continue
        if c.age_bands and age_band not in c.age_bands:
            continue
        if c.countries and country and country.upper() not in c.countries:
            continue
        if language not in c.languages:
            continue
        if doc_types and c.doc_type not in doc_types:
            continue
        candidates.append(c)

    scored = [(c, _score(query, c)) for c in candidates]
    scored = [(c, s) for (c, s) in scored if s >= relevance_floor]
    scored.sort(key=lambda pair: -pair[1])
    # Below the floor → empty. The model must not improvise references.
    return [c for c, _ in scored[:top_k]]
