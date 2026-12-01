# Held-out set, seed 10 (measure only, unused)

15 synthetic emails and SMS from `src/spend_lens/synthetic.py` with seed 10, each with a
`received_at` (when it arrived). Made for prompt v6, the first to use the received date:
seeds 8 and 9 were already used to measure earlier prompts. Run this set once, on v6.

**Never tune on these.** Known limits: shared templates (new values, not new kinds of
email); notes mark 1 full and 3 partial repeats of earlier seeds.

    SPENDLENS_LABELS=evals/heldout-10 SPENDLENS_DB=evals/runs/heldout10-<version>.db uv run python scripts/score.py
