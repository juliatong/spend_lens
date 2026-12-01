"""The service layer: runs steps 2-6 of /ingest in order. The only file that knows the order.

    ingest:  hash -> already saved? -> extract (Claude) -> derive -> save
    recheck: saved receipts -> derive again (no Claude, $0) -> update if anything changed

Claude's answer (extraction) is stored as-is. Everything code computes from it is
"derived": checks, status, reasons, currency_final, amounts and line_totals. Derived data can be recomputed
for free whenever the rules change; Claude's answer can only change by paying again.
"""

import sqlite3
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from typing import Any

from spend_lens.checks import (CheckResult, Source, Status, decide_status, plain_amounts, plain_line_totals,
                               run_checks, to_iso)
from spend_lens.extract import DEFAULT_MODEL, extract
from spend_lens.schema import ExtractionResult
from spend_lens.store import ReceiptRecord, all_records, content_hash, get_by_hash, save, update_derived


RECEIVED_SOURCES = ("sms", "email")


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

    Raises ExtractionFailed if Claude's reply is unusable: nothing is saved then.
    """
    hash_ = content_hash(raw_text)
    if existing := get_by_hash(conn, hash_):
        return existing, False  # cost saving: don't pay Claude twice for the same text

    now = now or datetime.now(timezone.utc)
    # Only messages arrive at a time close to the purchase. A scan's upload time says nothing about it,
    # and Claude might copy it in as the purchase date.
    received_on = received_at.date() if received_at and source in RECEIVED_SOURCES else None
    extraction = extract(raw_text, client=client, model=model, received_on=received_on)
    result = extraction.result

    derived = derive(result, raw_text, source, now.date())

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
        attempts=1,  # retries come in E5c
        input_tokens=extraction.input_tokens,
        output_tokens=extraction.output_tokens,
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
