import pytest

from spend_lens.checks import _squash
from spend_lens.chunking import STRATEGIES, chunk
from spend_lens.research_set import generate

DOC = """# Harbour Card

## Cashback

Earn 5% cashback
on food delivery.

Capped at S$25 per month.

## Exclusions

No cashback on refunds.
"""


def texts(strategy):
    return [c.text for c in chunk("card", DOC, strategy)]


def test_paragraph_is_bare():
    assert texts("paragraph") == ["Earn 5% cashback on food delivery.", "Capped at S$25 per month.",
                                  "No cashback on refunds."]


def test_paragraph_prefix_carries_title_and_heading():
    assert texts("paragraph_prefix")[1] == "Harbour Card › Cashback\nCapped at S$25 per month."


def test_section_prefix_keeps_a_section_together():
    assert texts("section_prefix") == [
        "Harbour Card › Cashback\nEarn 5% cashback on food delivery.\nCapped at S$25 per month.",
        "Harbour Card › Exclusions\nNo cashback on refunds.",
    ]


def test_ids_and_headings():
    chunks = chunk("card", DOC, "paragraph")
    assert [c.id for c in chunks] == ["card#0", "card#1", "card#2"]
    assert [c.heading for c in chunks] == ["Cashback", "Cashback", "Exclusions"]


def test_unknown_strategy_is_refused():
    with pytest.raises(ValueError):
        chunk("card", DOC, "sentence")


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_no_paragraph_is_lost(strategy):
    for doc in generate(7)[0]:
        joined = _squash(" ".join(c.text for c in chunk(doc.doc_id, doc.markdown, strategy)))
        for _, paragraphs in doc.sections:
            for p in paragraphs:
                assert _squash(p) in joined
