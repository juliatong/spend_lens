"""Tests for the SQLite store. Each test uses a fresh in-memory database."""

import sqlite3
from datetime import datetime, timezone

import pytest

from spend_lens.checks import CheckResult
from spend_lens.schema import ExtractionResult
from spend_lens.store import MIGRATIONS, TABLE, ReceiptRecord, connect, content_hash, get_by_hash, list_by_status, save

MISSING = {"value": None, "evidence": None, "issue": "not_present"}
FIELDS = ["merchant", "date", "currency", "total", "subtotal", "tax",
          "service_charge", "tip", "discount", "adjustments"]
SMS = "SGD 6.50 debited at TIONG BAHRU BAKERY on 07 Dec"


def extraction() -> ExtractionResult:
    data = {f: MISSING for f in FIELDS} | {"line_items": []}
    data["total"] = {"value": "6.50", "evidence": "SGD 6.50", "issue": None}
    return ExtractionResult.model_validate(data)


def record(raw_text=SMS, status="ok", **overrides) -> ReceiptRecord:
    return ReceiptRecord(
        content_hash=content_hash(raw_text), source="sms", raw_text=raw_text,
        extraction=extraction(),
        checks=[CheckResult("evidence_in_text", True), CheckResult("sum_matches_total", True, "skipped: no line items", True)],
        status=status, review_reasons=[] if status == "ok" else ["missing merchant (not_present)"],
        currency_final="SGD", currency_source="extracted",
        model="claude-opus-5-5", prompt_version="ingest-v1", attempts=1,
        input_tokens=1200, output_tokens=300, request_id="req_test",
        ingested_at=datetime(2026, 12, 7, 9, 1, tzinfo=timezone.utc),
        **overrides,
    )


@pytest.fixture
def conn():
    return connect(":memory:")


def test_round_trip_keeps_everything(conn):
    saved = save(conn, record())
    assert saved.id is not None
    loaded = get_by_hash(conn, content_hash(SMS))
    assert loaded == saved
    assert loaded.extraction.total.value == "6.50"          # nested JSON came back typed
    assert loaded.checks[1].skipped is True                 # skipped survived the trip


def test_same_text_twice_is_one_record(conn):
    first = save(conn, record())
    second = save(conn, record())
    assert first.id == second.id
    assert conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 1


def test_extra_whitespace_is_still_the_same_receipt():
    assert content_hash(SMS) == content_hash(f"  {SMS}\n\n")
    assert content_hash(SMS) != content_hash(SMS.replace("6.50", "6.60"))


def test_review_queue(conn):
    save(conn, record())
    save(conn, record(raw_text="smudged receipt", status="needs_review"))
    queue = list_by_status(conn, "needs_review")
    assert [r.raw_text for r in queue] == ["smudged receipt"]


def test_database_rejects_an_invalid_status(conn):
    # Defense at the second level: even a hand-written INSERT can't store nonsense.
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO receipts (content_hash, source, raw_text, extraction, checks, status, "
                     "review_reasons, share_source, model, prompt_version, attempts, input_tokens, "
                     "output_tokens, ingested_at) VALUES ('h', 'sms', 't', '{}', '[]', 'maybe', '[]', "
                     "'none', 'm', 'v', 1, 0, 0, 'now')")


def test_connect_adds_new_columns_to_an_old_database(tmp_path):
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)
    added = [column for column, _ in MIGRATIONS]
    before = "\n".join(line for line in TABLE.splitlines() if not any(c in line for c in added))
    old.executescript(before)  # the table as it was before any migration
    old.close()
    columns = {row["name"] for row in connect(path).execute("PRAGMA table_info(receipts)")}
    assert set(added) <= columns
    connect(path)  # second connect: column already there, no error
