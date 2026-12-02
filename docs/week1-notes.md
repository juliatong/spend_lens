# Week 1: SpendLens `/ingest`

**One line:** a deterministic shell around a probabilistic core. Claude reads the receipt; code checks the answer, flags it, saves it and measures it.

## Skills (plan buzzwords)

| Skill | What we did |
|---|---|
| **1. Deterministic workflows** | A fixed pipeline: receive → call Claude → parse → check → derive → save. Code decides; Claude only reads. |
| **1. Structured outputs** | `messages.parse` with an `ExtractionResult` schema. The schema guarantees the **shape**; the checks guarantee the **truth**. |
| **4. Evals** | Answer sheets (labels), an A1/B/D/A2/C/miss grid, accuracy and silent-error counts, held-out sets. |
| **4. Observability** | Per-record provenance: model, prompt version, tokens, request id, attempts. Counters for "net fixed Nx" and "checks that flagged Claude". |

## Key concepts

1. **Silent beats wrong.** A silent error (wrong value with status `ok`) is the real enemy. A flagged error is fine, because a human will look at it.
2. **Evidence-first.** Claude must quote the source exactly, and code verifies that the quote exists and matches the value.
3. **Honest null over a guess.** `null` plus an issue (`not_present`, `illegible`, `ambiguous`) is a correct answer.
4. **Fix nets vs flag nets.**
   - Fix nets correct the format: `to_iso`, `to_plain`.
   - Flag nets send the receipt to review: `date_is_iso`, `refund_is_negative`, `currency_is_known`.
5. **Raw vs derived.** Claude's answer is stored as is. Derived fields (checks, status, amounts) are recomputed for free with `recheck`, like a SQL backfill.
6. **The pipeline decides, not the caller.** Example: `received_at` goes to Claude only for sms/email.
7. **Goodhart-safe retries (E5c).**
   - Retry only on misreads, with a fixed neutral note.
   - Claude doesn't see its first answer.
   - Keep the retry only if it fails fewer checks.

## Eval discipline

- **Truth by construction:** for synthetic data, code picks the values, then writes the text.
- **Seeds:** the same seed gives the same data; a new seed gives new values from the same templates.
- **Held-out sets are used once.** Tune on one and it becomes training data. Seeds 8–11 are used up; the next prompt change needs seed 12.
- **One variable at a time.** Each prompt version gets its own DB, and every version is regression-tested on all sources.

## Practice: the prompt loop (v1 → v7)

| Version | Change | Lesson |
|---|---|---|
| v2 | Currency as an ISO code | The prompt fixed it at the source; the net still catches slips |
| v3 | Fees, merchant, refunds | Fixed 5 silent errors but **regressed sroie/9**, caught by luck |
| v4 | Merchant: outlet over company | Check every label before writing a general rule |
| v5 | Date always YYYY-MM-DD | Don't leak test text into prompt examples |
| v6 | Received date | Fixed the SMS year, **regressed email/7** |
| v7 | An email's Date header = purchase date | Fixed it; 0 silent errors on tuned and held-out sets |

## Results

| Set | Accuracy | Silent errors | False alarms (B) |
|---|---|---|---|
| Tuned 30 (v7) | 99.7% | 0 | 7 |
| Held-out, seed 11 (v7) | 99.4% | 0 | 0 |

Totals: 429 tests, about $5.1 of API spend.

## Interview one-liners

- "Structured outputs give me shape, not truth; the checks give truth."
- "I optimise for zero silent errors, not maximum accuracy."
- "Every prompt change gets a regression run on all sources plus a fresh held-out set."
- "Retries are Goodhart-safe: a neutral note, no memory of the first answer, and the retry is kept only if it's better."

## Practice gaps

- ⛔ The 45-minute rebuild drill: not yet rebuilt solo.
- ⏸ Split bills in the test set (deferred).
