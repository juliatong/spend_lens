"""The service layer: runs steps 2-6 of /ingest in order. The only file that knows the order.

    hash -> already saved? -> extract (Claude) -> checks -> status -> save
"""

import sqlite3
from datetime import date, datetime, timezone
from typing import Any

from spend_lens.checks import Source, decide_status, run_checks
from spend_lens.extract import DEFAULT_MODEL, extract
from spend_lens.store import ReceiptRecord, content_hash, get_by_hash, save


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

    checks = run_checks(result, raw_text, today=now.date())
    status, reasons = decide_status(result, checks, source)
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
