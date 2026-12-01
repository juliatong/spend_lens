# Held-out set, seed 11 (measure only, unused)

15 synthetic emails and SMS from `src/spend_lens/synthetic.py` with seed 11, each with a
`received_at` (when it arrived). Made for prompt v7 (email Date header):
seeds 8-10 were used to measure earlier prompts. Run this set once, on v7.

**Never tune on these.** Known limits: shared templates (new values, not new kinds of
email); notes mark repeats of earlier seeds.

    SPENDLENS_LABELS=evals/heldout-11 SPENDLENS_DB=evals/runs/heldout11-<version>.db uv run python scripts/score.py
