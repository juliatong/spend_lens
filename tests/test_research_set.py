"""The week 2 answer sheets must agree with their own documents, and each trap must really be planted."""

import json
import re
from pathlib import Path

import pytest

from spend_lens.research_set import _distractors, generate, words

SEEDS = (7,)  # 7: tuned set
DOCS, QUESTIONS = generate(7)
CORPUS = "\n".join(d.markdown for d in DOCS)
ANSWERABLE = [q for q in QUESTIONS if q.answerable]
STOP = {"what", "does", "with", "your", "this", "that", "from", "each", "have", "much", "long", "many"}


def name(q):
    return q.question


def section_of(quote: str) -> str:
    """The heading whose paragraphs contain the quote."""
    [found] = [h for d in DOCS for h, paras in d.sections if any(quote in p for p in paras)]
    return found


def test_same_seed_same_set():
    assert generate(7) == (DOCS, QUESTIONS)


def test_different_seed_different_facts():
    assert generate(8)[1] != QUESTIONS


def test_twenty_four_answerable_five_unanswerable_two_split():
    assert len([q for q in ANSWERABLE if not q.needs_web]) == 24
    assert len([q for q in QUESTIONS if q.needs_web]) == 3
    assert len([q for q in QUESTIONS if q.trap == "unanswerable"]) == 5
    assert len([q for q in QUESTIONS if q.trap == "split"]) == 2


@pytest.mark.parametrize("q", ANSWERABLE, ids=name)
def test_every_quote_is_in_the_documents_exactly_once(q):
    for quote in q.answer_quotes:
        assert CORPUS.count(quote) == 1, quote


@pytest.mark.parametrize("q", [q for q in QUESTIONS if q.trap == "split"], ids=name)
def test_split_quotes_come_from_different_sections(q):
    assert len({section_of(quote) for quote in q.answer_quotes}) == len(q.answer_quotes) >= 2


@pytest.mark.parametrize("q", [q for q in QUESTIONS if q.trap == "unanswerable"], ids=name)
def test_unanswerable_terms_appear_in_no_document(q):
    assert q.answer is None and not q.answer_quotes and q.absent
    for term in q.absent:
        assert term.casefold() not in words(CORPUS), term


@pytest.mark.parametrize("q", [q for q in QUESTIONS if q.trap == "synonym"], ids=name)
def test_synonym_questions_share_no_real_word_with_their_quote(q):
    asked = {w for w in words(q.question) if len(w) >= 4} - STOP
    for quote in q.answer_quotes:
        assert not asked & words(quote), asked & words(quote)


@pytest.mark.parametrize("q", [q for q in QUESTIONS if q.trap == "lost_context"], ids=name)
def test_lost_context_quote_never_names_its_topic(q):
    for quote in q.answer_quotes:
        assert not words(section_of(quote)) & words(quote)


@pytest.mark.parametrize("q", [q for q in QUESTIONS if q.trap == "exact_code"], ids=name)
def test_exact_code_has_a_lookalike_code_in_the_documents(q):
    [code] = re.findall(r"[A-Z]+-\d{3}", q.question)
    prefix = code.split("-")[0]
    assert code in CORPUS and set(re.findall(rf"{prefix}-\d{{3}}", CORPUS)) - {code}


@pytest.mark.parametrize("q", [q for q in QUESTIONS if q.trap == "number_lookalike"], ids=name)
def test_number_lookalike_has_its_tenth_in_the_documents(q):
    [amount] = re.findall(r"S\$(\d+)", q.answer)
    assert f"S${int(amount) // 10} " in CORPUS


@pytest.mark.parametrize("doc", _distractors(), ids=lambda d: d.doc_id)
def test_distractors_share_words_with_the_questions(doc):
    """A distractor that shares no words would be skipped by any search: it must actually tempt."""
    asked = {w for q in QUESTIONS for w in words(q.question) if len(w) >= 4} - STOP
    assert len(asked & words(doc.markdown)) >= 3


FOLDERS = {7: "evals/research"}


@pytest.mark.parametrize("seed", FOLDERS)
def test_files_on_disk_match_their_generator(seed):
    """If the generator ever rolls the dice differently, reviewed labels would silently go stale."""
    docs, questions = generate(seed)
    root = Path(FOLDERS[seed])
    for doc in docs:
        assert (root / "docs" / f"{doc.doc_id}.md").read_text() == doc.markdown
    for i, q in enumerate(questions):
        label = json.loads((root / "questions" / f"{i:04}.json").read_text())
        assert (label["question"], label["answer"], label["answer_quotes"]) == (q.question, q.answer, q.answer_quotes)
