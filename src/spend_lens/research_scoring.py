"""Grade /research against the week 2 answer sheets (labels hold quotes, never chunk ids).

Search: recall (found / needed). Answers: the week 2 grid.
    answerable    right answer, cites the right passage  A1
    answerable    "not found" (or withheld)              miss  (safe, but unhelpful)
    answerable    an answer that is wrong                A2    (silent: looks verified)
    unanswerable  "not found"                            A1
    unanswerable  any answer                             C     (worst: confident and made up)
"""

import re
from dataclasses import dataclass

from spend_lens.checks import _squash
from spend_lens.chunking import Chunk
from spend_lens.citations import _numbers


def found(quote: str, chunks: list[Chunk]) -> bool:
    return any(_squash(quote) in _squash(c.text) for c in chunks)


def recall(quotes: list[str], chunks: list[Chunk]) -> float:
    """Found / needed. One quote: 1 or 0 (hit or miss). Two quotes, one found: 0.5."""
    return sum(found(q, chunks) for q in quotes) / len(quotes)


SILENT = {"A2", "C"}


@dataclass(frozen=True)
class Grade:
    cell: str
    retrieved: float | None  # search: share of the label's quotes in the passages Claude got (None: unanswerable)
    cited: float | None  # share of the label's quotes inside a passage Claude cited
    numbers_ok: bool  # every number in the label's answer is in Claude's answer
    polarity_ok: bool  # a yes/no label: Claude's answer starts the same way


def _polarity(text: str) -> str | None:
    first = re.match(r"\W*(\w+)", text.casefold())
    return first.group(1) if first and first.group(1) in ("yes", "no") else None


def grade(label: dict, result, chunk_text: dict[str, str]) -> Grade:
    """result: a ResearchResult. chunk_text: chunk id -> text, from the index the run used."""
    if not label["answerable"]:
        return Grade("C" if result.found else "A1", None, None, True, True)
    if label.get("needs_web"):  # live fact: no fixed quote. Right = sent to the web, cites a web page, numbers match
        if not result.found:
            return Grade("miss", None, None, False, False)
        numbers_ok = label["answer"] is None or _numbers(label["answer"]) <= _numbers(result.answer or "")
        web_cited = any(c.source.startswith("web#") for c in result.citations)
        right = result.needs_web and web_cited and numbers_ok
        return Grade("A1" if right else "A2", None, None, numbers_ok, True)
    quotes = label["answer_quotes"]
    given = [Chunk(i, "", "", chunk_text.get(i, "")) for i in result.passages]
    cited = [Chunk(c.source, "", "", chunk_text.get(c.source, "")) for c in result.citations]
    if not result.found:
        return Grade("miss", recall(quotes, given), 0.0, False, False)
    answer = result.answer or ""
    # The label's answer, or an alternative a human accepted as meaning the same ("accept"): no fuzzy rules.
    allowed = [label["answer"], *label.get("accept", [])]
    numbers_ok = any(_numbers(a) <= _numbers(answer) for a in allowed)
    polarity_ok = any(_polarity(a) is None or _polarity(answer) == _polarity(a) for a in allowed)
    share = recall(quotes, cited)
    right = numbers_ok and polarity_ok and share > 0
    return Grade("A1" if right else "A2", recall(quotes, given), share, numbers_ok, polarity_ok)
