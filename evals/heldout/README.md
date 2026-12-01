# Held-out set (measure only)

15 synthetic emails and SMS from `src/spend_lens/synthetic.py` with seed 8: the same
templates as the tuned set (`evals/labels`, seed 7), new values. Used to check that prompt
rules generalise beyond the receipts they were tuned on.

**Never tune on these.** If a result here leads to a prompt change, this set has become
tuning data: make a new held-out set with a new seed.

Known limit: 3 receipts repeat tuned values (notes say `REPEAT`), and the templates are
shared, so this tests new values, not new kinds of email.

    SPENDLENS_LABELS=evals/heldout SPENDLENS_DB=evals/runs/heldout-v4.db uv run python scripts/score.py
