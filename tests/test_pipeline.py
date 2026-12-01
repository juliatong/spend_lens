from datetime import datetime, timezone

import pytest

from fakes import MISSING, SMS, SMS_EXTRACTION, FakeClient
from spend_lens.extract import PROMPT_VERSION, ExtractionFailed
from spend_lens.pipeline import ingest, recheck
from spend_lens.store import connect, list_by_status

NOW = datetime(2026, 12, 7, 9, 1, tzinfo=timezone.utc)


@pytest.fixture
def conn():
    return connect(":memory:")


def test_clean_sms_is_saved_as_ok(conn):
    record, created = ingest(SMS, "sms", conn=conn, client=FakeClient(), now=NOW)
    assert created and record.id is not None
    assert record.status == "ok" and record.review_reasons == []
    assert record.currency_final == "SGD" and record.currency_source == "extracted"
    assert (record.model, record.prompt_version, record.attempts) == ("claude-opus-5-5", PROMPT_VERSION, 1)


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


# --- recheck ----------------------------------------------------------------

def make_stale(conn, client):
    """Save a clean SMS, then fake an old rule having flagged it."""
    record, _ = ingest(SMS, "sms", conn=conn, client=client, now=NOW)
    with conn:
        conn.execute("UPDATE receipts SET status = 'needs_review', review_reasons = '[\"old rule\"]'")
    return record


def test_recheck_fixes_stale_verdict_without_claude(conn):
    client = FakeClient()
    record = make_stale(conn, client)
    changes = recheck(conn)
    assert [(c.id, c.old_status, c.new_status) for c in changes] == [(record.id, "needs_review", "ok")]
    assert list_by_status(conn, "ok")[0].review_reasons == []
    assert len(client.calls) == 1  # only the original ingest paid


def test_recheck_twice_changes_nothing(conn):
    make_stale(conn, FakeClient())
    recheck(conn)
    assert recheck(conn) == []


def test_recheck_keeps_claudes_answer(conn):
    record = make_stale(conn, FakeClient())
    recheck(conn)
    assert list_by_status(conn, "ok")[0].extraction == record.extraction


# --- currency: Claude's raw answer kept, code derives the ISO code ---------

RM_SMS = SMS_EXTRACTION.model_copy(update={"currency": SMS_EXTRACTION.currency.model_copy(update={"value": "RM"})})


def test_symbol_becomes_iso_code_but_raw_answer_is_kept(conn):
    record, _ = ingest(SMS, "sms", conn=conn, client=FakeClient(parsed=RM_SMS), now=NOW)
    assert record.currency_final == "MYR"
    assert record.extraction.currency.value == "RM"  # so we can still measure the prompt


def test_recheck_fixes_old_currency_for_free(conn):
    client = FakeClient(parsed=RM_SMS)
    ingest(SMS, "sms", conn=conn, client=client, now=NOW)
    with conn:  # what v1 stored: the symbol as-is
        conn.execute("UPDATE receipts SET currency_final = 'RM'")
    changes = recheck(conn)
    assert [(c.old_currency, c.new_currency) for c in changes] == [("RM", "MYR")]
    assert len(client.calls) == 1


def test_recheck_never_overrides_a_reviewer(conn):
    ingest(SMS, "sms", conn=conn, client=FakeClient(parsed=RM_SMS), now=NOW)
    with conn:
        conn.execute("UPDATE receipts SET currency_final = 'SGD', currency_source = 'reviewer'")
    recheck(conn)
    assert list_by_status(conn, "ok")[0].currency_final == "SGD"


# --- money: Claude's raw answer kept, code derives a plain amount ----------

DOT_SMS = SMS_EXTRACTION.model_copy(update={"total": SMS_EXTRACTION.total.model_copy(update={"value": "6.500"})})


def test_separator_becomes_plain_amount_but_raw_answer_is_kept(conn):
    record, _ = ingest(SMS, "sms", conn=conn, client=FakeClient(parsed=DOT_SMS), now=NOW)
    assert record.amounts["total"] == "6500"
    assert record.extraction.total.value == "6.500"  # so we can still measure the prompt


def test_recheck_backfills_amounts_for_free(conn):
    client = FakeClient()
    ingest(SMS, "sms", conn=conn, client=client, now=NOW)
    with conn:  # what rows saved before this column existed look like
        conn.execute("UPDATE receipts SET amounts = '{}'")
    changes = recheck(conn)
    assert [c.amounts_changed for c in changes] == [["total"]]
    assert list_by_status(conn, "ok")[0].amounts["total"] == "6.50"
    assert len(client.calls) == 1


# --- received date: only messages pass it to Claude ---------------------------

RECEIVED = datetime(2026, 11, 28, 9, 0, tzinfo=timezone.utc)


def sent_text(client):
    return client.sent["messages"][0]["content"]


def test_sms_sends_received_date_and_stores_it(conn):
    client = FakeClient()
    record, _ = ingest(SMS, "sms", conn=conn, client=client, now=NOW, received_at=RECEIVED)
    assert "<received>2026-11-28</received>" in sent_text(client)
    assert record.received_at == RECEIVED


def test_scan_never_sends_received_date(conn):
    client = FakeClient()
    record, _ = ingest(SMS, "cord", conn=conn, client=client, now=NOW, received_at=RECEIVED)
    assert "<received>" not in sent_text(client)  # an upload time is not a purchase date
    assert record.received_at == RECEIVED  # still kept, as provenance


# --- line totals: same pattern as amounts -----------------------------------------

from spend_lens.schema import LineItem  # noqa: E402

DOT_LINE = SMS_EXTRACTION.model_copy(update={"line_items": [
    LineItem(name="COFFEE", quantity="1", line_total="6.500", evidence="SGD 6.50")]})


def test_line_total_becomes_plain_but_raw_answer_is_kept(conn):
    record, _ = ingest(SMS, "sms", conn=conn, client=FakeClient(parsed=DOT_LINE), now=NOW)
    assert record.line_totals == ["6500"]
    assert record.extraction.line_items[0].line_total == "6.500"


def test_recheck_backfills_line_totals_for_free(conn):
    client = FakeClient(parsed=DOT_LINE)
    ingest(SMS, "sms", conn=conn, client=client, now=NOW)
    paid = len(client.calls)  # 2: this answer fails the sum check, so ingest retried once
    with conn:  # rows saved before this column existed
        conn.execute("UPDATE receipts SET line_totals = '[]'")
    changes = recheck(conn)
    assert changes[0].amounts_changed == ["line_totals"]
    assert len(client.calls) == paid  # recheck itself never calls Claude


# --- E5c: one neutral retry, only for misreads ------------------------------------

from spend_lens.pipeline import RETRY_NOTE  # noqa: E402

MISQUOTED = SMS_EXTRACTION.model_copy(update={"total": SMS_EXTRACTION.total.model_copy(update={"evidence": "SGD 9.99"})})
NO_BETTER = MISQUOTED.model_copy(update={"date": MISQUOTED.date.model_copy(update={"evidence": "29 Nov 2026"})})


def last_message(client):
    return client.calls[-1]["messages"][0]["content"]


def test_clean_answer_is_not_retried(conn):
    client = FakeClient()
    record, _ = ingest(SMS, "sms", conn=conn, client=client, now=NOW)
    assert (record.attempts, len(client.calls)) == (1, 1)


def test_misread_is_retried_once_and_the_better_answer_kept(conn):
    client = FakeClient(parsed=[MISQUOTED, SMS_EXTRACTION])
    record, _ = ingest(SMS, "sms", conn=conn, client=client, now=NOW)
    assert (record.attempts, len(client.calls), record.status) == (2, 2, "ok")
    assert (record.input_tokens, record.output_tokens) == (2400, 600)  # both calls are paid for
    assert record.request_id == "req_test1"  # the kept answer's request


def test_retry_note_is_neutral(conn):
    client = FakeClient(parsed=[MISQUOTED, SMS_EXTRACTION])
    ingest(SMS, "sms", conn=conn, client=client, now=NOW)
    assert last_message(client).endswith(RETRY_NOTE)
    for leak in ("evidence_in_text", "9.99", "6.50", "total"):  # no check name, no value, no field
        assert leak not in RETRY_NOTE


def test_retry_that_is_no_better_keeps_the_first_answer(conn):
    client = FakeClient(parsed=[MISQUOTED, NO_BETTER])
    record, _ = ingest(SMS, "sms", conn=conn, client=client, now=NOW)
    assert record.attempts == 2 and record.extraction == MISQUOTED and record.status == "needs_review"


def test_honest_flag_is_not_retried(conn):
    no_currency = SMS_EXTRACTION.model_copy(update={"currency": SMS_EXTRACTION.currency.model_validate(MISSING)})
    client = FakeClient(parsed=no_currency)
    record, _ = ingest(SMS, "sms", conn=conn, client=client, now=NOW)
    assert record.status == "needs_review" and len(client.calls) == 1  # missing is honest: re-reading won't help


def test_failed_retry_keeps_the_first_answer(conn):
    client = FakeClient(parsed=MISQUOTED, error=[None, ExtractionFailed("stop_reason=refusal")])
    record, created = ingest(SMS, "sms", conn=conn, client=client, now=NOW)
    assert created and record.attempts == 2 and record.extraction == MISQUOTED
    assert (record.input_tokens, record.output_tokens) == (1200, 300)  # the failed call returned no usage
