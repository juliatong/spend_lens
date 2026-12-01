# Held-out set, seed 9 (measure only, unused)

15 synthetic emails and SMS from `src/spend_lens/synthetic.py` with seed 9: the same
templates as the tuned set (seed 7) and the first held-out set (seed 8), new values.

Made because the next prompt change (a date-format rule) is driven by a seed 8 result,
which turns seed 8 into tuning data. Run this set once, on that new prompt.

**Never tune on these.** Known limit: shared templates, so it tests new values, not new
kinds of email; Brightwire's price (USD 12.00) is fixed by its template.

    SPENDLENS_LABELS=evals/heldout-9 SPENDLENS_DB=evals/runs/heldout9-<version>.db uv run python scripts/score.py
