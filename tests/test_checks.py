from decimal import Decimal

import pytest

from spend_lens.checks import evidence_in_text, evidence_matches_value, parse_money, wrapper_rules
from spend_lens.schema import ExtractionResult

# Trimmed CORD receipt 0. Note the uneven OCR spacing.
RAW = """2 x Tahu Goreng      36,000
3 x Bbk Panggang Sam   366,000
SUBTOTAL          1,346,000
ROUNDING                -45
TOTAL             1,591,600"""

MISSING = {"value": None, "evidence": None, "issue": "not_present"}
FIELDS = ["merchant", "date", "currency", "total", "subtotal", "tax",
          "service_charge", "tip", "discount", "adjustments"]


def make(**overrides) -> ExtractionResult:
    """A reply where every field is not_present, except the ones given."""
    data = {name: MISSING for name in FIELDS} | {"line_items": []}
    return ExtractionResult.model_validate(data | overrides)


def found(value, evidence):
    return {"value": value, "evidence": evidence, "issue": None}


# --- parse_money ----------------------------------------------------------


@pytest.mark.parametrize("token, expected", [
    ("1,591,600", "1591600"),
    ("75.000", "75000"),
    ("12.50", "12.50"),
    ("45,00", "45.00"),
    ("1.234,56", "1234.56"),
    ("40,000.", "40000"),
    ("-45", "-45"),
    ("0", "0"),
])
def test_parse_money(token, expected):
    assert parse_money(token) == Decimal(expected)


def test_parse_money_rejects_text():
    assert parse_money("TOTAL") is None


# --- wrapper_rules --------------------------------------------------------


def test_wrapper_rules_pass_when_everything_flagged():
    assert wrapper_rules(make(), RAW).passed


def test_wrapper_rules_value_without_evidence():
    check = wrapper_rules(make(total=found("1591600", None)), RAW)
    assert not check.passed
    assert "total: value without evidence" in check.detail


def test_wrapper_rules_null_without_issue():
    check = wrapper_rules(make(tip={"value": None, "evidence": None, "issue": None}), RAW)
    assert not check.passed
    assert "tip: null without issue" in check.detail


# --- evidence_in_text -----------------------------------------------------


def test_evidence_in_text_ignores_ocr_spacing():
    assert evidence_in_text(make(total=found("1591600", "TOTAL 1,591,600")), RAW).passed


def test_evidence_in_text_catches_made_up_quote():
    check = evidence_in_text(make(total=found("1600000", "TOTAL 1,600,000")), RAW)
    assert not check.passed


def test_evidence_in_text_checks_line_items():
    item = {"name": "Nasi", "quantity": "1", "line_total": "99000", "evidence": "1 x Nasi 99,000"}
    check = evidence_in_text(make(line_items=[item]), RAW)
    assert not check.passed
    assert "line_items[0]" in check.detail


# --- evidence_matches_value -----------------------------------------------


def test_evidence_matches_value_pass():
    item = {"name": "Tahu Goreng", "quantity": "2", "line_total": "36000",
            "evidence": "2 x Tahu Goreng 36,000"}
    result = make(total=found("1591600", "TOTAL 1,591,600"),
                  adjustments=found("-45", "ROUNDING -45"),
                  line_items=[item])
    assert evidence_matches_value(result, RAW).passed


def test_evidence_matches_value_catches_real_quote_wrong_value():
    # Cell A2: the quote is real, the value was misread.
    check = evidence_matches_value(make(total=found("1346000", "TOTAL 1,591,600")), RAW)
    assert not check.passed
    assert "total" in check.detail


def test_evidence_matches_value_known_gap_any_number_on_the_line():
    # KNOWN GAP, pinned on purpose: line_total '2' matches the quantity '2' printed
    # on the same line. This check can't tell which number is which; the sum check
    # (E4b) catches it because the items no longer add up to the subtotal.
    item = {"name": "Tahu Goreng", "quantity": "2", "line_total": "2",
            "evidence": "2 x Tahu Goreng 36,000"}
    assert evidence_matches_value(make(line_items=[item]), RAW).passed


# --- sum_matches_total ----------------------------------------------------

from datetime import date  # noqa: E402

from spend_lens.checks import date_not_future, decide_status, run_checks, sum_matches_total  # noqa: E402


def item(line_total, name="x"):
    return {"name": name, "quantity": "1", "line_total": line_total, "evidence": f"1 {name} {line_total}"}


# CORD receipt 1: 6 items -> 503,000 subtotal, + 25,150 service + 52,815 tax = 580,965
RECEIPT_1 = dict(
    line_items=[item(v) for v in ["58000", "165000", "195000", "22000", "28000", "35000"]],
    service_charge=found("25150", "SERVICE 25,150"),
    tax=found("52815", "TAX 52,815"),
    total=found("580965", "TOTAL 580,965"),
)


def test_sum_passes_on_cord_receipt_1():
    assert sum_matches_total(make(**RECEIPT_1), RAW).passed


def test_sum_needs_the_rounding_line():
    # CORD receipt 0 squeezed into one line item: 1,346,000 + 100,950 + 144,695 - 45 = 1,591,600
    parts = dict(line_items=[item("1346000")], service_charge=found("100950", "100,950"),
                 tax=found("144695", "144,695"), total=found("1591600", "1,591,600"))
    assert sum_matches_total(make(**parts, adjustments=found("-45", "-45")), RAW).passed
    missed = sum_matches_total(make(**parts), RAW)  # model missed the ROUNDING line
    assert not missed.passed
    assert "off by 45" in missed.detail


def test_sum_catches_the_quantity_digit_gap_from_e4a():
    receipt = dict(RECEIPT_1, line_items=[item("2"), *RECEIPT_1["line_items"][1:]])
    assert not sum_matches_total(make(**receipt), RAW).passed


def test_sum_allows_one_cent_rounding():
    receipt = dict(line_items=[item("10.00"), item("2.50")], total=found("12.51", "12.51"))
    assert sum_matches_total(make(**receipt), RAW).passed


def test_sum_accepts_tax_inclusive_receipt():
    # Singapore cafe: prices already include GST; "GST included 0.90" is printed below the total.
    receipt = dict(line_items=[item("6.50", "Latte"), item("4.40", "Croissant")],
                   tax=found("0.90", "GST included 0.90"), total=found("10.90", "TOTAL 10.90"))
    check = sum_matches_total(make(**receipt), RAW)
    assert check.passed
    assert check.detail == "matched as tax-inclusive"


def test_sum_still_fails_when_neither_formula_matches():
    receipt = dict(line_items=[item("6.50"), item("4.40")],
                   tax=found("0.90", "GST 0.90"), total=found("12.00", "TOTAL 12.00"))
    assert not sum_matches_total(make(**receipt), RAW).passed


def test_sum_skipped_for_sms_with_no_items():
    check = sum_matches_total(make(total=found("45.00", "SGD 45.00")), RAW)
    assert check.passed and check.skipped


# --- date_not_future ------------------------------------------------------

TODAY = date(2026, 12, 7)


def test_date_in_past_passes():
    assert date_not_future(make(date=found("2026-11-28", "28 Nov")), RAW, today=TODAY).passed


def test_date_in_future_fails():
    assert not date_not_future(make(date=found("2027-01-02", "02/01/27")), RAW, today=TODAY).passed


def test_date_not_iso_is_left_to_date_is_iso():
    assert date_not_future(make(date=found("28 Nov 2026", "28 Nov")), RAW, today=TODAY).skipped


from spend_lens.checks import date_is_iso  # noqa: E402


@pytest.mark.parametrize("value, ok", [
    ("2026-11-05", True),
    ("05/11", False),        # seen live: sms/1, prompt v2
    ("28 Nov 2026", False),
    ("20261105", False),     # Python's fromisoformat accepts this; the schema doesn't
    ("2026-02-30", False),   # right shape, impossible date
])
def test_date_is_iso(value, ok):
    assert date_is_iso(make(date=found(value, "x")), RAW).passed is ok


def test_date_is_iso_skips_when_no_date():
    assert date_is_iso(make(), RAW).skipped


def test_date_missing_is_skipped():
    assert date_not_future(make(), RAW, today=TODAY).skipped


# --- decide_status --------------------------------------------------------

GOOD = dict(RECEIPT_1, merchant=found("Cafe", "Cafe"), date=found("2026-11-28", "28 Nov"),
            currency=found("IDR", "Rp"))
GOOD_RAW = "Cafe 28 Nov Rp\n" + "\n".join(i["evidence"] for i in RECEIPT_1["line_items"]) + \
           "\nSERVICE 25,150\nTAX 52,815\nTOTAL 580,965"


def test_status_ok_when_everything_is_clean():
    result = make(**GOOD)
    status, reasons = decide_status(result, run_checks(result, GOOD_RAW), "cord")
    assert (status, reasons) == ("ok", [])


def test_status_review_when_currency_not_present():
    # Your E2 decision: no currency printed -> no default, a human decides.
    result = make(**(GOOD | {"currency": MISSING}))
    status, reasons = decide_status(result, run_checks(result, GOOD_RAW), "sroie")
    assert status == "needs_review"
    assert "missing currency (not_present)" in reasons


# CORD's public release deleted merchant, date and currency: only total is required.
CORD_REDACTED = dict(RECEIPT_1)  # merchant/date/currency stay MISSING
CORD_RAW = "\n".join(i["evidence"] for i in RECEIPT_1["line_items"]) + \
           "\nSERVICE 25,150\nTAX 52,815\nTOTAL 580,965"


def test_status_cord_ok_without_redacted_fields():
    result = make(**CORD_REDACTED)
    status, reasons = decide_status(result, run_checks(result, CORD_RAW), "cord")
    assert (status, reasons) == ("ok", [])


def test_status_cord_invented_merchant_still_flagged():
    # Relaxing "required" must not let a made-up value through: grounding still catches it.
    result = make(**(CORD_REDACTED | {"merchant": found("Warung Bali", "Warung Bali")}))
    status, reasons = decide_status(result, run_checks(result, CORD_RAW), "cord")
    assert status == "needs_review"
    assert any(r.startswith("failed evidence_in_text") for r in reasons)


def test_status_sms_does_not_require_merchant():
    sms = dict(date=found("2026-11-28", "28 Nov"), currency=found("SGD", "SGD"),
               total=found("45.00", "SGD 45.00"))
    raw = "SGD 45.00 debited at GRAB*FOOD on 28 Nov"
    result = make(**sms)
    status, _ = decide_status(result, run_checks(result, raw), "sms")
    assert status == "ok"


def test_status_review_when_ambiguous_even_with_a_value():
    result = make(**(GOOD | {"date": {"value": "2026-03-04", "evidence": "03/04/26", "issue": "ambiguous"}}))
    status, reasons = decide_status(result, [], "cord")
    assert status == "needs_review"
    assert any(r.startswith("ambiguous date") for r in reasons)


# --- currency safety net ----------------------------------------------------

from spend_lens.checks import currency_is_known, to_iso  # noqa: E402


@pytest.mark.parametrize("printed, iso", [
    ("RM", "MYR"), ("Rp", "IDR"), ("S$", "SGD"), ("myr", "MYR"), ("SGD", "SGD"),
    ("$", None),     # USD? SGD? AUD? ambiguous: a human decides
    ("XYZ", None),   # not a currency we know
    (None, None),
])
def test_to_iso(printed, iso):
    assert to_iso(printed) == iso


def test_currency_is_known_flags_a_bare_dollar():
    result = make(**(GOOD | {"currency": found("$", "$")}))
    check = currency_is_known(result, GOOD_RAW)
    assert not check.passed and "'$'" in check.detail


def test_currency_is_known_skips_when_no_currency():
    assert currency_is_known(make(**RECEIPT_1), "").skipped


from spend_lens.checks import to_plain  # noqa: E402


@pytest.mark.parametrize("raw, plain", [
    ("40.000", "40000"),       # IDR thousands dot: Decimal("40.000") would be 40
    ("1,234.50", "1234.50"),
    ("6.50", "6.50"),
    ("-2.00", "-2.00"),
    ("RM 6.50", None),         # not a number: evidence_matches_value flags it
    (None, None),
])
def test_to_plain(raw, plain):
    assert to_plain(raw) == plain


from spend_lens.checks import refund_is_negative  # noqa: E402

REFUND_SMS = "Harbour Bank: Refund of SGD 9.50 from FERN&FOLD credited to card x1234 on 11 Oct 2026."


@pytest.mark.parametrize("raw, total, ok", [
    (REFUND_SMS, "9.50", False),                       # seen live: sms/3, prompt v2 -> silent A2
    (REFUND_SMS, "-9.50", True),
    ("Payment REVERSED: SGD 4.00 at KOPI", "4.00", False),
    ("SGD 6.80 spent. Paid by credit card", "6.80", True),  # "credit" alone is not a refund
    ("Total S$ 12.00", "12.00", True),
])
def test_refund_is_negative(raw, total, ok):
    assert refund_is_negative(make(total=found(total, "9.50")), raw).passed is ok


def test_refund_is_negative_skips_without_total():
    assert refund_is_negative(make(), REFUND_SMS).skipped


from spend_lens.checks import plain_line_totals  # noqa: E402


def test_plain_line_totals_keep_order_and_fix_separators():
    result = make(line_items=[{"name": "A", "quantity": "1", "line_total": "40.000", "evidence": "x"},
                              {"name": "B", "quantity": "1", "line_total": None, "evidence": "y"},
                              {"name": "C", "quantity": "2", "line_total": "12.50", "evidence": "z"}])
    assert plain_line_totals(result) == ["40000", None, "12.50"]
