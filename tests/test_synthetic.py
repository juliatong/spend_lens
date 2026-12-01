"""The generator's answer sheets must agree with their own text (no Claude, no cost)."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from spend_lens.checks import NUMBER, parse_money
from spend_lens.synthetic import LAST_DAY, MONEY_KEYS, generate

SEEDS = (7, 8, 9, 10, 11)  # 7: tuned set, 8-11: held-out sets
RECEIPTS = [r for seed in SEEDS for r in generate(seed)]


def name(r):
    return f"{r.source}:{r.fields['merchant']}:{r.fields['total']}"


def test_same_seed_same_receipts():
    assert [r for seed in SEEDS for r in generate(seed)] == RECEIPTS


def test_different_seed_different_values():
    assert [r.fields for r in generate(7)] != [r.fields for r in generate(8)]


@pytest.mark.parametrize("seed", SEEDS)
def test_ten_emails_five_sms(seed):
    assert [r.source for r in generate(seed)].count("email") == 10
    assert [r.source for r in generate(seed)].count("sms") == 5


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


@pytest.mark.parametrize("seed", SEEDS)
def test_linked_sms_point_at_real_emails(seed):
    emails = [r for r in generate(seed) if r.source == "email"]
    for sms in (r for r in generate(seed) if r.same_purchase):
        source, index = sms.same_purchase.split("/")
        assert source == "email" and emails[int(index)].fields["date"] == sms.fields["date"]


# --- received date: part of the question, derived from values already chosen ---

@pytest.mark.parametrize("r", RECEIPTS, ids=name)
def test_received_is_on_or_after_the_purchase(r):
    bought = date.fromisoformat(r.fields["date"])
    assert r.received is not None and r.received.date() >= bought
    if r.source == "sms":
        assert r.received.date() == bought  # a bank SMS arrives with the charge


def test_forwarded_email_arrives_after_the_purchase():
    forwarded = [r for r in RECEIPTS if r.lines[0] == "From: me@example.com"]
    assert forwarded and all(r.received.date() > date.fromisoformat(r.fields["date"]) for r in forwarded)


FOLDERS = {7: "evals/labels", 8: "evals/heldout", 9: "evals/heldout-9", 10: "evals/heldout-10", 11: "evals/heldout-11"}


@pytest.mark.parametrize("seed", FOLDERS)
def test_labels_on_disk_match_their_generator(seed):
    """If the generator ever rolls the dice differently, reviewed labels would silently go stale."""
    numbers = {"email": 0, "sms": 0}
    for r in generate(seed):
        path = Path(FOLDERS[seed]) / r.source / f"{numbers[r.source]:04}.json"
        numbers[r.source] += 1
        label = json.loads(path.read_text())
        assert (label["text"], label["fields"], label["line_items"]) == (r.lines, r.fields, r.line_items), path
        assert label["received_at"] == r.received.isoformat(), path
