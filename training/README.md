# Training plane (ARCHITECTURE.md §7/§8)

Offline, isolated from the serving plane — production never depends on this being up, and
training only ever sees consented, anonymised, expert-reviewed data.

**Sequencing (important):** do NOT fine-tune first. Phase 1 ships the prompted base model
behind the full safety sandwich (already implemented in `backend/`) and *collects* opt-in data.
Fine-tune only once you have (a) an expert-signed style guide, (b) thousands of reviewed
examples, (c) the `evaluation/` gates running green.

## Layout (to be built when Phase 2 begins)

```
training/
├── data_pipeline/   opt-in export → Presidio anonymisation → re-identification screen →
│                    §8 structuring → expert-review packaging → dataset manifest
├── datasets/        dataset manifests + train/val/HIDDEN-test splits (data lives in storage)
├── sft/             TRL SFTTrainer + PEFT LoRA/QLoRA configs
├── dpo/             TRL DPOTrainer (or KTO) preference-optimisation configs
└── registry/        MLflow promotion / rollback tooling
```

## requirements (separate from the serving plane)

```
# training/requirements.txt — NEVER installed on API servers
torch
transformers
peft
trl
bitsandbytes
datasets
mlflow
presidio-analyzer
presidio-anonymizer
```

## What is learned in weights vs. kept outside them

| In fine-tuned weights | Outside (RAG / deterministic Python) |
|---|---|
| Tone, warmth, non-clinginess | Crisis numbers, resources, exercises, educational content |
| Mode-conditioned behaviour + JSON schema discipline | Community/event facts |
| Reflective-listening & reframing technique | Scoring, tiers, policy thresholds |
| Boundary phrasing instincts; escalation *posture* | Escalation *decisions* (safety service) |

Anything with an expiry date does not belong in a checkpoint.
