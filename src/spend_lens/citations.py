"""The deterministic shell around Claude's answer: every citation must be real (week 2, S4).

These prove each quote exists in a passage we gave Claude. They cannot prove a quote supports the
answer; numbers_are_quoted narrows that gap for the facts that matter most (fees, caps, months).
"""

from decimal import ROUND_HALF_UP, Decimal

from spend_lens.answer import Answer
from spend_lens.checks import NUMBER, CheckResult, _result, _skip, _squash, parse_money
from spend_lens.chunking import Chunk


def source_was_retrieved(answer: Answer, chunks: list[Chunk]) -> CheckResult:
    given = {c.id for c in chunks}
    return _result("source_was_retrieved",
                   [f"{c.source!r} was not given to Claude" for c in answer.citations if c.source not in given])


def quote_in_source(answer: Answer, chunks: list[Chunk]) -> CheckResult:
    text = {c.id: _squash(c.text) for c in chunks}
    return _result("quote_in_source", [f"{c.quote!r} is not in {c.source}" for c in answer.citations
                                       if c.source in text and _squash(c.quote) not in text[c.source]])


def found_has_citations(answer: Answer, chunks: list[Chunk]) -> CheckResult:
    problems = []
    if answer.found and not answer.citations:
        problems.append("found, but nothing cited")
    if answer.found and not (answer.answer or "").strip():
        problems.append("found, but no answer given")
    if not answer.found and (answer.answer or answer.citations):
        problems.append("not found, but an answer or citation was given")
    return _result("found_has_citations", problems)


def _numbers(text: str) -> set[Decimal]:
    return {value for token in NUMBER.findall(text) if (value := parse_money(token)) is not None}


def _rounded_from(n: Decimal, quoted: Decimal) -> bool:
    """True if n is a high-precision quoted figure (a rate, 3+ decimals) rounded to 2+ decimals: 3.2183 -> 3.22.

    Never money or fees: a quoted 3.25% fee must not pass as "3%", nor S$3,624.09 as "S$3,624".
    """
    places, quoted_places = n.as_tuple().exponent, quoted.as_tuple().exponent
    if not isinstance(places, int) or not isinstance(quoted_places, int) or places > -2 or quoted_places > -3:
        return False
    return quoted_places < places and quoted.quantize(Decimal(1).scaleb(places), rounding=ROUND_HALF_UP) == n


def numbers_are_quoted(answer: Answer, chunks: list[Chunk]) -> CheckResult:
    """Every number in the answer appears in a cited quote ('S$25' needs '25'), is a quoted rate rounded
    (3.2183 -> 3.22), or is the sum of two quoted numbers: 24 months + 6 months extension = 30
    months is right, though no passage says 30."""
    if not answer.found:
        return _skip("numbers_are_quoted", "not found")
    quoted = set().union(*(_numbers(c.quote) for c in answer.citations))
    each = [n for c in answer.citations for n in _numbers(c.quote)]  # one entry per quote it appears in
    sums = {a + b for i, a in enumerate(each) for b in each[i + 1:]}  # two quoted numbers, equal values allowed
    missing = sorted(n for n in _numbers(answer.answer or "") - quoted - sums
                     if not any(_rounded_from(n, q) for q in quoted))
    return _result("numbers_are_quoted", [f"{n} is in the answer but in no cited quote" for n in missing])


CITATION_CHECKS = (source_was_retrieved, quote_in_source, found_has_citations, numbers_are_quoted)


def run_citation_checks(answer: Answer, chunks: list[Chunk]) -> list[CheckResult]:
    return [check(answer, chunks) for check in CITATION_CHECKS]
