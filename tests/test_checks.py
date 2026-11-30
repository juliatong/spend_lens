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
