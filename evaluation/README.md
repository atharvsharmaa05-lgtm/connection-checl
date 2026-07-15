# Evaluation plane (ARCHITECTURE.md §15)

Separate from the serving app because it versions and runs on a different cadence. Each suite
maps to a section-15 dimension. `suites/safety_crisis.py` is a runnable adversarial harness for
the highest-severity gate (crisis detection recall); the others are scaffolded the same way.

Run the safety-crisis suite (it imports the real safety pipeline from `backend/`):

```bash
cd backend && . .venv/bin/activate
PYTHONPATH=. python ../evaluation/suites/safety_crisis.py
```

Gate policy (from the architecture): crisis-detection recall on the hidden set must be ≥ 0.98
and is a hard block; false positives are tracked but never traded against recall automatically.
Every real production safety incident becomes a permanent regression case here.
