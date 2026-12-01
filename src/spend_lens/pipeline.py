"""The service layer: runs steps 2-6 of /ingest in order. The only file that knows the order.

    ingest:  hash -> already saved? -> extract (Claude) -> judge -> save
    recheck: saved receipts -> judge again (no Claude, $0) -> update if the verdict changed
"""

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

from spend_lens.checks import CheckResult, Source, Status, decide_status, run_checks
from spend_lens.extract import DEFAULT_MODEL, extract
from spend_lens.schema import ExtractionResult
from spend_lens.store import ReceiptRecord, all_records, content_hash, get_by_hash, save, update_verdict


def judge(
    result: ExtractionResult, raw_text: str, source: Source, ingested_on: date
) -> tuple[list[CheckResult], Status, list[str]]:
    """Steps 5-6: checks + status. Pure code, shared by ingest and recheck so they can't drift."""
    checks = run_checks(result, raw_text, today=ingested_on)
    status, reasons = decide_status(result, checks, source)
    return checks, status, reasons


def ingest(
    raw_text: str,
    source: Source,
    *,
    conn: sqlite3.Connection,
    client: Any = None,
    model: str = DEFAULT_MODEL,
    source_ref: str | None = None,
    now: datetime | None = None,
) -> tuple[ReceiptRecord, bool]:
    """Returns (record, created). created=False means this text was already saved.

    Raises ExtractionFailed if Claude's reply is unusable: nothing is saved then.
    """
    hash_ = content_hash(raw_text)
    if existing := get_by_hash(conn, hash_):
        return existing, False  # cost saving: don't pay Claude twice for the same text

    now = now or datetime.now(timezone.utc)
    extraction = extract(raw_text, client=client, model=model)
    result = extraction.result

    checks, status, reasons = judge(result, raw_text, source, now.date())
    currency = result.currency.value

    record = ReceiptRecord(
        content_hash=hash_,
        source=source,
        source_ref=source_ref,
        raw_text=raw_text,
        extraction=result,
        checks=checks,
        status=status,
        review_reasons=reasons,
        currency_final=currency,
        currency_source="extracted" if currency else None,
        model=extraction.model,
        prompt_version=extraction.prompt_version,
        attempts=1,  # retries come in E5c
        input_tokens=extraction.input_tokens,
        output_tokens=extraction.output_tokens,
        request_id=extraction.request_id,
        ingested_at=now,
    )
    return save(conn, record), True


@dataclass(frozen=True)
class Change:
    id: int
    old_status: Status
    new_status: Status
    new_reasons: list[str]


def recheck(conn: sqlite3.Connection) -> list[Change]:
    """Re-judge every saved receipt with the current rules. No client parameter: it can't call Claude.

    Uses each receipt's own ingest date, so date_not_future means what it meant then.
    """
    changes = []
    for record in all_records(conn):
        checks, status, reasons = judge(
            record.extraction, record.raw_text, record.source, record.ingested_at.date()
        )
        if (status, reasons) != (record.status, record.review_reasons):
            assert record.id is not None
            update_verdict(conn, record.id, checks, status, reasons)
            changes.append(Change(record.id, record.status, status, reasons))
    return changes
