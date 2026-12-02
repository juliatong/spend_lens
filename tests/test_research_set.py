"""The week 2 answer sheets must agree with their own documents, and each trap must really be planted."""

import json
import re
from pathlib import Path

import pytest

from spend_lens.research_set import _distractors, generate, generate_heldout, generate_heldout2, words

SETS = {"tuned": generate(7), "heldout": generate_heldout(8), "heldout-2": generate_heldout2(9)}
DOCS, QUESTIONS = SETS["tuned"]
STOP = {"what", "does", "with", "your", "this", "that", "from", "each", "have", "much", "long", "many"}
CASES = [(name, docs, q) for name, (docs, questions) in SETS.items() for q in questions]


def corpus(docs):
    return "\n".join(d.markdown for d in docs)


def cases(trap=None, answerable=None):
    return [pytest.param(docs, q, id=f"{name}: {q.question}") for name, docs, q in CASES
            if (trap is None or q.trap == trap) and (answerable is None or q.answerable == answerable)]


def section_of(docs, quote: str) -> str:
    """The heading whose paragraphs contain the quote."""
    [found] = [h for d in docs for h, paras in d.sections if any(quote in p for p in paras)]
    return found


def test_same_seed_same_set():
    assert generate(7) == (DOCS, QUESTIONS)


def test_different_seed_different_facts():
    assert generate(8)[1] != QUESTIONS


def test_tuned_set_counts():
    assert len([q for q in QUESTIONS if q.answerable and not q.needs_web]) == 24
    assert len([q for q in QUESTIONS if q.needs_web]) == 3
    assert len([q for q in QUESTIONS if q.trap == "unanswerable"]) == 5
    assert len([q for q in QUESTIONS if q.trap == "split"]) == 2


def test_heldout_set_counts_and_new_wordings():
    questions = SETS["heldout"][1]
    assert len([q for q in questions if q.answerable and not q.needs_web]) == 10
    assert len([q for q in questions if q.trap == "unanswerable"]) == 3
    assert len([q for q in questions if q.needs_web]) == 2
    tuned = {q.question.casefold() for q in QUESTIONS}
    assert not [q.question for q in questions if q.question.casefold() in tuned]


def test_heldout2_counts_and_new_wordings():
    questions = SETS["heldout-2"][1]
    assert len([q for q in questions if q.answerable and not q.needs_web]) == 3
    assert len([q for q in questions if q.trap == "unanswerable"]) == 2
    assert len([q for q in questions if q.needs_web]) == 5
    seen = {q.question.casefold() for name in ("tuned", "heldout") for q in SETS[name][1]}
    assert not [q.question for q in questions if q.question.casefold() in seen]


@pytest.mark.parametrize("docs,q", cases(answerable=True))
def test_every_quote_is_in_the_documents_exactly_once(docs, q):
    for quote in q.answer_quotes:
        assert corpus(docs).count(quote) == 1, quote


@pytest.mark.parametrize("docs,q", cases("split"))
def test_split_quotes_come_from_different_sections(docs, q):
    assert len({section_of(docs, quote) for quote in q.answer_quotes}) == len(q.answer_quotes) >= 2


@pytest.mark.parametrize("docs,q", cases("unanswerable"))
def test_unanswerable_terms_appear_in_no_document(docs, q):
    assert q.answer is None and not q.answer_quotes and q.absent
    for term in q.absent:
        assert term.casefold() not in words(corpus(docs)), term


@pytest.mark.parametrize("docs,q", cases("synonym"))
def test_synonym_questions_share_no_real_word_with_their_quote(docs, q):
    asked = {w for w in words(q.question) if len(w) >= 4} - STOP
    for quote in q.answer_quotes:
        assert not asked & words(quote), asked & words(quote)


@pytest.mark.parametrize("docs,q", cases("lost_context"))
def test_lost_context_quote_never_names_its_topic(docs, q):
    for quote in q.answer_quotes:
        assert not words(section_of(docs, quote)) & words(quote)


@pytest.mark.parametrize("docs,q", cases("exact_code"))
def test_exact_code_has_a_lookalike_code_in_the_documents(docs, q):
    [code] = re.findall(r"[A-Z]+-\d{3}", q.question)
    prefix = code.split("-")[0]
    assert code in corpus(docs) and set(re.findall(rf"{prefix}-\d{{3}}", corpus(docs))) - {code}


@pytest.mark.parametrize("docs,q", cases("number_lookalike"))
def test_number_lookalike_has_its_tenth_in_the_documents(docs, q):
    [amount] = re.findall(r"S\$(\d+)", q.answer)
    assert f"S${int(amount) // 10} " in corpus(docs)


@pytest.mark.parametrize("doc", _distractors(), ids=lambda d: d.doc_id)
def test_distractors_share_words_with_the_questions(doc):
    """A distractor that shares no words would be skipped by any search: it must actually tempt."""
    asked = {w for q in QUESTIONS for w in words(q.question) if len(w) >= 4} - STOP
    assert len(asked & words(doc.markdown)) >= 3


FOLDERS = {"evals/research": lambda: generate(7), "evals/research-heldout": lambda: generate_heldout(8),
           "evals/research-heldout-2": lambda: generate_heldout2(9)}


@pytest.mark.parametrize("folder", FOLDERS)
def test_files_on_disk_match_their_generator(folder):
    """If the generator ever rolls the dice differently, reviewed labels would silently go stale."""
    docs, questions = FOLDERS[folder]()
    root = Path(folder)
    for doc in docs:
        assert (root / "docs" / f"{doc.doc_id}.md").read_text() == doc.markdown
    for i, q in enumerate(questions):
        label = json.loads((root / "questions" / f"{i:04}.json").read_text())
        assert (label["question"], label["answer"], label["answer_quotes"]) == (q.question, q.answer, q.answer_quotes)
