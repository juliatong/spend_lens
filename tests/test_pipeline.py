from datetime import datetime, timezone

import pytest

from fakes import MISSING, SMS, SMS_EXTRACTION, FakeClient
from spend_lens.extract import ExtractionFailed
from spend_lens.pipeline import ingest
from spend_lens.store import connect

NOW = datetime(2026, 12, 7, 9, 1, tzinfo=timezone.utc)


@pytest.fixture
def conn():
    return connect(":memory:")


def test_clean_sms_is_saved_as_ok(conn):
    record, created = ingest(SMS, "sms", conn=conn, client=FakeClient(), now=NOW)
    assert created and record.id is not None
    assert record.status == "ok" and record.review_reasons == []
    assert record.currency_final == "SGD" and record.currency_source == "extracted"
    assert (record.model, record.prompt_version, record.attempts) == ("claude-opus-5-5", "ingest-v1", 1)


def test_same_text_again_skips_claude(conn):
    client = FakeClient()
    first, _ = ingest(SMS, "sms", conn=conn, client=client, now=NOW)
    second, created = ingest(SMS + "\n", "sms", conn=conn, client=client, now=NOW)
    assert not created and second.id == first.id
    assert len(client.calls) == 1  # paid once


def test_missing_currency_goes_to_review(conn):
    no_currency = SMS_EXTRACTION.model_copy(update={"currency": SMS_EXTRACTION.currency.model_validate(MISSING)})
    record, _ = ingest(SMS, "sms", conn=conn, client=FakeClient(parsed=no_currency), now=NOW)
    assert record.status == "needs_review"
    assert "missing currency (not_present)" in record.review_reasons
    assert record.currency_final is None and record.currency_source is None


def test_unusable_reply_saves_nothing(conn):
    with pytest.raises(ExtractionFailed):
        ingest(SMS, "sms", conn=conn, client=FakeClient(stop_reason="max_tokens"), now=NOW)
    assert conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 0
