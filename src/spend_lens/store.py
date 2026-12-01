"""Step 6 of /ingest: ReceiptRecord and its SQLite table (docs/schema.md, section 2).

Plain sqlite3, no ORM. Values always go in as ? / :name parameters, never pasted into SQL.
"""

import hashlib
import json
import sqlite3
from dataclasses import asdict
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from spend_lens.checks import CheckResult, Source, Status
from spend_lens.schema import ExtractionResult


class ReceiptRecord(BaseModel):
    id: int | None = None
    content_hash: str
    source: Source
    source_ref: str | None = None
    raw_text: str
    extraction: ExtractionResult  # the model's answer, unmodified
    checks: list[CheckResult]
    status: Status
    review_reasons: list[str]
    currency_final: str | None
    currency_source: Literal["extracted", "reviewer"] | None
    amounts: dict[str, str | None] = {}  # plain money strings derived from extraction; {} until recheck
    line_totals: list[str | None] = []  # plain line_total per line item, same order; [] until recheck
    my_share: str | None = None
    share_source: Literal["user", "none"] = "none"
    model: str
    prompt_version: str
    attempts: int
    input_tokens: int
    output_tokens: int
    request_id: str | None
    received_at: datetime | None = None  # when the SMS/email arrived (input from the caller)
    ingested_at: datetime


TABLE = """
CREATE TABLE IF NOT EXISTS receipts (
    id              INTEGER PRIMARY KEY,
    content_hash    TEXT NOT NULL UNIQUE,          -- idempotency: same text, same record
    source          TEXT NOT NULL,
    source_ref      TEXT,
    raw_text        TEXT NOT NULL,
    extraction      TEXT NOT NULL,                 -- JSON
    checks          TEXT NOT NULL,                 -- JSON
    status          TEXT NOT NULL CHECK (status IN ('ok', 'needs_review')),
    review_reasons  TEXT NOT NULL,                 -- JSON
    currency_final  TEXT,
    currency_source TEXT CHECK (currency_source IN ('extracted', 'reviewer')),
    amounts         TEXT NOT NULL DEFAULT '{}',    -- JSON: {"total": "40000", ...}, sum these
    line_totals     TEXT NOT NULL DEFAULT '[]',    -- JSON: ["40000", ...], one per line item
    my_share       TEXT,                          -- decimal string, never float
    share_source    TEXT NOT NULL CHECK (share_source IN ('user', 'none')),
    model           TEXT NOT NULL,
    prompt_version  TEXT NOT NULL,
    attempts        INTEGER NOT NULL,
    input_tokens    INTEGER NOT NULL,
    output_tokens   INTEGER NOT NULL,
    request_id      TEXT,
    received_at     TEXT,
    ingested_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS receipts_status ON receipts (status);
"""

JSON_COLUMNS = ("extraction", "checks", "review_reasons", "amounts", "line_totals")

# Columns added after the first release: (name, ALTER statement). Old .db files get them on connect.
MIGRATIONS = [
    ("amounts", "ALTER TABLE receipts ADD COLUMN amounts TEXT NOT NULL DEFAULT '{}'"),
    ("received_at", "ALTER TABLE receipts ADD COLUMN received_at TEXT"),
    ("line_totals", "ALTER TABLE receipts ADD COLUMN line_totals TEXT NOT NULL DEFAULT '[]'"),
]


def content_hash(raw_text: str) -> str:
    """Fingerprint of the text. Whitespace is collapsed first, so a re-forwarded SMS
    with an extra newline still counts as the same receipt."""
    return hashlib.sha256(" ".join(raw_text.split()).encode()).hexdigest()


def connect(path: str = "spendlens.db") -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)  # FastAPI may use it from a worker thread
    conn.row_factory = sqlite3.Row
    conn.executescript(TABLE)
    have = {row["name"] for row in conn.execute("PRAGMA table_info(receipts)")}
    with conn:
        for column, alter in MIGRATIONS:
            if column not in have:
                conn.execute(alter)  # new column only; the values come from running recheck
    return conn


def _to_row(record: ReceiptRecord) -> dict:
    row = record.model_dump(mode="json", exclude={"id"})
    for column in JSON_COLUMNS:
        row[column] = json.dumps(row[column])
    return row


def _from_row(row: sqlite3.Row) -> ReceiptRecord:
    data = dict(row)
    for column in JSON_COLUMNS:
        data[column] = json.loads(data[column])
    return ReceiptRecord.model_validate(data)


def get_by_hash(conn: sqlite3.Connection, hash_: str) -> ReceiptRecord | None:
    row = conn.execute("SELECT * FROM receipts WHERE content_hash = ?", (hash_,)).fetchone()
    return _from_row(row) if row else None


def save(conn: sqlite3.Connection, record: ReceiptRecord) -> ReceiptRecord:
    """Insert, or return the existing record if this text was already ingested.

    The UNIQUE constraint decides, not a check-then-insert in Python, so two
    simultaneous requests can't both insert.
    """
    row = _to_row(record)
    columns = ", ".join(row)
    params = ", ".join(f":{c}" for c in row)
    with conn:  # commits, or rolls back on error
        conn.execute(
            f"INSERT INTO receipts ({columns}) VALUES ({params}) ON CONFLICT(content_hash) DO NOTHING",
            row,
        )
    saved = get_by_hash(conn, record.content_hash)
    assert saved is not None
    return saved


def list_by_status(conn: sqlite3.Connection, status: Status) -> list[ReceiptRecord]:
    """E.g. the review queue: list_by_status(conn, "needs_review")."""
    rows = conn.execute(
        "SELECT * FROM receipts WHERE status = ? ORDER BY ingested_at", (status,)
    ).fetchall()
    return [_from_row(r) for r in rows]


def all_records(conn: sqlite3.Connection) -> list[ReceiptRecord]:
    return [_from_row(r) for r in conn.execute("SELECT * FROM receipts ORDER BY id").fetchall()]


def update_derived(conn: sqlite3.Connection, id_: int, derived) -> None:
    """Replace only what code derived (a pipeline.Derived; not imported here to avoid a cycle).

    Claude's answer is never touched, and a reviewer's currency keeps its 'reviewer' source.
    """
    with conn:
        conn.execute(
            "UPDATE receipts SET checks = ?, status = ?, review_reasons = ?, currency_final = ?,"
            " currency_source = CASE WHEN currency_source = 'reviewer' THEN 'reviewer'"
            "                        WHEN ? IS NOT NULL THEN 'extracted' END,"
            " amounts = ?, line_totals = ?"
            " WHERE id = ?",
            (json.dumps([asdict(c) for c in derived.checks]), derived.status, json.dumps(derived.reasons),
             derived.currency_final, derived.currency_final, json.dumps(derived.amounts),
             json.dumps(derived.line_totals), id_),
        )
