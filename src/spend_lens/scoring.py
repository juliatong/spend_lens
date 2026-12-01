"""Grade a saved answer against its human label, field by field (the A/B/C/D grid).

                 no flag                 flagged
    right        A1                      B  (false alarm)
    wrong        A2 / C / miss (silent)  D  (caught: a human will look)

A null that matches a null label is D: "honestly unknown" is the right answer.
Merchant ignores case, punctuation and spacing; anything beyond formatting must be listed by a
human in the label's "accept" (no fuzzy matching: it would pass a different outlet).
Line items are matched on (quantity, line_total); names are not scored (OCR names are messy).
"""

import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from spend_lens.checks import MONEY_FIELDS, NUMBER, _squash, parse_money
from spend_lens.store import ReceiptRecord

Cell = Literal["A1", "B", "D", "A2", "C", "miss"]
SILENT: set[Cell] = {"A2", "C", "miss"}
FIELDS = ("merchant", "date", "currency", *MONEY_FIELDS)


@dataclass(frozen=True)
class FieldScore:
    field: str
    expected: str | None
    got: str | None
    correct: bool
    cell: Cell


def _number(text: str | None) -> Decimal | None:
    token = NUMBER.search(text) if text else None
    return parse_money(token.group()) if token else None


def _words(text: str) -> str:
    """"MCDONALD'S  TAMAN(#328)" -> "mcdonald s taman 328": case, punctuation and spacing are formatting."""
    return " ".join(re.sub(r"[^\w]", " ", text.casefold()).split())


def _same(field: str, expected: str | None, got: str | None) -> bool:
    if expected is None or got is None:
        return expected is None and got is None
    if field in MONEY_FIELDS:
        return _number(expected) == _number(got)
    if field == "merchant":
        return _words(expected) == _words(got)
    return expected.strip().casefold() == got.strip().casefold()


def _accepted(label: dict, field: str) -> list[str | None]:
    """The label's value, plus any alternatives a human accepted as meaning the same ("accept")."""
    return [label["fields"][field], *label.get("accept", {}).get(field, [])]


def _wrong_cell(record: ReceiptRecord, got: str | None, evidence: str | None) -> Cell:
    if record.status == "needs_review":
        return "D"  # wrong, but a human will see this receipt
    if got is None:
        return "miss"  # said "not there", but it was
    if evidence and _squash(evidence) in _squash(record.raw_text):
        return "A2"  # real quote, wrong value
    return "C"  # made up


def score_receipt(label: dict, record: ReceiptRecord) -> list[FieldScore]:
    scores = []
    for name in FIELDS:
        expected = label["fields"][name]
        f = getattr(record.extraction, name)
        # Graded on what the ledger uses: the ISO code and the plain amounts derived from Claude's answer.
        if name == "currency":
            got = record.currency_final
        elif name in MONEY_FIELDS:
            got = record.amounts.get(name)
        else:
            got = f.value
        if any(_same(name, ok, got) for ok in _accepted(label, name)):
            cell: Cell = "D" if got is None else ("B" if f.issue else "A1")
            scores.append(FieldScore(name, expected, got, True, cell))
        else:
            scores.append(FieldScore(name, expected, got, False, _wrong_cell(record, got, f.evidence)))

    def key(quantity, line_total):
        return (_number(quantity), _number(line_total))

    # Graded on the plain line_totals the ledger sums, not Claude's raw strings.
    plain = record.line_totals if len(record.line_totals) == len(record.extraction.line_items) else []
    lines = [item.model_copy(update={"line_total": plain[i] if plain else None})
             for i, item in enumerate(record.extraction.line_items)]
    unmatched = list(lines)
    for i, item in enumerate(label["line_items"]):
        want = key(item["quantity"], item["line_total"])
        shown = f"{item['quantity']} x {item['line_total']}"
        match = next((p for p in unmatched if key(p.quantity, p.line_total) == want), None)
        if match:
            unmatched.remove(match)
            scores.append(FieldScore(f"line[{i}]", shown, shown, True, "A1"))
        else:
            scores.append(FieldScore(f"line[{i}]", shown, None, False, _wrong_cell(record, None, None)))
    for extra in unmatched:  # Claude listed a line the label doesn't have
        got = f"{extra.quantity} x {extra.line_total}"
        scores.append(FieldScore("line[extra]", None, got, False, _wrong_cell(record, got, extra.evidence)))
    return scores


@dataclass(frozen=True)
class Summary:
    fields: int
    correct: int
    cells: Counter

    @property
    def accuracy(self) -> float:
        return self.correct / self.fields if self.fields else 0.0

    @property
    def silent(self) -> int:
        return sum(self.cells[c] for c in SILENT)


def summarize(scores: list[FieldScore]) -> Summary:
    return Summary(len(scores), sum(s.correct for s in scores), Counter(s.cell for s in scores))
