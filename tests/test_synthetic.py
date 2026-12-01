"""The generator's answer sheets must agree with their own text (no Claude, no cost)."""

from datetime import date
from decimal import Decimal

import pytest

from spend_lens.checks import NUMBER, parse_money
from spend_lens.synthetic import LAST_DAY, MONEY_KEYS, generate

RECEIPTS = generate()


def name(r):
    return f"{r.source}:{r.fields['merchant']}"


def test_same_seed_same_receipts():
    assert generate() == RECEIPTS


def test_ten_emails_five_sms():
    assert [r.source for r in RECEIPTS].count("email") == 10
    assert [r.source for r in RECEIPTS].count("sms") == 5


@pytest.mark.parametrize("r", RECEIPTS, ids=name)
def test_every_money_value_is_printed(r):
    printed = {abs(p) for p in (parse_money(t) for t in NUMBER.findall(r.text)) if p is not None}
    for key in MONEY_KEYS:
        if r.fields[key] is not None:
            assert abs(Decimal(r.fields[key])) in printed, key
    for item in r.line_items:
        assert Decimal(item["line_total"]) in printed, item


@pytest.mark.parametrize("r", [r for r in RECEIPTS if r.line_items], ids=name)
def test_items_and_extras_add_up_to_total(r):
    def part(key):
        return Decimal(r.fields[key] or 0)

    items = sum(Decimal(i["line_total"]) for i in r.line_items)
    without_tax = items + part("service_charge") + part("tip") - part("discount") + part("adjustments")
    assert part("total") in (without_tax, without_tax + part("tax"))  # tax-exclusive or tax-inclusive


@pytest.mark.parametrize("r", RECEIPTS, ids=name)
def test_merchant_is_printed_and_date_is_past(r):
    assert r.fields["merchant"].casefold() in r.text.casefold()
    assert date.fromisoformat(r.fields["date"]) <= LAST_DAY


def test_linked_sms_point_at_real_emails():
    emails = [r for r in RECEIPTS if r.source == "email"]
    for sms in (r for r in RECEIPTS if r.same_purchase):
        source, index = sms.same_purchase.split("/")
        assert source == "email" and emails[int(index)].fields["date"] == sms.fields["date"]
