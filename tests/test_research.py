"""/research end to end with fake Claude and fake Voyage: no network, no cost."""

import sqlite3

import anthropic
import httpx2
import pytest
import voyageai
from fakes import FakeClient, FakeVoyage

from spend_lens.answer import ANSWERERS, Answer, AnswerFailed, AnswerResult, Citation, answer_structured, build_message
from spend_lens.chunking import Chunk
from spend_lens.citations import run_citation_checks
from spend_lens.research import RETRY_NOTE, build_index, research
from spend_lens.route import RouteDecision

DOC = "# Card\n\n## Cashback\n\nCapped at S$25 per month.\n\n## Fees\n\nAnnual fee of S$150.\n"
CAP = "Capped at S$25 per month."
GOOD = AnswerResult(found=True, answer="S$25 a month", citations=[Citation(source="card#0", quote=CAP)])
INVENTED = AnswerResult(found=True, answer="S$25 a month", citations=[Citation(source="card#9", quote=CAP)])
NOT_FOUND = AnswerResult(found=False, answer=None, citations=[])


def docs_route(question):
    """Tests not about routing pin it to the documents."""
    return RouteDecision(False, "test: documents", None, 0, 0)


@pytest.fixture
def conn(tmp_path):
    (tmp_path / "card.md").write_text(DOC)
    db = sqlite3.connect(":memory:")
    build_index(db, tmp_path, client=FakeVoyage())
    return db


def ask(conn, parsed, voyage=None):
    claude = FakeClient(parsed=parsed)
    return research("What's the cashback cap?", conn=conn, client=claude, voyage=voyage or FakeVoyage(),
                      router=docs_route), claude


# --- answer.py: the Claude adapter ---

def test_message_lists_passages_by_id_then_the_question():
    message = build_message("Cap?", [Chunk("card#0", "card", "Cashback", CAP)], retry_note="Try again.")
    assert message == f'<passage id="card#0">\n{CAP}\n</passage>\n<question>Cap?</question>\n\nTry again.'


def test_structured_answer_maps_reply_and_provenance():
    reply = answer_structured("Cap?", [], client=FakeClient(parsed=GOOD))
    assert (reply.found, reply.answer, reply.citations) == (True, "S$25 a month", GOOD.citations)
    assert (reply.answerer, reply.prompt_version, reply.request_id) == ("structured", "research-v4", "req_test")


def test_refusal_is_answer_failed():
    with pytest.raises(AnswerFailed):
        answer_structured("Cap?", [], client=FakeClient(parsed=GOOD, stop_reason="refusal"))


def test_structured_is_the_default_answerer(monkeypatch):
    monkeypatch.delenv("SPENDLENS_ANSWERER", raising=False)
    from spend_lens import config
    assert config.answerer() in ANSWERERS


# --- citations.py: the checks ---

CHUNKS = [Chunk("card#0", "card", "Cashback", "Card › Cashback\nCapped at S$25 per month.")]


def failed(found, answer, citations):
    reply = Answer(found, answer, citations, "structured", "m", "v", 0, 0, None)
    return [c.name for c in run_citation_checks(reply, CHUNKS) if not c.passed]


def test_good_answer_passes_every_check():
    assert failed(True, "S$25 a month", [Citation(source="card#0", quote="Capped at  S$25")]) == []


def test_invented_source_and_invented_quote_are_caught():
    assert failed(True, "S$25", [Citation(source="card#9", quote="Capped at S$25")]) == ["source_was_retrieved"]
    assert failed(True, "S$25", [Citation(source="card#0", quote="Limit S$25")]) == ["quote_in_source"]


def test_found_needs_a_citation_and_not_found_needs_silence():
    assert failed(True, "S$25", []) == ["found_has_citations", "numbers_are_quoted"]
    assert failed(False, "S$25", []) == ["found_has_citations"]
    assert failed(False, None, []) == []


def test_a_number_nobody_quoted_is_caught():
    assert failed(True, "S$30 a month", [Citation(source="card#0", quote="Capped at S$25")]) == ["numbers_are_quoted"]


W_CHUNKS = [Chunk("w#0", "w", "", "BW-700: 24 months. Extended by 6 months if you register.")]
W_QUOTES = [Citation(source="w#0", quote="BW-700: 24 months"), Citation(source="w#0", quote="Extended by 6 months")]


def failed_w(answer):
    reply = Answer(True, answer, W_QUOTES, "structured", "m", "v", 0, 0, None)
    return [c.name for c in run_citation_checks(reply, W_CHUNKS) if not c.passed]


def test_a_sum_of_two_quoted_numbers_passes():
    assert failed_w("30 months for the BW-700") == []  # 24 + 6: decided, sums are allowed


def test_a_number_that_is_no_sum_still_fails():
    assert failed_w("36 months for the BW-700") == ["numbers_are_quoted"]
    assert failed_w("48 months for the BW-700") == ["numbers_are_quoted"]  # 24 + 24: a number plus itself is no sum


# --- research.py: the pipeline ---

def test_good_answer_comes_back_in_one_attempt(conn):
    result, claude = ask(conn, GOOD)
    assert (result.found, result.answer, result.withheld, result.attempts) == (True, "S$25 a month", False, 1)
    assert result.passages == ["card#0", "card#1"] and result.search_method == "meaning"
    assert len(claude.calls) == 1


def test_failed_check_gets_one_neutral_retry_and_the_better_answer_is_kept(conn):
    result, claude = ask(conn, [INVENTED, GOOD])
    assert (result.found, result.citations, result.attempts) == (True, GOOD.citations, 2)
    assert claude.calls[1]["messages"][0]["content"].endswith(RETRY_NOTE)
    assert (result.input_tokens, result.output_tokens) == (2400, 600)  # both calls are paid for


def test_failing_twice_is_withheld_as_not_found(conn):
    result, _ = ask(conn, [INVENTED, INVENTED])
    assert (result.found, result.answer, result.citations, result.withheld) == (False, None, [], True)
    assert [c.name for c in result.checks if not c.passed] == ["source_was_retrieved"]


def test_retry_that_errors_keeps_the_first_reply_and_withholds(conn):
    claude = FakeClient(parsed=INVENTED, error=[None, anthropic.APIConnectionError(
        request=httpx2.Request("POST", "https://api.anthropic.com"))])
    result = research("Cap?", conn=conn, client=claude, voyage=FakeVoyage(), router=docs_route)
    assert (result.withheld, result.attempts) == (True, 2)


def test_honest_not_found_is_not_withheld(conn):
    result, _ = ask(conn, NOT_FOUND)
    assert (result.found, result.withheld) == (False, False)


def test_nothing_retrieved_means_no_claude_call(tmp_path):
    db = sqlite3.connect(":memory:")
    build_index(db, tmp_path, client=FakeVoyage())  # empty folder
    result, claude = ask(db, GOOD)
    assert (result.found, result.attempts, claude.calls) == (False, 0, [])


def test_voyage_down_still_answers_and_says_so(conn):
    result, _ = ask(conn, GOOD, voyage=FakeVoyage(error=voyageai.error.ServiceUnavailableError("down")))
    assert (result.found, result.search_method, result.search_fallback) == (True, "keyword", "ServiceUnavailableError")


# --- saved results and grading (S4c) ---

from spend_lens.research import load_result, save_result  # noqa: E402
from spend_lens.research_scoring import grade  # noqa: E402

TEXT = {"card#0": "Card › Cashback\nCapped at S$25 per month.", "card#1": "Card › Fees\nAnnual fee of S$150."}
LABEL = {"answerable": True, "answer": "S$25", "answer_quotes": ["Capped at S$25 per month."]}
UNANSWERABLE = {"answerable": False, "answer": None, "answer_quotes": []}


def test_saved_result_comes_back_identical(conn):
    result, _ = ask(conn, [INVENTED, GOOD])
    save_result(conn, result)
    assert load_result(conn, result.question) == result
    assert load_result(conn, "never asked") is None


def test_grade_right_answer_is_a1(conn):
    result, _ = ask(conn, GOOD)
    g = grade(LABEL, result, TEXT)
    assert (g.cell, g.retrieved, g.cited) == ("A1", 1.0, 1.0)


def test_grade_wrong_number_is_silent_a2(conn):
    wrong = AnswerResult(found=True, answer="S$150", citations=[Citation(source="card#1", quote="Annual fee of S$150.")])
    result, _ = ask(conn, wrong)
    assert grade(LABEL, result, TEXT).cell == "A2"


def test_grade_not_found_is_miss_and_answering_the_unanswerable_is_c(conn):
    assert grade(LABEL, ask(conn, NOT_FOUND)[0], TEXT).cell == "miss"
    assert grade(UNANSWERABLE, ask(conn, GOOD)[0], TEXT).cell == "C"
    assert grade(UNANSWERABLE, ask(conn, NOT_FOUND)[0], TEXT).cell == "A1"


def test_grade_checks_yes_no_polarity(conn):
    yes = AnswerResult(found=True, answer="Yes, capped at S$25",
                       citations=[Citation(source="card#0", quote="Capped at S$25 per month.")])
    result, _ = ask(conn, yes)
    assert grade(LABEL | {"answer": "No"}, result, TEXT).cell == "A2"
    assert grade(LABEL | {"answer": "Yes"}, result, TEXT).cell == "A1"


def test_grade_takes_a_human_accepted_alternative(conn):
    only_if = AnswerResult(found=True, answer="Only if capped at S$25",
                           citations=[Citation(source="card#0", quote="Capped at S$25 per month.")])
    result, _ = ask(conn, only_if)
    assert grade(LABEL | {"answer": "Yes, S$25"}, result, TEXT).cell == "A2"
    assert grade(LABEL | {"answer": "Yes, S$25", "accept": ["Only if S$25"]}, result, TEXT).cell == "A1"


def test_a_sum_of_two_equal_quoted_numbers_passes():
    """6-month warranty + 6-month extension = 12: equal values from two quotes still add up."""
    chunks = [Chunk("w#0", "w", "", "BW-800: 6 months. Extended by 6 months if you register.")]
    quotes = [Citation(source="w#0", quote="BW-800: 6 months"), Citation(source="w#0", quote="Extended by 6 months")]
    reply = Answer(True, "12 months", quotes, "structured", "m", "v", 0, 0, None)
    assert [c.name for c in run_citation_checks(reply, chunks) if not c.passed] == []


FX = [Chunk("web#1", "https://x", "", "1.00 SGD = 3.2183 MYR. Gold 3,624.09 USD.")]


@pytest.mark.parametrize("answer,ok", [
    ("About 3.22 ringgit", True),      # a rate (4 decimals) rounded to 2. (Not to 3: parse_money reads "3.218"
                                       # as 3218, a thousands dot, as on Indonesian receipts.)
    ("About 3.2 ringgit", False),      # 1 decimal hides too much
    ("About 3.23 ringgit", False),     # not a rounding of anything quoted
    ("About 3.21 ringgit", False),     # rounds the wrong way
    ("Gold is about 3,624 dollars", False),  # money (2 decimals) must be quoted exactly
])
def test_a_rounded_quoted_number_passes(answer, ok):
    reply = Answer(True, answer, [Citation(source="web#1", quote="1.00 SGD = 3.2183 MYR. Gold 3,624.09 USD.")],
                   "structured", "m", "v", 0, 0, None)
    failed = [c.name for c in run_citation_checks(reply, FX) if not c.passed]
    assert (failed == []) is ok, failed


def test_rounding_never_goes_from_a_whole_number_to_another():
    chunks = [Chunk("c#0", "c", "", "Capped at S$25 per month.")]
    reply = Answer(True, "S$30", [Citation(source="c#0", quote="Capped at S$25")], "structured", "m", "v", 0, 0, None)
    assert [c.name for c in run_citation_checks(reply, chunks) if not c.passed] == ["numbers_are_quoted"]


def test_a_fee_is_never_rounded():
    chunks = [Chunk("c#0", "c", "", "A 3.25% foreign transaction fee applies.")]
    reply = Answer(True, "About 3%", [Citation(source="c#0", quote="A 3.25% foreign transaction fee")],
                   "structured", "m", "v", 0, 0, None)
    assert [c.name for c in run_citation_checks(reply, chunks) if not c.passed] == ["numbers_are_quoted"]
