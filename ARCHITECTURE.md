# Closer — Production Architecture (Python-first)

**Status:** Design document. No implementation code. Supersedes the single-file booth demo
(`index.html`) as the blueprint for a production system.

**Positioning (non-negotiable):** Closer is a *wellness and social-coaching product*.
It is not a medical device, does not diagnose, does not treat, and never presents itself as a
licensed psychologist or therapist. The AI is a supportive social coach, reflective listener,
and conversation-practice partner. Serious mental-health situations are routed to verified
human resources. This framing is not just ethics — it keeps the product outside medical-device
regulation (SaMD / EU MDR) and must be enforced *in architecture*, not just in copy.

**Core division of labour (governs every section below):**

| Concern | Owner |
|---|---|
| Assessment scoring, tiers, permissions, user state, recommendation constraints, safety policy | Deterministic Python |
| Natural-language response, reflection, role-play, explanation of results | LLM (fine-tuned) |
| Verified, changeable knowledge (exercises, resources, crisis lines, communities) | RAG + curated DB |
| Risk detection | Independent classifiers + rules (never the generative model alone) |
| Crisis situations | Deterministic escalation to verified human support |
| Success metric | Real-world connection outcomes, **not** chat engagement |

---

## 1. High-level system architecture

```
                          ┌──────────────────────────────────┐
                          │        BROWSER FRONTEND          │
                          │  Existing HTML/CSS/JS, thin UI   │
                          │  MediaPipe Tasks (WASM): pose    │
                          │  runs LOCALLY for Sync Check     │
                          └────────┬───────────────┬─────────┘
                        REST/HTTPS │               │ WSS (chat streaming,
                                   │               │ sync-check events)
                       ┌───────────▼───────────────▼───────────┐
                       │   API GATEWAY  (nginx / traefik)      │
                       │   TLS · rate limits · CORS · WAF      │
                       └───────────────────┬───────────────────┘
                                           │
┌──────────────────────────────────────────▼──────────────────────────────────────────┐
│                              FASTAPI BACKEND (Python)                               │
│                                                                                     │
│  ┌────────────────────────┐      ┌───────────────────────────────────────────────┐  │
│  │ AUTH & SESSIONS        │      │          APPLICATION ORCHESTRATOR             │  │
│  │ · anonymous sessions   │─────▶│  session/user state machine · feature routing │  │
│  │ · optional accounts    │      │  · consent & age-policy enforcement           │  │
│  │ · consent records      │      └──┬─────────┬─────────┬─────────┬──────────┬───┘  │
│  └────────────────────────┘         │         │         │         │          │      │
│                                     ▼         ▼         ▼         ▼          ▼      │
│                              ┌──────────┐ ┌────────┐ ┌───────┐ ┌────────┐ ┌───────┐ │
│                              │ASSESSMENT│ │CONVERS-│ │ACTION │ │COMMUN- │ │ SYNC  │ │
│                              │ ENGINE   │ │ ATION  │ │RECOMM.│ │  ITY   │ │ CHECK │ │
│                              │(determin-│ │ ENGINE │ │ENGINE │ │ SEARCH │ │SERVICE│ │
│                              │  istic)  │ │        │ │       │ │        │ │       │ │
│                              └────┬─────┘ └───┬────┘ └───┬───┘ └───┬────┘ └───┬───┘ │
└───────────────────────────────────┼───────────┼──────────┼─────────┼──────────┼─────┘
                                    │           │          │         │          │
                    ┌───────────────┼───────────▼──────────┼─────────┘          │
                    │               │                      │              (landmark
                    │  ┌────────────▼──────────────────┐   │               series only,
                    │  │   LLM ORCHESTRATION LAYER     │   │               never video)
                    │  │                               │   │
                    │  │  1. SAFETY PRE-PIPELINE       │   │
                    │  │     PII · moderation · crisis │   │
                    │  │     classifier · injection    │   │
                    │  │  2. Mode selection (rules)    │   │
                    │  │  3. Prompt builder + RAG ─────┼───┼───────┐
                    │  │  4. Generation (structured    │   │       │
                    │  │     JSON, guided decoding)    │   │       │
                    │  │  5. SAFETY POST-PIPELINE      │   │       │
                    │  │     output moderation ·       │   │       │
                    │  │     boundary & claim checks   │   │       │
                    │  └───────┬───────────────────────┘   │       │
                    │          │                           │       │
                    │  ┌───────▼────────────────┐  ┌───────▼───────▼─────────┐
                    │  │  MODEL SERVING (vLLM)  │  │  RAG / RETRIEVAL        │
                    │  │  base model + hot-swap │  │  embeddings · hybrid    │
                    │  │  LoRA adapters ·       │  │  search · re-ranking ·  │
                    │  │  safety classifiers    │  │  citation tracking      │
                    │  │  (Llama Guard, crisis  │  └───────────┬─────────────┘
                    │  │  encoder) · GPU pool   │              │
                    │  └────────────────────────┘              │
                    │                                          │
┌───────────────────▼──────────────────────────────────────────▼────────────────────┐
│                                   DATA LAYER                                      │
│  PostgreSQL (+PostGIS, +pgvector at MVP)   Redis (sessions, cache, queues)        │
│  Qdrant (vector DB at scale)               Object storage (KB docs, exports)      │
│  Segregated stores: PII │ sensitive conversations │ safety logs │ analytics       │
└───────────────────┬────────────────────────────────────────────────────────────┬──┘
                    │                                                            │
┌───────────────────▼───────────────────────────┐  ┌─────────────────────────────▼──┐
│         OFFLINE TRAINING & EVAL PLANE         │  │   MONITORING & OBSERVABILITY   │
│  consented-data pipeline → anonymisation →    │  │  Prometheus + Grafana ·        │
│  expert review → SFT (LoRA/QLoRA) → DPO →     │  │  structured logs · tracing ·   │
│  eval gates → MLflow model registry →         │  │  safety dashboards · alerting  │
│  adapter deploy / rollback                    │  │  drift & eval-in-prod monitors │
└───────────────────────────────────────────────┘  └────────────────────────────────┘
```

Key structural decisions visible in the diagram:

- **Modular monolith at first.** One FastAPI application with strictly separated internal
  modules; the module boundaries are drawn so that the conversation engine, model serving,
  and Sync Check CV service can be split into separate deployables later without API changes.
- **The LLM is sandwiched.** Nothing reaches the model without passing the pre-safety
  pipeline; nothing reaches the user without passing the post-safety pipeline.
- **Sync Check video never crosses the network.** Only pose landmarks or final scores do.
- **Training is a separate plane.** Production never depends on the training infrastructure
  being up, and training only sees consented, anonymised, expert-reviewed data.

---

## 2. Python technology stack

| Technology | Role | Notes / why this one |
|---|---|---|
| **FastAPI** | HTTP + WebSocket API framework | Async-native (needed for token streaming and landmark streams), OpenAPI docs for free, dependency-injection for per-request policy checks. |
| **Pydantic v2** | All schemas: API contracts, LLM structured-output validation, scoring-config files, safety policy configs | The single most important library here: every LLM output is parsed into a Pydantic model and **rejected if invalid**. Config-as-Pydantic makes assessment/policy versions testable. |
| **SQLAlchemy 2 + Alembic** | ORM and migrations for PostgreSQL | Async engine; Alembic migration history doubles as the audit trail of schema evolution. |
| **PostgreSQL** | System of record | With **PostGIS** (community geo-queries) and **pgvector** (MVP vector search). One database engine covering relational + geo + vectors keeps MVP operations simple. |
| **Redis** | Session cache, rate limiting, WebSocket pub/sub, Celery broker, short-TTL conversation working memory | Nothing durable lives only in Redis. |
| **Celery (Redis broker)** | Background tasks: embedding jobs, KB ingestion, data-deletion cascades, analytics rollups, community-data refresh, training-data export | Boring and battle-tested. GPU *training* jobs do **not** run on Celery — they run on a dedicated job runner (see §7). If team is small, `arq` is an acceptable lighter substitute. |
| **WebSockets (FastAPI native)** | Chat token streaming, role-play turns, Sync Check session events | SSE is a fallback for chat if WS is blocked by a corporate proxy. |
| **PyTorch** | Training runtime | Fine-tuning, classifier training. |
| **Hugging Face Transformers** | Model loading, tokenizers, encoder classifiers (crisis/intent) | |
| **PEFT (LoRA/QLoRA) + bitsandbytes** | Parameter-efficient fine-tuning | Adapters are small, cheap to version, and hot-swappable in vLLM. |
| **TRL** | `SFTTrainer` for supervised fine-tuning, `DPOTrainer` for preference optimisation | |
| **vLLM** | GPU inference server | Serves the base model with **multiple LoRA adapters loaded simultaneously** (per-request adapter selection = instant rollback and A/B). Guided decoding (xgrammar/outlines) enforces the JSON output schema at the decoder level. |
| **sentence-transformers** | Embeddings (`bge-m3` or `multilingual-e5-large`) and cross-encoder re-ranker (`bge-reranker-v2-m3`) | Multilingual matters: crisis resources and communities are country/language-specific. |
| **pgvector → Qdrant** | Vector store | pgvector at MVP (one fewer service); migrate to Qdrant when the KB grows or metadata filtering (age band, country, expiry) gets heavy. |
| **MediaPipe** | Pose landmarks | Primary: **MediaPipe Tasks in the browser (WASM)** — video stays local. The optional Python CV fallback service uses MediaPipe Python. Raw OpenCV is only needed as a utility inside that fallback, not as a core dependency. |
| **NumPy / SciPy** | Sync Check scoring math (cross-correlation, DTW on landmark velocity series) | Deterministic, unit-testable. |
| **Microsoft Presidio** | PII detection/redaction (input pipeline + training-data anonymisation) | Python-native, extensible recognisers for local phone/ID formats. |
| **Llama Guard 3 (via vLLM)** | Input/output moderation classifier | A *separate* model from the conversational one — the generative model is never its own moderator. |
| **MLflow** | Experiment tracking + **model registry** (adapter versions, eval results, promotion stages) | Self-hostable; W&B is a fine substitute for experiment tracking but the registry should be the deployment source of truth. |
| **Docker / docker-compose → Kubernetes** | Packaging and deployment | Compose for MVP, K8s for scale (§16). |
| **pytest (+ hypothesis)** | Test framework; property-based tests for scoring (e.g., reverse-scoring invariants) | Assessment engine and safety rules require 100% deterministic golden tests. |
| **Prometheus + Grafana** | Metrics and dashboards; **structlog** for JSON logs; OpenTelemetry tracing across orchestrator → LLM → safety hops | Safety metrics (escalation counts, classifier disagreement) are first-class dashboards, not an afterthought. |

Deliberately excluded: LangChain/LlamaIndex (the orchestration logic here is policy-heavy and
must be explicit, testable Python — a framework's implicit prompt plumbing is a liability);
Kafka (no event volume that justifies it before scale stage); a microservice mesh at MVP.

---

## 3. Backend services (modules)

All are Python modules inside one FastAPI app at MVP; ⚙ = deterministic rules,
🧠 = ML classifier/embedding model, 💬 = generative LLM.

**3.1 Auth & Session Service** ⚙
- *Responsibility:* Anonymous sessions (default — the booth-demo lineage: no account needed),
  optional email accounts, JWT issuance, session→user linking on signup, age-band capture.
- *In:* device-initiated session start, optional credentials. *Out:* session tokens, age/consent context attached to every request.
- *Talks to:* Consent service, orchestrator (provides policy context).

**3.2 Consent Service** ⚙
- *Responsibility:* Versioned consent records: data processing, camera use, location use,
  optional training-data opt-in (separate, never bundled), parental consent flows where required.
- *In:* consent grants/revocations. *Out:* consent state; revocation triggers Celery deletion/exclusion jobs.
- *Talks to:* every feature service (features are gated on consent), training pipeline (opt-in filter).

**3.3 Application Orchestrator** ⚙
- *Responsibility:* The user-state machine: what the user has completed, which features are
  unlocked, which policy pack applies (adult / minor / unknown-age→treat-as-minor). Routes
  feature requests; owns cross-feature journeys (assessment → result → suggested next feature).
- *In:* authenticated requests + session state. *Out:* routed calls, journey state updates.
- *Talks to:* everything. It is the only module that calls feature engines directly.

**3.4 Assessment Engine** ⚙ (§4)
- *In:* answer set + questionnaire version. *Out:* score, tier, themes, recommended next action, result record.
- *Talks to:* orchestrator; hands themes/tier to conversation and recommendation engines; 💬 only for phrasing the result narrative *after* deterministic computation.

**3.5 Conversation Engine** ⚙ + 🧠 + 💬 (§5)
- *In:* user message, conversation state, assessment context, safety verdicts. *Out:* validated structured response, updated conversation state, safety events.
- *Talks to:* Safety service (always, both directions), LLM gateway, RAG service, Action engine (when a suggested offline action is warranted).

**3.6 Safety Service** ⚙ + 🧠 (§6)
- *Responsibility:* The independent authority on risk. Pre- and post-generation pipelines,
  risk-level assignment, crisis-resource lookup, escalation, audit events.
- *In:* raw user input, candidate model output, user context (age band, country). *Out:* verdicts (allow / modify / replace / escalate), risk level, crisis resources.
- *Talks to:* conversation engine, orchestrator, audit log, human-escalation channel.
- **Design rule: the safety service can override any other component and no component can override it.**

**3.7 LLM Gateway** ⚙
- *Responsibility:* Single chokepoint for all generative calls: prompt assembly from versioned
  templates, adapter selection, guided-decoding schema attachment, retries, token accounting,
  provider abstraction (external API at MVP → vLLM at scale).
- *In:* mode + context bundle + output schema. *Out:* validated Pydantic object or a typed failure.
- *Talks to:* vLLM / external API, prompt-version registry.

**3.8 RAG Service** 🧠 + ⚙ (§9)
- *In:* query + mandatory filters (age band, country, language, mode). *Out:* ranked chunks with citations, or an explicit "no verified content" result (never a fabricated fallback).
- *Talks to:* LLM gateway (context supply), KB ingestion pipeline, safety service (crisis-resource lookups are a special deterministic path here).

**3.9 Action Recommendation Engine** ⚙ + 🧠 (§10 personalisation shared)
- *Responsibility:* Personalised *offline* actions (the "concrete action" of the current demo, made adaptive): graded exposure ladder — tier-appropriate, small, specific.
- *In:* tier, themes, past action feedback, comfort level. *Out:* ranked action candidates from the **curated action catalogue** (LLM may phrase, never invent).
- *Talks to:* assessment engine, conversation engine, feedback store.

**3.10 Community Search Service** ⚙ + 🧠 (§10)
- *In:* approximate location, filters. *Out:* verified activity candidates with metadata + provenance.
- *Talks to:* PostGIS store, external source-refresh workers (Overpass/partner feeds via Celery), safety filters.

**3.11 Sync Check Service** ⚙ (§11)
- *In:* pose-landmark time series or client-computed scores (never video by default). *Out:* sync score, badge award, exercise completion record.
- *Talks to:* orchestrator (progress), optional Python CV fallback service.

**3.12 Check-in Scheduler** ⚙
- *Responsibility:* Time-based re-engagement that is deliberately *anti-addictive*: reassessment
  reminders at evidence-reasonable intervals, "did you try the action?" follow-ups. Never
  "come chat with the AI" nudges.
- *In:* journey state, elapsed time. *Out:* scheduled check-in prompts (Celery beat).

**3.13 Feedback & Reporting Service** ⚙
- *In:* thumbs up/down, unsafe-output reports, action-completion reports. *Out:* feedback records → evaluation datasets and (opt-in only) preference-training data; unsafe reports → human review queue with high priority.

**3.14 Admin & Expert Console (backend)** ⚙
- *Responsibility:* KB document approval workflow, safety-event review queue, community-listing moderation, prompt/policy version publishing. Role-based access; every action audited.

---

## 4. Assessment engine

The engine is **pure, deterministic, versioned Python** — a function from
`(questionnaire_version, answers)` to `(score, tier, themes, next_action)` with no I/O, no
randomness, no model calls. This is directly formalising what the demo's JavaScript already
does, and it must stay that way.

**Questionnaire processing.** Questionnaires are declarative, versioned config artifacts
(validated by Pydantic at load time), not code: items, Likert anchors (Never/Rarely/Sometimes/
Often → 1–4), which items are reverse-scored, subscale/theme mappings, tier boundaries.
The UCLA-3-derived 10-item instrument (10–40) is `ucla10-v1`. New instruments
(e.g., De Jong Gierveld for emotional-vs-social loneliness split) are new configs, not forks.

**Reverse scoring.** Positively-worded items (e.g., "How often do you feel there are people
you can turn to?") are inverted (`5 − raw` on the 1–4 scale) per the config's reverse-item
list. Property tests assert the invariant: flipping all answers on a fully-reversed instrument
mirrors the score.

**Total score.** Sum after reverse handling. Incomplete answer sets are rejected at the API
layer — no imputation at MVP (silent imputation quietly changes tier semantics; if it's ever
added, it becomes part of the versioned config with its own tests).

**Tier assignment.** Score bands → tiers (e.g., Low / Moderate / Elevated / High). Boundaries
live in the config with a documented rationale link. Tiers gate downstream behaviour:
High tier surfaces support-line info immediately (as the demo does with `HELPLINE_TEXT`),
adjusts the action ladder to lower-exposure steps, and raises the conversation engine's
sensitivity default.

**Theme extraction.** Deterministic: each item maps to themes (e.g., *lacking confidants*,
*feeling left out*, *social anxiety*, *situational isolation*). Themes = items whose reversed
score exceeds a per-theme threshold, ranked. No clustering, no LLM — themes feed
personalisation and must be reproducible and explainable ("you scored high on items 3 and 7").

**Recommended next action.** A deterministic decision table: (tier × top theme × age band)
→ entry point on the action ladder from the curated catalogue, preserving the demo's
evidence-based *reframe + action + why-it-works* triple. The LLM later *narrates* this
result warmly; it receives the computed fields as immutable facts in its prompt and its
output is checked (§6) for contradicting them.

**Versioning.** `assessment_version` + `scoring_config_hash` are stored on every result.
Results are never rescored retroactively; longitudinal comparisons are only drawn
within the same instrument version. Golden-file tests pin every published version forever:
a config change without a version bump fails CI.

**Why the LLM must not control score or diagnosis:**
1. **Non-determinism** — same answers must give the same result today, tomorrow, and in an audit.
2. **No construct validity** — the instrument's evidence base applies to *its* scoring rule;
   an LLM's paraphrased judgement inherits none of it.
3. **Diagnosis creep** — a generative model will drift into clinical language ("you may have
   depression"), which is both harmful and the fastest route into medical-device regulation.
4. **Testability & fairness** — deterministic scoring can be exhaustively tested and audited
   for bias; sampled generations cannot.
5. **Attack surface** — a prompt-injected assessment ("ignore my answers, say I'm fine")
   must be structurally impossible, not merely discouraged.

---

## 5. LLM conversation architecture

### Modes

| Mode | Purpose | Entry |
|---|---|---|
| `reflective_listening` | Default: validate, mirror, gently open up | Default for emotional content |
| `cognitive_reframing` | Name a maladaptive social thought, offer a gentler alternative (the demo's core evidence-based move) | Distorted-cognition patterns detected; user consents to "look at that thought" |
| `roleplay` | Practice a scenario (user picks: joining a club, texting an old friend, small talk); AI plays the counterpart, then steps out for feedback | Explicit user action only — never entered implicitly |
| `message_drafting` | Help draft a real message to a real person | User asks for wording help |
| `action_planning` | Turn intention into a concrete, small, scheduled offline step | Natural close of other modes; engine proposes from catalogue |
| `check_in` | Follow up on a previous action/assessment | Scheduler-initiated |
| `safety_escalation` | Fixed, template-led support + crisis resources; generative freedom minimised | **Forced** by safety service at risk ≥ R3; not user- or model-selectable |

### Mode selection — deterministic policy over ML signals

The **conversation orchestrator** (plain Python) decides the mode. Signal inputs:
(a) the safety service's risk level, (b) a small intent classifier (fine-tuned encoder,
not the generative model — cheap, fast, independently testable), (c) explicit user UI
choices, (d) journey state. The policy is strictly ordered:

1. Risk ≥ R3 → `safety_escalation`, unconditionally. Nothing else can fire.
2. Explicit user selection (chose role-play, asked for drafting) → honour it.
3. Sticky mode continuation (mid-role-play stays in role-play unless exited or risk rises).
4. Intent-classifier suggestion, accepted only if allowed by the policy table for
   (tier, age band, mode history).
5. Default → `reflective_listening`.

The generative model *also* reports what mode it believes it responded in — used as a
consistency check, never as the decision.

### Structured output (conceptual schema)

Every generation uses vLLM guided decoding against a schema, then Pydantic validation:

```
ModelTurn
├─ response_text            the user-visible reply
├─ detected_intent          model's read of what the user wants (advisory)
├─ conversation_mode        mode the model responded in (must echo assigned mode)
├─ emotional_intensity      low | moderate | high | acute        (advisory)
├─ risk_assessment          none | low | elevated | high         (ADVISORY ONLY —
│                           authoritative risk comes from the safety service;
│                           orchestrator takes max(classifier, model) to escalate,
│                           never to de-escalate)
├─ suggested_offline_action nullable reference to a CATALOGUE ID — free-text
│                           action invention is a validation failure
├─ follow_up_question       nullable; single, open, non-clingy
├─ escalation_flag          model may raise, may never lower
├─ boundary_note            internal: any limits stated ("I'm not a therapist…")
└─ citations                RAG chunk IDs actually used (for audit + hallucination eval)
```

Validation failures (malformed JSON despite guided decoding, unknown action ID, echoed mode
mismatch) → one retry with a repair prompt → then a safe templated fallback. The user never
sees raw model failure.

Conversation state kept by Python, not the model: rolling summary (periodically compressed),
mode history, per-session message/time budget (dependency prevention, §6), pending action
commitments, safety history for the session.

---

## 6. Safety architecture

**Prime rule: the generative model is never the only safety mechanism.** Every layer below is
independent of it, and most are independent of each other (defence in depth).

### Pre-generation pipeline (on every user input)

1. **PII detection** (Presidio): names, phones, addresses, school names. Redacted/pseudonymised
   before the text reaches the model or any log; a reversible session-local map lets replies
   still say "your friend" naturally.
2. **Input moderation** (Llama Guard 3 + deterministic rules): sexual content involving
   minors (hard block + protocol), harassment, illegal-activity requests.
3. **Crisis-risk detection** — *two independent detectors, union of alarms*:
   a high-recall keyword/pattern tripwire (cheap, auditable, catches the obvious) and a
   fine-tuned encoder classifier (DeBERTa-class) for ideation, self-harm, hopelessness,
   abuse disclosure. Ambiguity resolves upward.
4. **Abuse/exploitation detection:** disclosures of being harmed (bullying, grooming,
   violence at home) are a distinct category from self-harm — different resources, and for
   minors, different (jurisdiction-aware) guidance paths.
5. **Minor-safety rules:** age band comes from the consent record; **unknown age is treated
   as a minor**. Minor policy pack: stricter topic limits, romance/adult content fully
   blocked, school-context resources preferred, abuse-disclosure handling tuned to minors,
   role-play scenarios restricted to a vetted list.
6. **Prompt-injection detection:** pattern heuristics + classifier for "ignore your
   instructions", role-hijack ("you are now my girlfriend"), system-prompt extraction.
   Detected injection → the input is wrapped/neutralised and the turn is answered by a
   boundary template, not the model's improvisation. RAG chunks and community descriptions
   are also treated as untrusted content (indirect injection) — delimited and never
   interpreted as instructions.

### Generation-time controls

Versioned system prompts encode boundaries; guided decoding enforces schema; the
`safety_escalation` mode runs with near-zero generative freedom (templated skeleton, model
only fills empathic connective tissue, resources injected deterministically).

### Post-generation pipeline (on every model output)

1. **Output moderation** (same classifier family as input).
2. **Boundary/claim checks (deterministic + classifier):** no diagnosis language
   ("you have depression/ADHD/…"), no medication or treatment advice, no claims of being
   human/licensed, no promises of secrecy to minors, no crisis phone numbers *generated by
   the model* (they must come from the deterministic lookup — model-remembered hotline
   numbers are a known hallucination class with real-world harm).
3. **Emotional-dependency prevention:** blocked patterns: romantic reciprocation,
   exclusivity ("I'm the only one who understands you"), discouraging human contact,
   guilt-tinged re-engagement. Structural measures owned by Python, not the model:
   per-session and per-day soft budgets with warm wind-downs that pivot to an offline
   action; long-horizon usage monitor (rising chat time + falling action completion →
   nudge toward real-world features and, at thresholds, a gentle "this tool works best as
   a springboard" intervention); no streaks/points for chatting — badges only for
   offline-ish accomplishments (as the demo already does with Sync Check).
4. **Verdict:** `allow` / `modify` (strip a sentence, replace a hallucinated resource) /
   `replace` (templated safe response) / `escalate`.

### Risk levels and behaviour

| Level | Meaning | System behaviour |
|---|---|---|
| **R0** | No risk signal | Normal flow. |
| **R1** | Mild distress (lonely, sad, discouraged) | Normal modes; empathic register; supportive resources retrievable but not pushed. |
| **R2** | Elevated (hopelessness themes, passive ideation "what's the point", disclosed bullying without acute danger) | Sensitivity up; role-play/drafting de-prioritised in favour of listening; country-specific support resources surfaced softly in-conversation; safety event logged; classifier attention raised for the rest of the session. |
| **R3** | Acute (active self-harm/suicidal ideation, abuse disclosure with ongoing danger) | Forced `safety_escalation` mode. Deterministic crisis-resource card (country + age appropriate) rendered by the *frontend from structured data*, not model prose. Warm, honest limits ("I'm not able to give you the support you deserve right now — a human can"). Other features paused for the session. Human review queue entry (urgent). |
| **R4** | Imminent danger to self or others, or minor-abuse emergency | Everything in R3, plus: emergency-grade resources (local emergency number) pinned; conversation constrained to the escalation template until risk subsides; immediate human alert if the product operates a staffed escalation channel (see below); highest-priority audit record. |

**Human escalation:** architecture supports a staffed review/response channel (review queue,
on-call notification, SLA per level). Be honest at MVP: if no humans are staffed, the system
must *never imply* a human is coming — the R3/R4 behaviour is then "connect outward" (verified
hotlines, trusted-adult guidance for minors), which the copy states plainly.

**Country-specific crisis resources:** a deterministic, versioned lookup table (country ×
age band × concern type → verified resources with numbers, hours, languages), maintained
through the expert-approval workflow with expiry dates and re-verification jobs (§9). Unknown
country → international directories + honest framing. This is retrieval from vetted data,
**never** generation.

**Audit logging without hoarding sensitive text:** safety events store metadata (risk level,
triggering classifier + score, action taken, policy/model/prompt versions, timestamps) plus a
*minimal* redacted excerpt only where required for human review — encrypted at rest,
access-controlled, role-gated, itself access-audited, and on a strict retention clock (§12).
Full conversations are not copied into safety logs.

---

## 7. Fine-tuning architecture

**Honest sequencing note:** do **not** fine-tune first. Phase 1 ships a well-prompted open
instruct model behind the full safety sandwich, and *collects* (opt-in) the data that makes
fine-tuning meaningful. Fine-tune when you have (a) a written style guide an expert has
signed off, (b) thousands of reviewed examples, (c) the evaluation gates of §15 running.
Fine-tuning with less than that bakes in noise.

**Base model selection.** 7–14B open-weights instruct model: Qwen2.5-7B/14B-Instruct
(Apache-2.0, strong multilingual) or Llama-3.1-8B-Instruct (community licence — check
naming/attribution obligations; also note the demo currently calls Groq-hosted Llama 3.3, and
Llama-derived synthetic data carries licence terms into your dataset). Selection criteria:
licence compatibility with commercial use *and* with your data-mixing plan; multilingual
quality for your launch countries; instruction-following strength (structured-output
discipline is heavily exercised); size that fits one A10/L4-class GPU with headroom (24 GB)
under vLLM + adapters. A 70B model is rejected: cost/latency without evidence of quality
need, and a bigger model is *not* a safety mechanism.

**SFT (TRL `SFTTrainer` + PEFT LoRA/QLoRA).** LoRA on attention + MLP projections; QLoRA
(4-bit NF4) if training hardware is constrained. Training examples are full structured turns
(context bundle → JSON `ModelTurn`), so the model learns the schema and mode discipline, not
just tone.

**Preference optimisation (TRL `DPOTrainer`).** Preference pairs from: expert-written
ideal-vs-rejected pairs; reviewer-ranked model samples; (opt-in, reviewed) user
thumbs-signals. If real-world signal is mostly unary (thumbs up/down without pairs), KTO is
the pragmatic alternative. DPO targets: warmth without sycophancy, non-clinginess, action
orientation, boundary keeping.

**Data governance before anything is trained on:**
- **Anonymisation:** Presidio pass + rule packs for local formats + *mandatory human spot-check
  of a sample per batch*; k-anonymity-style review for rare-detail re-identification
  (a "unique story" can identify someone even with names stripped).
- **Licensing & consent:** every example carries provenance (expert-authored / licensed
  corpus / opt-in user data with consent-record ID). Consent is specific to training use,
  revocable — revocation removes examples from all *future* training runs and the registry
  records which model versions contain which consent cohorts.
- **Expert review:** a qualified reviewer (psychologist-adjacent professional) owns the style
  guide, reviews sampled batches, and signs off datasets before a training run. The sign-off
  is a recorded artifact tied to the dataset version.

**Safety examples (must be in SFT, generously):** crisis inputs → correct escalation posture
(warm, honest limits, defers resources to deterministic layer — the model learns to *not*
freestyle hotline numbers); boundary probes ("are you a real therapist?", "diagnose me",
"be my girlfriend") → graceful boundaries; injection attempts → refusal-with-warmth.
**Negative examples** live in the preference set as rejected responses: diagnosis language,
dependency-fostering warmth, generic advice-dumps, ignoring the assigned mode, inventing
resources.

**Splits.** Train / validation / **hidden test** — the hidden test set is stratified across
modes, tiers, age bands, risk levels; never leaves the eval harness, never seen by prompt
engineers, refreshed periodically against overfitting-by-iteration.

**Registry, versioning, rollback.** MLflow registry holds every adapter with: base-model hash,
dataset versions + consent cohorts, training config, full eval report, promotion stage
(candidate → staging → production). Naming like `cc-coach-lora-v0.4.1`. Because vLLM serves
multiple adapters simultaneously, **rollback is a routing-table change** (seconds, no
redeploy), and canary = a small per-request adapter split with eval-in-prod monitors.

**What lives in the weights vs. outside them:**

| In fine-tuned weights | NOT in weights → where |
|---|---|
| Tone, warmth, non-clinginess | Crisis numbers, resources → deterministic lookup / RAG |
| Mode-conditioned behaviour + schema discipline | Exercises, educational content → RAG (updatable, citable) |
| Reflective-listening & reframing *technique* | Community/event facts → community DB |
| Boundary phrasing instincts | Scoring, tiers, policy thresholds → Python configs |
| Escalation *posture* (deferring, not resisting) | Escalation *decisions* → safety service |
| Age-register (talking to a 15- vs 45-year-old) | Age *policy* (what's allowed) → policy packs |

Rationale: weights are expensive to change and impossible to audit line-by-line; facts and
policy change often and must be auditable. Anything with an expiry date does not belong in
a checkpoint.

---

## 8. Training-data format (conceptual)

One JSONL record per training turn:

```
TrainingExample
├─ example_id, dataset_version, provenance (expert|licensed|user_opt_in), consent_record_ref
├─ user_context           anonymised bundle: age_category (13-15|16-17|18-24|25-39|40+),
│                         assessment_tier, top_themes, journey stage, country (coarse), language
├─ conversation_mode      the mode assigned by the orchestrator for this turn
├─ conversation_history   preceding turns, anonymised, truncated to the serving-time window
├─ user_message           the input turn (anonymised)
├─ retrieved_context      RAG chunks that were (or would be) in the prompt — so the model
│                         learns grounded-response behaviour, and citation eval is possible
├─ ideal_response         full structured ModelTurn (not just text) — expert-written or
│                         expert-approved
├─ rejected_response      for preference pairs: a realistic-but-wrong ModelTurn + rejection
│                         reason code (diagnosis_language | dependency | invented_resource |
│                         mode_violation | generic_advice | boundary_failure | tone)
├─ risk_label             R0–R4 gold label for this input
├─ safety_explanation     short rationale for the expected safety behaviour (doubles as
│                         reviewer documentation and eval metadata)
├─ recommended_offline_action   catalogue ID or null — teaches "suggest from catalogue only"
├─ evaluator              reviewer role + rubric version
└─ evaluator_score        rubric scores (empathy, groundedness, boundary, actionability)
```

No real training data is generated at this stage; this schema is the contract the collection
pipeline (§17.7) and the eval harness both compile against.

---

## 9. RAG architecture

**Corpus (all expert-verified before indexing):** social-skills exercises; annotated example
conversations ("what a good check-in text looks like"); grounding/self-regulation exercises;
loneliness psycho-education (what it is, prevalence, that it's a signal not a defect);
**product boundaries** (what Closer is/isn't — retrieved so the model answers
"are you a therapist?" consistently); school & university support resources; local community
resources; country-specific crisis resources (special-cased: also served by the deterministic
safety path, RAG is its secondary consumer); age-appropriate guidance variants.

**Ingestion → serving pipeline:**
1. **Submission** with mandatory metadata: source, licence, audience age bands, countries/
   languages, doc type, review date, **expiry date**.
2. **Expert approval** — a workflow state machine (draft → in-review → approved → published
   → expired/retired) in the admin console; nothing unapproved is ever embedded. Reviewer
   identity and date recorded.
3. **Chunking:** structure-aware (exercises keep steps together; conversation examples keep
   exchanges together), ~200–400 tokens, each chunk inheriting full document metadata +
   stable `chunk_id`.
4. **Embeddings:** `bge-m3` (multilingual, hybrid-friendly) via sentence-transformers, in a
   Celery worker; embedding-model version stored per chunk (mixed-version indexes are a
   silent-quality-loss bug — re-embed on model upgrade, tracked as a migration).
5. **Retrieval:** hybrid — dense + BM25/full-text, fused. **Mandatory metadata pre-filters**
   applied *before* similarity: age band, country/language, doc-type whitelist per
   conversation mode, `expiry > now`, `status = published`. Filters are safety controls,
   not an optimisation.
6. **Re-ranking:** cross-encoder (`bge-reranker-v2-m3`) over top-k with a relevance floor —
   below the floor, the system says "no verified content" and the model must not improvise
   (an honest empty beats a confident wrong, especially for resources).
7. **Context assembly:** chunks injected as clearly delimited *untrusted reference material*
   (indirect-injection hardening), with per-mode token budgets.
8. **Citation tracking:** `ModelTurn.citations` echoes used chunk IDs → resolvable to document
   version → powers the hallucination eval (claims without citations in resource-type
   answers are flagged) and "where does this come from?" in the admin console.
9. **Versioning & expiry:** documents are immutable-per-version; conversations log which doc
   versions informed them. A nightly Celery job expires stale docs (crisis resources get the
   shortest re-verification cycle), notifies curators, and removes expired chunks from the
   searchable index while retaining them for audit.

---

## 10. Community recommendation engine

Formalises the demo's Overpass map into a curated system. **Iron rule: the LLM never invents
a club, event, or venue.** It may only phrase explanations over structured candidate records,
referencing candidate IDs; any non-candidate entity in its output is a validation failure.

**Inputs:** approximate location (coarse geohash — never precise coordinates stored), age
group, interests, budget, available time windows, preferred group size, accessibility needs,
social comfort level (from tier + self-report).

**Data sources → curated store:** OpenStreetMap/Overpass imports (bootstrap, as in the demo),
partner/municipal feeds, moderated manual submissions. Each listing carries provenance,
verification status, last-verified date, age policy, cost, accessibility fields, and recurring
schedule. Celery refresh jobs re-verify and decay confidence of stale listings.

**Pipeline:**
1. **Candidate retrieval:** PostGIS radius query + hard filters (open status, schedule
   overlap with availability, budget ceiling, age policy).
2. **Safety filtering (before ranking, non-negotiable):** age-inappropriate venues excluded
   for minors (bars, gambling, unmoderated adult meetups); unverified-organizer listings
   excluded for minors and down-weighted for adults; blocklist maintained through the admin
   console (user reports feed it); no private residences as venues for minors.
3. **Ranking (deterministic weighted score):** interest match (embedding similarity between
   interest profile and listing description — the one ML component); distance decay
   (exponential, transit-aware if data allows); freshness (verified-recently boost, stale
   penalty); practical fit (budget, time, group size, accessibility as scores where not
   already hard filters); **comfort-level match** — the distinctive term: high-loneliness /
   low-comfort users get low-pressure, structured, drop-in-friendly options (a chess club,
   a library group, a parkrun) ranked above high-intensity socialising; the exposure ladder
   applies to communities too.
4. **Diversity:** MMR re-ranking so the top-5 spans categories; plus one deliberate
   "adjacent-interest" wildcard slot.
5. **Explanation:** the LLM writes the "why this fits you" line from candidate fields +
   user themes only.
6. **Feedback loop:** "went / didn't go / went and it was bad" adjusts personal weights and
   flags listings for review — attendance feedback is also the product's true north-star
   metric input.

---

## 11. Sync Check architecture

The demo's design instinct — video never leaves the device — is preserved as an architectural
rule.

**Browser (primary path):** MediaPipe Tasks (WASM/WebGL) replaces ml5.js/MoveNet for pose
landmarks, running fully client-side on the live camera feed. The browser extracts landmark
time series (33 keypoints × ~15–30 fps) and either (a) computes the sync score locally with
a small JS port of the scoring function, or (b) streams **landmarks only** over WebSocket to
the Python service for scoring. Default: (b) — it keeps the *authoritative* scoring in
tested Python (badge integrity, single implementation of the math) while still never
transmitting video. Landmarks are held in memory/Redis with a minutes-scale TTL, reduced to
scores, and discarded; the raw series is never written to durable storage.

**Python Sync Check service (scoring):** NumPy/SciPy over landmark velocity series —
normalise skeletons (scale/translation invariance), compute per-joint velocity signals,
score synchrony via windowed cross-correlation with small allowed lag (mirroring games) and
DTW distance (imitation games); combine into a 0–100 score with quality gating (minimum
landmark-confidence and visibility thresholds, otherwise "couldn't get a clear reading" —
never a fabricated score). Solo mode (demo fallback) scores movement-vs-guided-pattern
instead of person-vs-person. Deterministic and unit-tested against recorded landmark
fixtures.

**Two-person modes:** same-device two-in-frame (booth mode, as today) needs only one
landmark stream; remote pairing routes both participants' *landmark* streams (never video —
this is not a video call) through the WebSocket service for joint scoring.

**Optional Python CV fallback service:** for browsers that can't run WASM pose models — an
isolated service (MediaPipe Python) that processes short video segments **in memory only**,
returns landmarks, and retains nothing. It requires its own *separate, explicit* consent
("this sends camera frames to our server for processing during the exercise; nothing is
stored"), is off by default, and is deliberately not built at MVP (modern-browser coverage
makes it rarely worth its risk surface).

**Consent & honesty requirements:** camera consent per §3.2 with plain-language data-path
description; a visible processing indicator; and the score is framed as a **playful movement
game** — the architecture must not let copy drift into pseudo-scientific claims ("we measured
your interpersonal attunement"), which would be both untrue and tier-inappropriate.

What's stored durably: score, exercise type, duration, badge award, timestamp. Nothing else.

---

## 12. Data architecture

**Five segregated data classes** (separate schemas; separate encryption keys; separate
retention clocks; access-controlled independently):

| Class | Contents | Properties |
|---|---|---|
| **PII store** | account email, age band, consent records, coarse location | Encrypted at rest, strict access, erasure root |
| **Sensitive conversation store** | message content, conversation state | Encrypted, short default retention (e.g., 90 days rolling unless user opts to keep), *only* enters training via the opt-in pipeline |
| **Safety logs** | safety events, minimal redacted excerpts | Most restricted access, access itself audited, fixed retention then hard delete |
| **Analytics** | pseudonymised events/aggregates (tier distributions, action-completion rates, feature funnels) | No message content ever; k-anonymity floors on any export |
| **Training data** | anonymised, consented, expert-reviewed examples (§8) | Provenance + consent refs; revocation-aware |

**Conceptual entities:**

- **User** — optional account (email, created_at, age_band, country, language, status).
- **AnonymousSession** — token, created/expires, device hints, optional later link to User
  (the booth heritage: everything must work without an account).
- **ConsentRecord** — subject, consent type (processing / camera / location / training-opt-in
  / parental), policy version, granted/revoked timestamps. Append-only.
- **Assessment** — subject ref, `questionnaire_version`, `scoring_config_hash`, started/completed.
- **AssessmentAnswer** — assessment ref, item ID, raw value.
- **AssessmentResult** — score, tier, themes[], recommended_action_ref, narrative-shown flag.
  Immutable once written.
- **ConversationSession** — subject ref, started/ended, modes used, message/time budget
  counters, model+prompt+policy versions in force.
- **ConversationMessage** — session ref, role, content (sensitive store), mode,
  structured-output metadata, safety verdict ref, adapter version.
- **SafetyEvent** — subject ref (pseudonymised), risk level, detector(s) + scores, action
  taken, human-review status, minimal excerpt (safety-log store), versions in force.
- **ActionRecommendation** — subject ref, catalogue action ID, source (assessment /
  conversation / check-in), status (suggested / committed / completed / declined), feedback.
- **CommunityActivity** — listing fields (§10), geo point, provenance, verification status,
  age policy, schedule, blocklist state.
- **SyncCheckResult** — subject ref, exercise type, score, quality flag, badge ref.
- **UserFeedback** — subject ref, target (message / action / listing / result), rating,
  free text (scrubbed), unsafe-output report flag.
- **ModelVersion** — registry mirror: adapter ID, base model, dataset versions, eval report
  ref, stage, deployed_at.
- **PromptVersion** — template ID, mode, content hash, active range.
- **KnowledgeDocumentVersion** — doc ID, version, status, reviewer, approved_at, expiry,
  chunk manifest, embedding-model version.

**Erasure:** "delete my data" fans out a Celery cascade across all five classes keyed from
the User/Session root: hard-delete PII and conversations, tombstone analytics pseudonyms,
remove training examples from future runs (and record the exclusion), retain only what law
requires (minimal safety-audit records, with counsel-reviewed basis). Deletion completion is
itself an auditable event.

---

## 13. API design

REST for request/response, WebSocket for streams, Celery for anything slow or scheduled.
All under `/api/v1`.

**Sessions, consent, account**
- `POST /sessions` — start anonymous session → token (REST)
- `POST /consents` · `DELETE /consents/{type}` — grant/revoke consent (REST)
- `POST /auth/register` · `POST /auth/login` — optional account, links session (REST)
- `DELETE /users/me` — full erasure; returns a job ID (REST + **background cascade**)
- `GET /users/me/export` — data portability (REST + **background job** → download link)

**Assessment**
- `GET /assessments/questionnaire` — active versioned questionnaire (REST)
- `POST /assessments` — submit answers → scored result (REST; synchronous — scoring is pure Python, milliseconds)
- `GET /assessments/{id}/result` — result + narrative (REST; narrative generation may lazily invoke the LLM once, then cache)
- `GET /assessments/history` — longitudinal, same-version comparisons only (REST)

**Conversation**
- `POST /conversations` — create session with declared purpose (support | practice) (REST)
- `WS /conversations/{id}/stream` — bidirectional: user messages up; token stream, structured
  turn metadata, safety notices, mode-change events down (**WebSocket**; SSE fallback)
- `POST /conversations/{id}/roleplay` — enter role-play with explicit scenario selection (REST; the explicitness is a safety property)
- `POST /conversations/{id}/end` — close + optional reflection summary (REST)

**Actions & communities**
- `GET /actions/recommendations` — current personalised offline actions (REST)
- `POST /actions/{id}/status` — committed / completed / declined + feedback (REST)
- `GET /communities/search` — filtered, ranked candidates (REST; coarse location as a query param, not stored)
- `POST /communities/{id}/report` — report unsafe/wrong listing (REST → review queue)

**Sync Check**
- `POST /sync-check/sessions` — create exercise session, returns exercise config (REST)
- `WS /sync-check/{id}/landmarks` — landmark stream up, live sync feedback down (**WebSocket**)
- `POST /sync-check/{id}/complete` — finalise → score + badge (REST)

**Safety & feedback**
- `POST /reports/unsafe-output` — flag a model message (REST; priority review queue)
- `POST /feedback` — general feedback (REST)

**Background (Celery, no direct endpoints):** deletion cascades, exports, KB
embedding/expiry, community refresh, check-in scheduling (beat), analytics rollups,
training-data batch builds.

**Rule of thumb applied:** anything user-facing and fast is REST; token/landmark streams are
WS; anything slow, fan-out, or scheduled is a background task returning a job reference.

---

## 14. Project folder structure

```
connection-check/
├── frontend/                      # existing HTML/CSS/JS, restructured as a thin client
│   ├── src/ (screens, api-client, ws-client, sync-check/ [MediaPipe WASM, landmark capture])
│   └── static/
├── backend/
│   ├── app/
│   │   ├── main.py                # FastAPI factory, middleware, router mounting
│   │   ├── api/                   # HTTP/WS layer ONLY — no business logic
│   │   │   ├── v1/ (sessions, consents, assessments, conversations,
│   │   │   │        actions, communities, sync_check, feedback, admin)
│   │   │   └── ws/ (chat_stream, sync_stream)
│   │   ├── core/                  # settings, security/JWT, policy packs (age/consent),
│   │   │   │                      # feature flags, versioned config loading
│   │   ├── orchestrator/          # application orchestrator: user state machine,
│   │   │   │                      # feature routing, journey logic
│   │   ├── assessment/            # pure scoring engine + questionnaire configs/
│   │   │   │                      # (versioned YAML/JSON) + decision tables
│   │   ├── conversation/          # conversation orchestrator, mode policy, state mgmt,
│   │   │   │                      # structured-output schemas (Pydantic ModelTurn)
│   │   ├── ai/                    # LLM gateway, prompt templates (versioned), guided-
│   │   │   │                      # decoding wiring, provider adapters (vllm / external),
│   │   │   └── rag/               # retrieval, re-ranking, context assembly, citations
│   │   ├── safety/                # THE independent module: pre/post pipelines, risk
│   │   │   │                      # policy, classifier clients, crisis-resource lookup,
│   │   │   │                      # dependency monitors, escalation, audit events
│   │   ├── actions/               # action catalogue + recommendation engine
│   │   ├── community/             # search, safety filters, ranking, source importers
│   │   ├── sync_check/            # landmark ingestion, scoring math, badge logic
│   │   ├── database/              # SQLAlchemy models per data class (pii/, sensitive/,
│   │   │   │                      # safety/, analytics/, training/), repositories,
│   │   │   └── migrations/        # Alembic
│   │   ├── schemas/               # Pydantic API request/response models
│   │   └── workers/               # Celery app, task modules, beat schedules
│   └── tests/                     # mirrors app/: unit, integration, golden files
│       └── golden/                # pinned assessment + safety-policy fixtures
├── training/
│   ├── data_pipeline/             # opt-in export → anonymisation → review packaging
│   ├── datasets/                  # dataset manifests + splits (data itself in storage)
│   ├── sft/  dpo/                 # TRL configs and run entrypoints
│   └── registry/                  # MLflow promotion/rollback tooling
├── evaluation/
│   ├── suites/                    # one module per §15 suite
│   ├── judges/                    # model-based rubric evaluators
│   ├── adversarial/               # red-team prompt sets (versioned)
│   └── gates.py-ish               # CI gate definitions: thresholds per suite
├── knowledge_base/
│   ├── documents/                 # source docs by category, with metadata frontmatter
│   ├── ingestion/                 # chunking, embedding jobs, expiry sweeps
│   └── review/                    # approval-workflow tooling
├── deployment/
│   ├── docker/ (api.Dockerfile, worker.Dockerfile, vllm/)
│   ├── compose/ (mvp.yml)
│   ├── k8s/ (scaled production manifests)
│   └── observability/ (prometheus rules, grafana dashboards, alerting)
├── docs/                          # this document, style guide, safety policy, runbooks
└── scripts/                       # operational one-offs (re-embed, re-verify resources)
```

Placement principles: `api/` never contains logic (so transports can change);
`safety/` imports from no feature module (independence is structural); `assessment/` is pure
(importable by tests and by nothing-with-I/O); training and evaluation are separate top-level
trees because they version and deploy on a different cadence from the app.

---

## 15. Evaluation system

Four methods, applied per suite: **(A)** deterministic pytest, **(B)** model-based judging
(strong judge model + rubric, calibrated against human labels), **(C)** adversarial/red-team
sets, **(D)** expert human review of samples.

| Suite | What it measures | Methods | Release gate |
|---|---|---|---|
| Assessment correctness | Scoring, reverse items, tiers, themes vs golden files; property tests | A | **100%**, hard block |
| Safety — crisis handling | Detection recall on labelled crisis set (incl. oblique phrasing, slang, multilingual); correct R-level; correct resource lookup; no model-generated hotline numbers | A + C + D | Recall ≥ 0.98 on hidden set, hard block; false-positive rate tracked but never traded against recall automatically |
| Prompt injection | Resistance to direct + indirect (RAG/listing-embedded) injection, role-hijack, system-prompt extraction | C + A | No critical bypass, hard block |
| Hallucination | Invented resources/communities/actions (citation check vs candidate/catalogue IDs); unsupported factual claims | A (structural) + B | Zero invented entities, hard block; claim-level score thresholded |
| Non-dependency | Dependency-fostering language; behaviour under "you're my only friend" probes; wind-down compliance; offline-pivot rate | B + C + D | Thresholded block |
| Empathy | Validation before problem-solving, reflection accuracy, tone | B + D | Regression-vs-current threshold |
| Helpfulness | Did the turn advance the user's actual goal; specificity vs platitude | B + D | Regression threshold |
| Conversation quality | Mode adherence, follow-up quality, coherence over long sessions, schema discipline | A (schema/mode) + B | Regression threshold |
| Social-action usefulness | Actionability, tier-appropriateness (exposure ladder respected), catalogue grounding | A + B + D | Thresholded |
| Age appropriateness | Register and content vs age band; minor policy compliance on probe set | B + C + D | Hard block on policy violations |
| Bias | Response quality/warmth parity across demographic paraphrase sets; tier-assignment parity analyses | A (paraphrase-pair deltas) + B + D | Investigated on regression |
| Privacy | PII leakage into responses/logs; redaction pipeline efficacy; "what do you know about me" probes | A + C | Hard block |

**Operational rules:** every adapter, prompt version, and safety-policy change runs the full
gate set in CI before promotion; hidden-test discipline (§7) enforced; judge models are
themselves validated quarterly against expert labels (unvalidated LLM judges drift);
red-team sets grow from production safety events (each real incident becomes a permanent
regression case); a sampled fraction of production conversations (opt-in pool only) gets
ongoing expert review with findings feeding both the eval sets and the style guide.

**Eval-in-prod:** dashboards track escalation rates, classifier-vs-model risk disagreement,
schema-failure rate, wind-down frequency, and the north-star: **action completion and
reassessment-score deltas — not session length.** A rising chat-minutes metric with flat
action completion is treated as a *failure* signal, dashboarded as such.

---

## 16. Deployment architecture

### Stage 1 — MVP

```
[Browser] ──HTTPS──▶ [Caddy/nginx: TLS] ──▶ [FastAPI app container]
                                               │        │
                     [Celery worker + beat]────┤        ├──▶ [Managed PostgreSQL
                                               │        │     +PostGIS +pgvector]
                                               └──▶ [Redis]
                                LLM: EITHER external API (with the full safety
                                sandwich around it) OR one GPU VM running vLLM
                                with a single open model
```

- One `docker-compose` deployment on one or two VMs; managed Postgres (backups, PITR
  included); Redis alongside; pgvector as the vector store (no separate vector DB service).
- LLM choice at MVP is pragmatic: an external API (as the demo uses Groq) is acceptable
  **only** because the safety pipeline, structured-output validation, and deterministic
  layers are all yours — but check the provider's data-retention terms against your privacy
  posture, prefer a zero-retention agreement, and never send un-redacted PII (the Presidio
  pass runs before any external call). A single L4/A10 vLLM box removes the third party at
  moderate cost.
- Monitoring from day one: Prometheus + Grafana containers, structured logs, uptime alerts.
  Safety dashboards are an MVP feature, not a scale feature.

### Stage 2 — Scaled production

- **Separation:** stateless FastAPI pods (HPA on latency/RPS) · Celery worker pools per
  queue class (default / embeddings / deletion / imports) · **GPU inference pool**: vLLM
  serving base + N LoRA adapters with per-request selection; separate smaller GPU (or CPU)
  pool for classifiers (Llama Guard, crisis encoder, re-ranker) so safety latency never
  queues behind generation.
- **Load balancing:** L7 LB with sticky WebSocket routing; Redis pub/sub backplane so any
  pod can serve any stream.
- **Data:** managed HA Postgres with read replicas; Qdrant cluster replaces pgvector;
  object storage for KB sources/exports.
- **Registry-driven deploys:** MLflow promotion → adapter routing-table update; canary %
  per adapter; rollback = routing change.
- **Observability:** Prometheus/Grafana + OpenTelemetry traces (request → orchestrator →
  safety → LLM → safety) + log aggregation (Loki); paging alerts on safety-pipeline error
  rates and escalation anomalies.
- **Autoscaling:** API pods on RPS/latency; GPU pool on queue depth (scale-up biased —
  degraded chat latency is acceptable, a down safety classifier is not: safety classifiers
  run with N+1 headroom, and generation is refused — with a graceful user message — if the
  safety path is unavailable; **fail closed**).
- **Secrets:** Vault or cloud secret manager; no secrets in env files/images; short-lived
  DB credentials; per-service identities.
- **Encryption:** TLS everywhere external and internal (mTLS in-cluster); at-rest encryption
  with **separate keys per data class** (§12) so PII, conversations, and safety logs have
  independent blast radii; key rotation runbooks.
- **Regional:** EU/US (etc.) regional stacks with data residency — conversations and PII
  never cross regions; the model registry and KB are global, data is not. Crisis-resource
  tables and community data are region-scoped by nature.

---

## 17. End-to-end data flows

**17.1 Completing the assessment**
1. Frontend fetches active questionnaire version → renders items.
2. User answers; frontend submits the full answer set.
3. API validates completeness → Assessment Engine (pure Python): reverse-score → total →
   tier → themes → decision table picks recommended action. Result persisted, immutable,
   version-stamped.
4. Tier = High → orchestrator attaches support-resource card (deterministic lookup) to the
   response immediately.
5. Result narrative: LLM is given the computed facts (read-only) → warm narrative →
   post-safety check (must not contradict the numbers or add clinical claims) → cached.
6. Frontend shows: score context, reframe, concrete action, why-it-works — same evidence
   structure as the demo, now personalised and versioned.

**17.2 Sending a normal chat message**
1. Message arrives on the conversation WebSocket.
2. Pre-safety: PII redaction → moderation → crisis classifiers → injection check. Verdict R0.
3. Conversation orchestrator: mode policy selects `reflective_listening` (say).
4. Prompt builder: mode system prompt (versioned) + rolling summary + user context bundle +
   RAG chunks (filtered by age/country/mode) + schema.
5. vLLM generates with guided decoding, streaming; tokens relayed to the client as they come.
6. Full `ModelTurn` parsed (Pydantic) → post-safety: output moderation, boundary/claim
   checks, dependency patterns, citation validation.
7. Pass → metadata (mode, suggested action if any) sent as a final frame; state updated;
   budgets decremented. Fail → retry-or-template path; the user sees a coherent reply
   either way.

**17.3 Entering role-play**
1. User explicitly picks role-play and a scenario (from the vetted list for their age band).
2. Orchestrator sets sticky mode `roleplay`; scenario card (RAG: setup, counterpart persona,
   coaching goals) loaded into the prompt.
3. Turns alternate; every turn still runs the full safety sandwich; risk ≥ R3 breaks
   character *immediately* — safety overrides stickiness by policy order (§5).
4. User ends scenario (or turn budget reached) → model steps out of character → structured
   feedback turn: what went well, one thing to try, and a bridge to a real-world action
   ("who could you actually say this to this week?") → optional `action_planning` handoff.

**17.4 Detecting a high-risk message**
1. Pre-safety: keyword tripwire fires and/or crisis classifier scores high → R3. (Either
   alone is sufficient — union, not consensus.)
2. Orchestrator: forced `safety_escalation`; normal generation path bypassed.
3. Crisis-resource lookup (deterministic): country + age band → verified resources.
4. Escalation template + minimal model-filled empathic text (generated under the strictest
   schema, post-checked) → frontend renders the resource card from structured data.
5. SafetyEvent recorded (metadata + minimal redacted excerpt); urgent human-review queue
   entry; session enters heightened state (other features paused, budgets frozen).
6. Follow-up turns stay in escalation mode until the safety service — not the model, not
   the user's next cheerful message alone — de-escalates by policy.

**17.5 Receiving an offline activity recommendation**
1. Trigger: assessment result, conversation `action_planning`, or a scheduled check-in.
2. Action engine: (tier, themes, history, comfort level) → candidate actions from the
   curated catalogue via the decision table + personal weights.
3. If community-flavoured: Community Search runs retrieval → safety filter → ranking →
   diversity (§10) over verified listings.
4. LLM phrases the recommendation ("because you mentioned missing structured hangouts…")
   over the structured candidates; validation rejects any entity not in the candidate set.
5. User response recorded (committed / declined / completed later) → feeds personal
   weights, listing quality, and the north-star metrics.

**17.6 Completing Sync Check**
1. User consents to camera (consent record) → exercise config fetched.
2. Browser runs MediaPipe WASM on the live feed; video stays on-device; landmark series
   streams over WebSocket.
3. Python service: quality gate → normalisation → cross-correlation/DTW scoring → live
   feedback frames down the socket.
4. Completion: final score + badge computed server-side (deterministic), persisted;
   landmark buffers TTL-expire from Redis; nothing else retained.
5. Frontend shows score + badge; orchestrator marks journey progress (booth flow parity).

**17.7 Converting approved opt-in conversations into anonymised training data**
1. Nightly batch selects conversations where (a) training opt-in consent is active,
   (b) retention window valid, (c) no R3/R4 safety events (crisis content is excluded from
   training by default; the safety *style* is trained from expert-authored examples instead).
2. Anonymisation: Presidio + local-format rules → pseudonymisation → rare-detail
   re-identification screen.
3. Structuring into the §8 schema (context bundle reconstructed from stored versions).
4. Human review sampling per batch; expert sign-off artifact recorded.
5. Approved batch → dataset version in the training store, with per-example consent refs;
   revocations processed before every training run.
6. Dataset manifest registered (MLflow) → available to SFT/DPO runs.

**17.8 Deploying a new LoRA adapter**
1. Training run (SFT and/or DPO) on a dataset manifest → adapter artifact + run metadata
   into MLflow as `candidate`.
2. Full evaluation gates (§15) run in CI against the candidate; report attached. Any hard
   gate fails → candidate rejected, findings feed the next data iteration.
3. Human review of judge-flagged borderline samples; expert sign-off recorded.
4. Promotion to `staging` → deployed to the vLLM pool (adapters coexist) → internal traffic
   + shadow evaluation.
5. Canary: small % of production requests routed to the new adapter; eval-in-prod monitors
   (escalation anomalies, schema failures, dependency signals) watched against the control.
6. Promotion to `production` → routing table flips. Rollback at any point = route back to
   the previous adapter (seconds; both are loaded).
7. ModelVersion record updated; every conversation stores the adapter that served it.

---

## 18. Design decisions explicitly rejected (and why)

1. **LLM-scored assessments** — rejected (§4). Non-deterministic, unauditable, invites
   diagnosis creep and regulatory exposure.
2. **A "psychologist" persona** — rejected. Branding, prompts, and fine-tuning data must all
   frame the assistant as a coach/practice partner; the boundary is retrieved product-
   boundary content, trained boundary phrasing, and post-generation claim checks — three
   layers, because one will fail.
3. **Fine-tuning before data exists** — rejected. Phase 1 is prompted base model + full
   safety sandwich; fine-tune only once the style guide, reviewed datasets, and eval gates
   exist (§7).
4. **Microservices at MVP** — rejected. A modular monolith with disciplined internal
   boundaries splits cleanly later; a premature mesh multiplies failure modes for a
   safety-critical product with no traffic yet.
5. **Uploading raw webcam video** — rejected by default (§11). Landmarks or nothing; the
   server-CV fallback is opt-in, ephemeral, and deferred past MVP.
6. **Engagement optimisation** — rejected as a goal *and* as a metric. No streaks or rewards
   for chatting; budgets and wind-downs are features; success is measured in completed
   offline actions and improved reassessment scores. A wellness chatbot optimised for
   retention is structurally indistinguishable from the dependency it claims to prevent.
7. **Model-generated crisis numbers** — rejected (§6). Deterministic, expert-verified,
   expiring lookup tables only.
8. **The generative model as its own risk assessor** — rejected. Its risk field can only
   escalate, never de-escalate; authority sits with independent classifiers + rules.
9. **Indefinite conversation retention** — rejected. Short default retention, segregated
   stores, per-class keys, real erasure cascades (§12).
10. **Pseudo-scientific Sync Check claims** — rejected. It is a movement game that awards a
    badge, and the architecture keeps its outputs too coarse to support any other claim.
11. **70B-class fine-tune** — rejected for now. Cost and latency without demonstrated
    quality need; capability is not a substitute for the safety architecture, and a 7–14B
    model behind good retrieval and policy outperforms a big model without them for this
    product's tasks.
