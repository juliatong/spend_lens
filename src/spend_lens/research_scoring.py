"""Grade search against the week 2 answer sheets (labels hold quotes, never chunk ids)."""

from spend_lens.checks import _squash
from spend_lens.chunking import Chunk


def found(quote: str, chunks: list[Chunk]) -> bool:
    return any(_squash(quote) in _squash(c.text) for c in chunks)


def recall(quotes: list[str], chunks: list[Chunk]) -> float:
    """Found / needed. One quote: 1 or 0 (hit or miss). Two quotes, one found: 0.5."""
    return sum(found(q, chunks) for q in quotes) / len(quotes)
