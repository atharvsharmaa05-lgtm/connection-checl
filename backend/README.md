# Closer — Backend

Python-first backend implementing the architecture in
[`../ARCHITECTURE.md`](../ARCHITECTURE.md). This is the reference implementation of the
serving plane: FastAPI + Pydantic + SQLAlchemy, with the deterministic components
(assessment scoring, safety rules, Sync Check scoring, conversation orchestration) fully
implemented and the model-dependent components (LLM generation, ML safety classifiers)
behind interfaces with graceful fallbacks.

## Design guarantees carried from the architecture

- **Deterministic Python owns:** assessment scoring/tiers/themes, permissions & consent,
  safety policy, risk-level assignment, recommendation constraints. See
  [`app/assessment/`](app/assessment/) and [`app/safety/`](app/safety/).
- **The LLM is sandwiched:** every generation passes the pre-safety pipeline before and the
  post-safety pipeline after ([`app/safety/pipeline.py`](app/safety/pipeline.py),
  [`app/conversation/orchestrator.py`](app/conversation/orchestrator.py)).
- **The model's risk field can escalate but never de-escalate.**
- **Crisis numbers are never generated** — they come from a deterministic lookup
  ([`app/safety/resources.py`](app/safety/resources.py)).
- **The LLM never invents actions or communities** — it may only reference catalogue/candidate
  IDs, enforced by validation.
- **Runs with zero config.** No API key → the conversation engine uses a scripted, safe
  fallback provider (the demo's graceful-degradation philosophy, now server-side).

## Run it

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8001
```

Open http://localhost:8001/docs for the interactive OpenAPI UI. The database is SQLite by
default (`./connection_check.db`); set `CC_DATABASE_URL` to a PostgreSQL DSN for production.

Enable real AI chat (optional): set `CC_LLM_PROVIDER=groq` and `CC_GROQ_API_KEY=gsk_...`
(free key at https://console.groq.com; `CC_GROQ_MODEL` defaults to `llama-3.3-70b-versatile`).
The key stays server-side and is never sent to the browser. See `.env.example`. Any
OpenAI-compatible endpoint also works via `CC_LLM_PROVIDER=openai_compatible` +
`CC_LLM_BASE_URL` / `CC_LLM_API_KEY` / `CC_LLM_MODEL`. With no provider configured, the safe
scripted fallback is used and every feature still works.

## Test

```bash
cd backend
pip install pytest
python3 -m pytest -q
```

Assessment scoring and safety rules ship with golden/deterministic tests
([`tests/`](tests/)); the assessment suite is a hard release gate per the architecture.
