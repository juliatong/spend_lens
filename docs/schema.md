# SpendLens ingestion schema (draft v0.1)

Two schemas, one boundary:

```
raw text ──► LLM ──► ExtractionResult ──► shell (code) ──► ReceiptRecord ──► SQLite
                     small, model-facing   checks + status   system-owned
```

The model fills **ExtractionResult** only. Everything else is computed by code.

---

## 1. ExtractionResult (what the model returns)

### The field wrapper

Every extracted value uses the same wrapper:

| Key | Type | Meaning |
|---|---|---|
| `value` | string or null | Normalized value (see formats below) |
| `evidence` | string or null | Exact text copied from the source that supports `value` |
| `issue` | `"illegible"` \| `"not_present"` \| `"ambiguous"` \| null | Why `value` is null or uncertain |

Rules (enforced by code, not trusted from the model):

- `value` present → `evidence` required.
- `value` null → `issue` required.
- `ambiguous` may carry a `value` (best reading) **and** must be reviewed.

### Fields

| Field | Required on receipt? | Format of `value` | Example evidence |
|---|---|---|---|
| `merchant` | yes | free text | `BEBEK BENGIL` |
| `date` | yes | ISO `YYYY-MM-DD` | `03/04/26` → `ambiguous` (March 4 or April 3?) |
| `currency` | yes | ISO 4217 (`IDR`, `SGD`) | `Rp`, `S$`; nothing → `not_present` |
| `total` | yes | decimal string, no separators: `1591600`, `12.50` | `TOTAL 1,591,600` |
| `subtotal` | no | decimal string | `SUBTOTAL 1,346,000` |
| `tax` | no | decimal string | `TAX 144,695` |
| `service_charge` | no | decimal string | `SERVICE 100,950` |
| `tip` | no | decimal string | `TIP 5.00` |
| `discount` | no | decimal string, positive | `DISC -2.00` → `2.00` |
| `adjustments` | no | signed decimal string | `ROUNDING -45` → `-45` |
| `line_items` | no | list (below) | |

### Line item

| Key | Format | Note |
|---|---|---|
| `name` | free text | include modifiers: `PEPPER AUS (WELL DONE)` |
| `quantity` | integer string | `2 x` → `2` |
| `line_total` | decimal string | **line total, not unit price** (proven on CORD receipt 0) |
| `evidence` | exact source line | one quote per item |

### Example (CORD receipt 0, trimmed)

```json
{
  "merchant":  {"value": null, "evidence": null, "issue": "not_present"},
  "currency":  {"value": null, "evidence": null, "issue": "not_present"},
  "total":     {"value": "1591600", "evidence": "1,591,600", "issue": null},
  "adjustments": {"value": "-45", "evidence": "-45", "issue": null},
  "line_items": [
    {"name": "Tahu Goreng", "quantity": "2", "line_total": "36000", "evidence": "2 x Tahu Goreng 36,000"}
  ]
}
```

---

## 2. ReceiptRecord (what we store)

| Field | Set by | Purpose |
|---|---|---|
| `id` | code | primary key |
| `content_hash` | code | SHA-256 of `raw_text`; same receipt ingested twice → same record (idempotency) |
| `source` | caller | `cord` \| `sroie` \| `email` \| `sms` \| `manual` |
| `source_ref` | caller | e.g. CORD image_id, email message id |
| `raw_text` | caller | the exact input the model saw |
| `extraction` | model | the ExtractionResult JSON, unmodified |
| `currency_final` | code / user | `extraction.currency.value`; if null, stays null until a reviewer sets it |
| `currency_source` | code | `extracted` \| `reviewer` |
| `checks` | code | list of `{name, passed, detail}` |
| `my_share` | user | decimal string; null = the whole total is mine |
| `share_source` | code | `user` \| `none`; spending reports use `my_share`, checks use `total` |
| `status` | code | `ok` \| `needs_review` |
| `review_reasons` | code | why it needs review, e.g. `missing currency (not_present)`; empty when ok |
| `model` | code | e.g. `claude-sonnet-5-5` |
| `prompt_version` | code | e.g. `ingest-v1` |
| `attempts` | code | 1 or 2 |
| `input_tokens`, `output_tokens` | code | cost tracking for week 4 |
| `request_id` | code | Anthropic request id, for tracing a bad answer |
| `ingested_at` | code | UTC timestamp |

Money is stored as **decimal strings** and summed with Python `Decimal`. Never float.

---

## 3. Checks (the shell)

| Check | Family | Fails when |
|---|---|---|
| `wrapper_rules` | schema | value without evidence, or null without issue |
| `evidence_in_text` | grounding | an `evidence` string is not a substring of `raw_text` |
| `evidence_matches_value` | grounding | `1,591,600` doesn't parse to `1591600` |
| `sum_matches_total` | consistency | `sum(line_total) + tax + service + tip − discount + adjustments` ≠ `total`, beyond tolerance (also accepts tax-inclusive: same sum without `tax`; detail says `matched as tax-inclusive`) |
| `date_not_future` | consistency | date is after `ingested_at` |

Required fields depend on `source` (code decides, not the model):

| Source | Required |
|---|---|
| `sroie`, `email`, `manual` | `merchant`, `date`, `currency`, `total` |
| `sms` | `date`, `currency`, `total` (merchant is often a bank descriptor like `GRAB*FOOD`) |
| `cord` | `total` (the public release deleted merchant, date and currency; flagging them on every receipt would be noise. A made-up value still fails `evidence_in_text`) |

Tolerance for `sum_matches_total` = the smallest unit printed on the receipt (`0.01` if any amount has cents, else `1`). Rounding lines go in `adjustments`, so a large tolerance would only hide errors. Skipped (not passed) when there are no line items.

### Status rule

```
status = needs_review  if  any required field has an issue
                       or  any check failed
         ok            otherwise
```

---

## 4. Open questions

- [x] Split bills: **one record per receipt**, `my_share` set by the user. The receipt stays whole so the sum check still works.
- [x] Bank SMS: **same schema**, empty `line_items`, required fields set per source. One schema lets week 3 match a receipt and its SMS as one purchase.
- [x] Unknown currency: **leave null, mark for review**. No default. Costs review time (all CORD receipts lack currency); revisit with week 4 numbers.
