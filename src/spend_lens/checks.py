"""Step 5 of /ingest: deterministic checks on the model's reply (docs/schema.md, section 3).

Every check is a pure function with the same signature:

    check(result: ExtractionResult, raw_text: str) -> CheckResult

No AI, no I/O, so each one is unit-testable. A failed check flags; it never rejects.
"""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from spend_lens.schema import Extracted, ExtractionResult

MONEY_FIELDS = ("total", "subtotal", "tax", "service_charge", "tip", "discount", "adjustments")
NUMBER = re.compile(r"-?\d[\d.,]*")


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    detail: str = ""
    skipped: bool = False  # couldn't run (e.g. no line items); counts as passed, but isn't verified


def _skip(name: str, reason: str) -> CheckResult:
    return CheckResult(name, passed=True, detail=f"skipped: {reason}", skipped=True)


def _result(name: str, problems: list[str]) -> CheckResult:
    return CheckResult(name, passed=not problems, detail="; ".join(problems))


def wrapped_fields(result: ExtractionResult) -> list[tuple[str, Extracted]]:
    """Every {value, evidence, issue} field, by name."""
    return [
        (name, getattr(result, name))
        for name in type(result).model_fields
        if isinstance(getattr(result, name), Extracted)
    ]


def _squash(text: str) -> str:
    """Collapse runs of whitespace: OCR spacing is noise, the characters are not."""
    return " ".join(text.split())


def parse_money(token: str) -> Decimal | None:
    """Parse one printed amount.

    '1,591,600' -> 1591600   '75.000' -> 75000   (one separator kind, groups of 3: thousands)
    '12.50' -> 12.50         '45,00' -> 45.00    (last group not 3 digits: decimals)
    '1.234,56' -> 1234.56    (mixed separators: the last one is the decimal point)
    '40,000.' -> 40000       (stray trailing dot, seen in CORD)
    Known blind spot: '1.500' is read as 1500, never 1.5.
    """
    t = token.strip().rstrip(".,")
    negative = t.startswith("-")
    t = t.lstrip("-")
    if not t or not t[0].isdigit():
        return None
    separators = {c for c in t if c in ",."}
    if separators:
        last = max(t.rfind(","), t.rfind("."))
        decimals = t[last + 1 :]
        if len(separators) == 2 or len(decimals) != 3:
            t = re.sub(r"[.,]", "", t[:last]) + "." + decimals
        else:
            t = re.sub(r"[.,]", "", t)
    try:
        amount = Decimal(t)
    except InvalidOperation:
        return None
    return -amount if negative else amount


# --- schema check ---------------------------------------------------------


def wrapper_rules(result: ExtractionResult, raw_text: str) -> CheckResult:
    """A value needs evidence; a null needs an issue."""
    problems = []
    for name, field in wrapped_fields(result):
        if field.value is not None and field.evidence is None:
            problems.append(f"{name}: value without evidence")
        if field.value is None and field.issue is None:
            problems.append(f"{name}: null without issue")
    return _result("wrapper_rules", problems)


# --- grounding checks -----------------------------------------------------


def evidence_in_text(result: ExtractionResult, raw_text: str) -> CheckResult:
    """Every quote must appear in the source. The one check a made-up quote can't pass."""
    source = _squash(raw_text)
    quotes = [(name, f.evidence) for name, f in wrapped_fields(result) if f.evidence]
    quotes += [(f"line_items[{i}]", item.evidence) for i, item in enumerate(result.line_items)]
    problems = [f"{name}: {quote!r} not in source" for name, quote in quotes if _squash(quote) not in source]
    return _result("evidence_in_text", problems)


def evidence_matches_value(result: ExtractionResult, raw_text: str) -> CheckResult:
    """Each money value must be a number printed in its own evidence.

    Compares absolute values ('DISC -2.00' supports discount '2.00'); wrong signs are
    caught by the sum check instead.
    """
    pairs = [(name, getattr(result, name).value, getattr(result, name).evidence) for name in MONEY_FIELDS]
    pairs += [(f"line_items[{i}]", item.line_total, item.evidence) for i, item in enumerate(result.line_items)]

    problems = []
    for name, value, evidence in pairs:
        if value is None or evidence is None:
            continue  # wrapper_rules reports these
        expected = parse_money(value)
        if expected is None:
            problems.append(f"{name}: value {value!r} is not a number")
            continue
        printed = [parse_money(token) for token in NUMBER.findall(evidence)]
        if not any(p is not None and abs(p) == abs(expected) for p in printed):
            problems.append(f"{name}: {value!r} not printed in evidence {evidence!r}")
    return _result("evidence_matches_value", problems)


# --- consistency checks ---------------------------------------------------


def _amount(field: Extracted) -> Decimal | None:
    return parse_money(field.value) if field.value is not None else None


def _tolerance(amounts: list[Decimal]) -> Decimal:
    """Smallest unit printed on the receipt: 0.01 if any amount has cents, else 1."""
    return Decimal("0.01") if any(a != a.to_integral_value() for a in amounts) else Decimal("1")


def sum_matches_total(result: ExtractionResult, raw_text: str) -> CheckResult:
    """sum(line_total) + tax + service + tip - discount + adjustments == total.

    Also accepts tax-inclusive receipts ("GST included 0.90"), where tax is already
    inside the item prices. The detail records which formula matched, so week 4 can
    count how often the inclusive branch is used.
    """
    name = "sum_matches_total"
    if not result.line_items:
        return _skip(name, "no line items")
    total = _amount(result.total)
    if total is None:
        return _skip(name, "no total")
    lines = [parse_money(item.line_total) if item.line_total else None for item in result.line_items]
    if any(line is None for line in lines):
        return _skip(name, "a line item has no readable total")

    def part(field_name: str) -> Decimal:
        return _amount(getattr(result, field_name)) or Decimal(0)

    items = sum(lines, Decimal(0))
    without_tax = (items + part("service_charge") + part("tip")
                   - abs(part("discount")) + part("adjustments"))
    with_tax = without_tax + part("tax")
    tolerance = _tolerance([*lines, total, with_tax])

    if abs(with_tax - total) <= tolerance:
        return CheckResult(name, passed=True)
    if part("tax") and abs(without_tax - total) <= tolerance:
        return CheckResult(name, passed=True, detail="matched as tax-inclusive")
    diff = with_tax - total
    return CheckResult(name, passed=False,
                       detail=f"items {items} + extras = {with_tax}, but total is {total} (off by {diff})")


ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _iso_date(value: str) -> date | None:
    """'2026-11-05' -> date. None for '05/11', '20261105' or '2026-02-30'."""
    if not ISO_DATE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None  # right shape, impossible date


def date_is_iso(result: ExtractionResult, raw_text: str) -> CheckResult:
    """The date must be a real YYYY-MM-DD. A flag, not a fix: '05/11' could be 5 Nov or 11 May."""
    name = "date_is_iso"
    if result.date.value is None:
        return _skip(name, "no date")
    if _iso_date(result.date.value) is None:
        return CheckResult(name, passed=False, detail=f"date {result.date.value!r} is not a real YYYY-MM-DD")
    return CheckResult(name, passed=True)


def date_not_future(result: ExtractionResult, raw_text: str, today: date | None = None) -> CheckResult:
    """The purchase date can't be after today. `today` is injectable so tests are repeatable."""
    name = "date_not_future"
    if result.date.value is None:
        return _skip(name, "no date")
    purchased = _iso_date(result.date.value)
    if purchased is None:
        return _skip(name, "date not readable (date_is_iso reports it)")
    today = today or date.today()
    if purchased > today:
        return CheckResult(name, passed=False, detail=f"date {purchased} is after today ({today})")
    return CheckResult(name, passed=True)


# --- currency safety net ----------------------------------------------------

# Printed symbol -> ISO 4217 code. A bare "$" or "¥" means several currencies, so it is
# left out on purpose: to_iso returns None and currency_is_known sends the receipt to review.
SYMBOLS = {"RM": "MYR", "RP": "IDR", "S$": "SGD", "US$": "USD", "€": "EUR", "£": "GBP"}
ISO_CODES = {"MYR", "IDR", "SGD", "USD", "EUR", "GBP", "AUD", "HKD", "THB", "JPY", "CNY"}


def to_iso(currency: str | None) -> str | None:
    """'RM' -> 'MYR', 'myr' -> 'MYR'. None when unknown or ambiguous ('$')."""
    if currency is None:
        return None
    key = currency.strip().upper()
    return key if key in ISO_CODES else SYMBOLS.get(key)


def currency_is_known(result: ExtractionResult, raw_text: str) -> CheckResult:
    name = "currency_is_known"
    value = result.currency.value
    if value is None:
        return _skip(name, "no currency")
    if to_iso(value) is None:
        return CheckResult(name, passed=False, detail=f"{value!r} is not a known currency code or symbol")
    return CheckResult(name, passed=True)


# --- refund safety net ------------------------------------------------------

# Not "credit": "paid by credit card" is on ordinary receipts and would flag them all.
REFUND_WORDS = re.compile(r"\b(refund(ed)?|revers(al|ed))\b", re.IGNORECASE)


def refund_is_negative(result: ExtractionResult, raw_text: str) -> CheckResult:
    """A refund lowers spending, so its total must be negative.

    A flag, not a fix: code doesn't flip a sign on a guess. Searches the whole text, not just
    the evidence, so a footer like "no refunds after 30 days" can false-alarm; that costs a
    review, while a missed refund is a silent error.
    """
    name = "refund_is_negative"
    total = _amount(result.total)
    if total is None:
        return _skip(name, "no total")
    word = REFUND_WORDS.search(raw_text)
    if word and total > 0:
        return CheckResult(name, passed=False, detail=f"text says {word.group()!r} but total {total} is positive")
    return CheckResult(name, passed=True)


# --- money safety net -------------------------------------------------------


def to_plain(amount: str | None) -> str | None:
    """'40.000' -> '40000', '1,234.50' -> '1234.50': a string Decimal() reads right.

    Decimal('40.000') is 40, not 40000, so Claude's raw value must never be summed directly.
    None when unreadable; evidence_matches_value already flags that.
    """
    parsed = parse_money(amount) if amount is not None else None
    return format(parsed, "f") if parsed is not None else None


def plain_amounts(result: ExtractionResult) -> dict[str, str | None]:
    return {name: to_plain(getattr(result, name).value) for name in MONEY_FIELDS}


def plain_line_totals(result: ExtractionResult) -> list[str | None]:
    """One plain line_total per line item, same order as extraction.line_items."""
    return [to_plain(item.line_total) for item in result.line_items]


# --- running all checks and deciding status -------------------------------

ALL_CHECKS = [wrapper_rules, evidence_in_text, evidence_matches_value, sum_matches_total, date_is_iso,
              date_not_future, currency_is_known, refund_is_negative]

Source = Literal["cord", "sroie", "email", "sms", "manual"]
REQUIRED: dict[str, tuple[str, ...]] = {
    "sms": ("date", "currency", "total"),  # merchant is often a bank descriptor like GRAB*FOOD
    "cord": ("total",),  # the public dataset deleted merchant, date and currency: they can never be there
}
DEFAULT_REQUIRED = ("merchant", "date", "currency", "total")

Status = Literal["ok", "needs_review"]


def run_checks(result: ExtractionResult, raw_text: str, today: date | None = None) -> list[CheckResult]:
    return [
        check(result, raw_text, today=today) if check is date_not_future else check(result, raw_text)
        for check in ALL_CHECKS
    ]


def decide_status(result: ExtractionResult, checks: list[CheckResult], source: Source) -> tuple[Status, list[str]]:
    """The verdict is made by code: the model's flags and the check results are only evidence."""
    reasons = []
    for field_name in REQUIRED.get(source, DEFAULT_REQUIRED):
        field = getattr(result, field_name)
        if field.value is None:
            reasons.append(f"missing {field_name} ({field.issue})")
    for field_name, field in wrapped_fields(result):
        if field.issue == "ambiguous" and field.value is not None:
            reasons.append(f"ambiguous {field_name}: {field.value!r} from {field.evidence!r}")
    reasons += [f"failed {c.name}: {c.detail}" for c in checks if not c.passed]
    return ("needs_review" if reasons else "ok"), reasons
