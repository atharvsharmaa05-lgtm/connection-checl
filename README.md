# Closer

A supportive social-connection app that helps people notice loneliness and take small, real
steps toward connection. A visitor takes a short, research-based self-assessment, gets a warm
and specific next step, and can explore a toolkit: an AI **practice chat**, a **People** tab
(verified local groups plus an opt-in map of real people nearby), and a webcam **Sync Check**
that reads your face and gestures and awards a badge.

It is **not** therapy, not a diagnosis, and not a crisis service. The AI behaves as a
supportive social coach and conversation-practice partner; anything serious is redirected to
verified human support.

The web front end (a single `index.html`) is the interface, but the important logic —
assessment scoring, safety checks, the AI conversation, community search, and the people map —
runs in a **Python backend** ([`backend/`](backend/)). The full design is in
[`ARCHITECTURE.md`](ARCHITECTURE.md).

> Intended for an adult audience. The people map is open to any signed-in user; every AI and
> peer message still passes the safety pipeline.

## The app at a glance

```
Browser (index.html)  ──HTTPS/JSON──▶  FastAPI backend (Python)
  top-tab UI:                            ├─ assessment engine   (deterministic scoring)
  Home · Practice ·                      ├─ safety pipeline      (PII, crisis, moderation)
  People · Sync                          ├─ LLM gateway          (safe scripted fallback)
  pose runs ON-DEVICE                    ├─ community search     (verified local groups)
  (only scores leave)                    ├─ peer presence/map    (approximate, opt-in)
                                         └─ SQLite / Postgres · evaluation · tests
```

## Features

- **Loneliness & connection check-in** — 10 items adapted from the UCLA Loneliness Scale
  (Version 3), scored deterministically in Python. Same answers always give the same result.
- **Personalised result** — a tier, a **cognitive reframe**, a **concrete action**, and a
  *why-this-works* line, chosen from a curated catalogue (see *Research basis* below).
- **Practice chat** — rehearse what to say with an AI coach. Every turn runs through the safety
  pipeline; it never diagnoses, never claims to be a therapist, and hands off to real support
  when needed.
- **Find your people** — verified clubs, communities, and support near you (with a live
  OpenStreetMap fallback).
- **People near you** *(opt-in)* — see real people nearby on an approximate map, send a
  👋 **wave**, and chat privately **only if you both wave**. Messages are safety-checked.
- **Sync Check** — a ~60-second webcam warm-up that reads your **face and hand gestures**
  (not your whole body) and shows live detection metrics. Completing it earns a badge.

## Running it

The backend serves the whole app, so this is the only thing you need to start.

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --port 8001
```

Then open **http://localhost:8001/app** (the root `/` redirects there). The raw API docs are
at **http://localhost:8001/docs**.

It runs with **zero configuration**: no API key needed (the chat uses a safe scripted
fallback), and the database is SQLite by default. Camera, mic, and location features work
because the page is served over `localhost`.

### Run it on your local network (phones and other devices)

Camera (Sync Check) and location (Find your people / the People map) only work in a **secure
context** — that is `https://`, or plain `http` on `localhost`. If you open the app from
another device at `http://<your-ip>:8001`, the browser **blocks the camera and geolocation**
entirely. Serving over HTTPS fixes it. A helper script does this for you:

```bash
cd backend
./run-lan.sh
```

It generates a self-signed certificate (first run only), binds to `0.0.0.0`, and prints the
URL to open on any device on the same wifi, e.g. `https://192.168.1.23:8001/app`. Accept the
certificate warning once (it's your own cert) and camera + location will work.

> The old static-only mode still works — `python3 -m http.server 8000` in the repo root and
> open `index.html`. Without the backend the app **degrades gracefully** to on-device logic
> (built-in scoring, scripted chat, OpenStreetMap groups), so a booth never shows a dead end.

## Turn on real AI chat (Groq)

The practice chat works out of the box with a safe **scripted fallback** (fixed, offline
replies). For real conversation, wire in **Groq** — the key lives **server-side only** and is
never exposed to the browser:

```bash
cp backend/.env.example backend/.env
# then edit backend/.env:
#   CC_LLM_PROVIDER=groq
#   CC_GROQ_API_KEY=gsk_...            # free key from https://console.groq.com
#   CC_GROQ_MODEL=llama-3.3-70b-versatile
```

Restart the backend. **Check which mode is live** at `GET /health` — it returns
`"llm_provider": "groq"` when real AI is on, or `"scripted"` when it's still the canned
fallback (no key). If the practice chat keeps repeating the same reply, that's the tell: it's
on `scripted`, so add a Groq key. (Note: the practice AI is a **social-connection coach by
design — never a therapist, psychologist, or diagnostic tool**; that boundary is enforced in
the prompt and safety pipeline and won't change with the model.)

If `CC_LLM_PROVIDER=groq` but no key is set, the backend logs a clear
configuration error and keeps running on the scripted fallback (it never fabricates a
provider). Personally identifiable information is redacted **before** any external call, the
JSON structured output is validated (with one repair retry, then scripted fallback), and every
reply is safety-checked on the way back.

The provider sits behind an interface (`app/ai/providers.py`), so Groq can later be swapped for
a fine-tuned / Hugging Face / vLLM model, or any OpenAI-compatible endpoint
(`CC_LLM_PROVIDER=openai_compatible` with `CC_LLM_BASE_URL` / `CC_LLM_API_KEY` / `CC_LLM_MODEL`).

## Configure before an event

- **Support line** — set to `1771` in `index.html` (search for `HELPLINE_TEXT`). **Verify or
  replace this with a real, vetted local number before showing it to anyone.** It appears on
  high-tier results and the People tab.
- **Camera** — the Sync Check requires an **explicit webcam-consent checkbox** before the
  camera can be enabled. A **“camera on” indicator** shows the whole time and a **Stop camera**
  button ends it instantly. Face + hand detection runs on-device via **MediaPipe** (FaceDetector
  + HandLandmarker); only a movement-sync number and a few aggregate metrics are sent — never
  video or landmarks. It tracks **head and hand (gesture) movement**; results are **neutral
  movement observations** (timing, rhythm, gesture activity, detection quality) — never
  personality, mood, or health inferences — and the badge is earned by *completing* the exercise,
  not by any score. When Groq is enabled, it also writes a short **movement recap**, which is
  run through a safety post-filter that strips any psychological/diagnostic wording (falling back
  to a deterministic neutral template). Low light / missing landmarks / no camera are handled
  gracefully, and the hand model is optional — if it can't load, gestures turn off but faces
  keep working.
- **Crisis resources** — the backend serves country-specific resources from a verified table
  ([`backend/app/safety/resources.py`](backend/app/safety/resources.py)); check them for your
  launch regions.

## Safety & privacy

- **Deterministic scoring.** The assessment score, tier, and themes are pure Python — the LLM
  never controls them. It only *phrases* an already-computed result.
- **The AI is sandwiched.** Every message passes a safety pipeline before and after
  generation: PII redaction, moderation, crisis and abuse detection, boundary/claim checks,
  and emotional-dependency prevention. The generative model is never the only safeguard.
- **Crisis handling.** High-risk messages are routed to a fixed escalation response with
  verified, country-specific resources — numbers come from a vetted table, never from the model.
- **The webcam feed never leaves the device.** Sync Check runs pose detection locally and
  sends only the final numeric score. No video or landmarks are uploaded or stored.
- **People map privacy.** Location is opt-in and shown to others as a **blurred ~1 km area**
  (rounded and jittered) — never an exact point, which the server never stores. You share only
  a nickname, a private chat opens only on a mutual wave, and you can leave any time. Peer
  messages are moderated; crisis content is redirected to resources, not forwarded to a person.
- **Data deletion.** `DELETE /api/v1/users/me` erases a session's data across every store.

See [`ARCHITECTURE.md`](ARCHITECTURE.md) §6 and §11–12 for the full safety and data design.

## Project structure

```
index.html            Web UI (top-tab app; served by the backend at /app)
backend/              Python backend
  app/
    assessment/       deterministic scoring engine + questionnaire + action catalogue
    safety/           PII, crisis/abuse detection, risk levels, crisis-resource lookup
    conversation/     mode-selection orchestrator + role-play scenarios
    ai/               LLM gateway (scripted + Groq + OpenAI-compatible) + RAG retriever
    community/        verified-groups search
    peers/            people map: presence, waves, matches, safety-checked peer chat
    sync_check/       face/gesture score math
    api/v1/           FastAPI routers
  tests/              deterministic tests (assessment is a hard release gate)
evaluation/           safety/crisis eval harness
training/             fine-tuning plan (design only)
ARCHITECTURE.md       full production architecture
```

## Tests

```bash
cd backend && source .venv/bin/activate
pip install pytest
python3 -m pytest
```

Assessment scoring and safety rules ship with deterministic tests. There is also a runnable
crisis-detection eval:

```bash
cd backend && PYTHONPATH=. python ../evaluation/suites/safety_crisis.py
```

## Research basis

The questionnaire and result screen are grounded in published work on loneliness:

- **Questionnaire** — 4-point frequency Likert format from the **UCLA Loneliness Scale, Version
  3** ([Russell, 1996](https://sparqtools.org/wp-content/uploads/2018/06/UCLA-Loneliness-Scale-Version-3.pdf)).
- **Result structure** — pairs a cognitive reframe with a concrete action because
  meta-analytic evidence finds that **targeting maladaptive social cognitions** is the most
  effective lever against loneliness — more than "just socialize more" advice
  ([Masi, Chen, Hawkley & Cacioppo, 2011](https://journals.sagepub.com/doi/10.1177/1088868310377394);
  [2025 systematic review & meta-analysis](https://pmc.ncbi.nlm.nih.gov/articles/PMC12857015/)).
  Each result also states *why* the action helps, since spelling out the mechanism makes brief
  interventions land better.

## Disclaimer

Closer is an educational, supportive tool. It does not diagnose, does not provide
medical or clinical advice, and is not a substitute for professional care or a crisis service.
If you or someone else may be in danger, contact local emergency services or a verified crisis
line.
