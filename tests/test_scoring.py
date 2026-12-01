"""One test per grid cell, on the fake SMS from fakes.py (no Claude, no cost)."""

from datetime import datetime, timezone

from fakes import MISSING, SMS, SMS_EXTRACTION, FakeClient, found
from spend_lens.pipeline import ingest
from spend_lens.schema import LineItem
from spend_lens.scoring import score_receipt, summarize
from spend_lens.store import connect

NOW = datetime(2026, 12, 7, tzinfo=timezone.utc)
LABEL = {
    "fields": {"merchant": "TIONG BAHRU BAKERY", "date": "2026-11-28", "currency": "SGD", "total": "6.50",
               "subtotal": None, "tax": None, "service_charge": None, "tip": None, "discount": None,
               "adjustments": None},
    "line_items": [],
}


def record_for(extraction, status=None):
    record, _ = ingest(SMS, "sms", conn=connect(":memory:"), client=FakeClient(parsed=extraction), now=NOW)
    # status override simulates "the checks didn't catch it", to reach the silent cells
    return record.model_copy(update={"status": status}) if status else record


def cell(scores, field):
    return next(s.cell for s in scores if s.field == field)


def with_fields(**fields):
    return SMS_EXTRACTION.model_copy(update={k: SMS_EXTRACTION.total.model_validate(v) for k, v in fields.items()})


def test_all_right_is_A1_and_honest_nulls_are_D():
    scores = score_receipt(LABEL, record_for(SMS_EXTRACTION))
    assert cell(scores, "total") == "A1"
    assert cell(scores, "tip") == "D"
    summary = summarize(scores)
    assert (summary.accuracy, summary.silent) == (1.0, 0)


def test_right_value_marked_ambiguous_is_B():
    ext = with_fields(total={"value": "6.50", "evidence": "SGD 6.50", "issue": "ambiguous"})
    assert cell(score_receipt(LABEL, record_for(ext)), "total") == "B"


def test_wrong_value_on_reviewed_receipt_is_D():
    ext = with_fields(total=found("6.00", "SGD 6.50"))  # evidence_matches_value fails -> needs_review
    scores = score_receipt(LABEL, record_for(ext))
    assert cell(scores, "total") == "D" and not summarize(scores).accuracy == 1.0


def test_wrong_value_with_real_quote_not_reviewed_is_A2():
    ext = with_fields(total=found("6.00", "SGD 6.50"))
    assert cell(score_receipt(LABEL, record_for(ext, status="ok")), "total") == "A2"


def test_made_up_value_not_reviewed_is_C():
    ext = with_fields(tip=found("1.00", "TIP 1.00"))
    assert cell(score_receipt(LABEL, record_for(ext, status="ok")), "tip") == "C"


def test_missed_value_not_reviewed_is_miss():
    label = LABEL | {"fields": LABEL["fields"] | {"discount": "0.50"}}
    scores = score_receipt(label, record_for(SMS_EXTRACTION))  # Claude: discount not_present
    assert cell(scores, "discount") == "miss" and summarize(scores).silent == 1


def test_line_items_match_on_quantity_and_total_not_name():
    label = LABEL | {"line_items": [{"name": "Kimchi P", "quantity": "1", "line_total": "6500"}]}
    ext = SMS_EXTRACTION.model_copy(update={"line_items": [
        LineItem(name="KIMCHI PANCAKE", quantity="1x", line_total="6,500", evidence="SGD 6.50"),
        LineItem(name="EXTRA", quantity="1", line_total="99", evidence="made up"),
    ]})
    scores = score_receipt(label, record_for(ext, status="ok"))
    assert cell(scores, "line[0]") == "A1"
    assert cell(scores, "line[extra]") == "C"


def test_null_label_and_null_answer_is_correct():
    ext = with_fields(currency=MISSING)
    label = LABEL | {"fields": LABEL["fields"] | {"currency": None}}
    assert next(s for s in score_receipt(label, record_for(ext)) if s.field == "currency").correct


def test_currency_is_scored_on_the_final_iso_code():
    rm = SMS_EXTRACTION.model_copy(update={"currency": SMS_EXTRACTION.currency.model_copy(update={"value": "S$"})})
    assert cell(score_receipt(LABEL, record_for(rm)), "currency") == "A1"  # S$ -> SGD by the safety net


def test_money_is_scored_on_the_plain_amount():
    record = record_for(SMS_EXTRACTION)
    assert cell(score_receipt(LABEL, record), "total") == "A1"
    unfixed = record.model_copy(update={"amounts": record.amounts | {"total": None}})
    assert not next(s for s in score_receipt(LABEL, unfixed) if s.field == "total").correct


# --- merchant: formatting ignored, anything else needs a human "accept" ------

def merchant_cell(label_merchant, got, accept=None):
    label = LABEL | {"fields": LABEL["fields"] | {"merchant": label_merchant}}
    if accept:
        label["accept"] = {"merchant": accept}
    return cell(score_receipt(label, record_for(with_fields(merchant=found(got, "TIONG BAHRU BAKERY")))), "merchant")


def test_merchant_ignores_case_punctuation_and_spacing():
    assert merchant_cell("TIONG BAHRU BAKERY", "Tiong-Bahru  Bakery") == "A1"


def test_merchant_store_number_is_wrong_unless_accepted():
    assert merchant_cell("TIONG BAHRU BAKERY(#12)", "TIONG BAHRU BAKERY") != "A1"
    assert merchant_cell("TIONG BAHRU BAKERY(#12)", "TIONG BAHRU BAKERY", accept=["TIONG BAHRU BAKERY"]) == "A1"


def test_merchant_different_outlet_is_wrong():
    assert merchant_cell("TIONG BAHRU BAKERY", "TIONG BAHRU BAKERY SAFRA") != "A1"


def test_line_items_are_scored_on_the_plain_line_totals():
    label = LABEL | {"line_items": [{"name": "Kimchi P", "quantity": "1", "line_total": "6500"}]}
    ext = SMS_EXTRACTION.model_copy(update={"line_items": [
        LineItem(name="KIMCHI PANCAKE", quantity="1", line_total="6.500", evidence="SGD 6.50")]})
    record = record_for(ext, status="ok")
    assert cell(score_receipt(label, record), "line[0]") == "A1"  # 6.500 -> 6500 by the net
    not_rechecked = record.model_copy(update={"line_totals": []})
    assert not next(s for s in score_receipt(label, not_rechecked) if s.field == "line[0]").correct
