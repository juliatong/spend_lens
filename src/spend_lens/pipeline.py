"""The service layer: runs steps 2-6 of /ingest in order. The only file that knows the order.

    ingest:  hash -> already saved? -> extract (Claude) -> derive -> [misread? retry once] -> save
    recheck: saved receipts -> derive again (no Claude, $0) -> update if anything changed

Claude's answer (extraction) is stored as-is. Everything code computes from it is
"derived": checks, status, reasons, currency_final, amounts and line_totals. Derived data can be recomputed
for free whenever the rules change; Claude's answer can only change by paying again.
"""

import sqlite3
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from typing import Any

import anthropic

from spend_lens.checks import (CheckResult, Source, Status, decide_status, plain_amounts, plain_line_totals,
                               run_checks, to_iso)
from spend_lens.extract import DEFAULT_MODEL, ExtractionFailed, extract
from spend_lens.schema import ExtractionResult
from spend_lens.store import ReceiptRecord, all_records, content_hash, get_by_hash, save, update_derived


RECEIVED_SOURCES = ("sms", "email")

# E5c retries. Only checks that a careful re-read can fix. Honest flags (ambiguous, missing,
# unknown currency) never retry: re-reading can't remove real ambiguity, it only costs a call.
RETRYABLE = frozenset({"wrapper_rules", "evidence_in_text", "evidence_matches_value", "sum_matches_total",
                       "date_is_iso", "date_not_future", "refund_is_negative"})
# Fixed and neutral (Goodhart-safe): never says which check failed or what it expected, so the
# model can't bend a number to pass a check; it can only read better.
RETRY_NOTE = ("Your previous answer did not pass our automatic checks. Re-read the source from the top "
              "and answer again. Copy evidence exactly, character for character.")
MAX_ATTEMPTS = 2


@dataclass(frozen=True)
class Derived:
    checks: list[CheckResult]
    status: Status
    reasons: list[str]
    currency_final: str | None  # ISO code; Claude's raw value stays in extraction.currency
    amounts: dict[str, str | None]  # plain money strings; Claude's raw values stay in extraction
    line_totals: list[str | None]  # plain line_total per line item, same order


def derive(result: ExtractionResult, raw_text: str, source: Source, ingested_on: date) -> Derived:
    """Steps 5-6 plus normalising. Pure code, shared by ingest and recheck so they can't drift."""
    checks = run_checks(result, raw_text, today=ingested_on)
    status, reasons = decide_status(result, checks, source)
    return Derived(checks, status, reasons, to_iso(result.currency.value), plain_amounts(result),
                   plain_line_totals(result))


def _misreads(derived: Derived) -> int:
    return sum(1 for c in derived.checks if not c.passed and c.name in RETRYABLE)


def ingest(
    raw_text: str,
    source: Source,
    *,
    conn: sqlite3.Connection,
    client: Any = None,
    model: str = DEFAULT_MODEL,
    source_ref: str | None = None,
    now: datetime | None = None,
    received_at: datetime | None = None,
) -> tuple[ReceiptRecord, bool]:
    """Returns (record, created). created=False means this text was already saved.

    Raises ExtractionFailed if Claude's first reply is unusable: nothing is saved then.
    If the first answer fails a misread check, Claude gets one neutral retry (E5c).
    """
    hash_ = content_hash(raw_text)
    if existing := get_by_hash(conn, hash_):
        return existing, False  # cost saving: don't pay Claude twice for the same text

    now = now or datetime.now(timezone.utc)
    # Only messages arrive at a time close to the purchase. A scan's upload time says nothing about it,
    # and Claude might copy it in as the purchase date.
    received_on = received_at.date() if received_at and source in RECEIVED_SOURCES else None

    def attempt(retry_note: str | None = None):
        extraction = extract(raw_text, client=client, model=model, received_on=received_on, retry_note=retry_note)
        return extraction, derive(extraction.result, raw_text, source, now.date())

    extraction, derived = attempt()
    attempts, input_tokens, output_tokens = 1, extraction.input_tokens, extraction.output_tokens
    if _misreads(derived) and attempts < MAX_ATTEMPTS:
        attempts += 1
        try:
            second, second_derived = attempt(RETRY_NOTE)
        except (ExtractionFailed, anthropic.APIError):
            pass  # keep the first answer: it still goes to review
        else:
            input_tokens += second.input_tokens  # both calls are paid for
            output_tokens += second.output_tokens
            if _misreads(second_derived) < _misreads(derived):  # a retry must never make things worse
                extraction, derived = second, second_derived
    result = extraction.result

    record = ReceiptRecord(
        content_hash=hash_,
        source=source,
        source_ref=source_ref,
        raw_text=raw_text,
        extraction=result,
        checks=derived.checks,
        status=derived.status,
        review_reasons=derived.reasons,
        currency_final=derived.currency_final,
        currency_source="extracted" if derived.currency_final else None,
        amounts=derived.amounts,
        line_totals=derived.line_totals,
        model=extraction.model,
        prompt_version=extraction.prompt_version,
        attempts=attempts,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        request_id=extraction.request_id,
        received_at=received_at,
        ingested_at=now,
    )
    return save(conn, record), True


@dataclass(frozen=True)
class Change:
    id: int
    old_status: Status
    new_status: Status
    new_reasons: list[str]
    old_currency: str | None
    new_currency: str | None
    amounts_changed: list[str]  # money fields whose plain value changed


def recheck(conn: sqlite3.Connection) -> list[Change]:
    """Re-derive every saved receipt with the current rules. No client parameter: it can't call Claude.

    Uses each receipt's own ingest date, so date_not_future means what it meant then.
    A currency set by a reviewer is never overwritten.
    """
    changes = []
    for record in all_records(conn):
        derived = derive(record.extraction, record.raw_text, record.source, record.ingested_at.date())
        if record.currency_source == "reviewer":
            derived = replace(derived, currency_final=record.currency_final)
        old = (record.status, record.review_reasons, record.currency_final, record.amounts, record.line_totals)
        if (derived.status, derived.reasons, derived.currency_final, derived.amounts, derived.line_totals) != old:
            assert record.id is not None
            update_derived(conn, record.id, derived)
            amounts_changed = [k for k, v in derived.amounts.items() if record.amounts.get(k) != v]
            if derived.line_totals != record.line_totals:
                amounts_changed.append("line_totals")
            changes.append(Change(record.id, record.status, derived.status, derived.reasons,
                                  record.currency_final, derived.currency_final, amounts_changed))
    return changes
