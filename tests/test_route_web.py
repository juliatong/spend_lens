"""Routing (docs vs web) and Exa web search, with fake clients: no network, no cost."""

import sqlite3

import pytest
import requests
from fakes import FakeClient, FakeExa, FakeVoyage, page

from spend_lens.answer import AnswerResult, Citation
from spend_lens.research import build_index, research
from spend_lens.research_scoring import grade
from spend_lens.route import Route, RouteDecision, RouteFailed, route
from spend_lens.web import NUM_RESULTS, OBJECTIVE, to_chunks, web_search

GST = page("https://www.iras.gov.sg/gst", "GST rate | IRAS", ["The GST rate is 9% from 1 Jan 2024."], "2026-01-05T00:00:00Z")
NO_TEXT = page("https://example.com/empty", "Empty", [])
WEB_ANSWER = AnswerResult(found=True, answer="9%", citations=[Citation(source="web#1", quote="The GST rate is 9%")])
WEB = RouteDecision(True, "a public tax rate", "claude-haiku-5-5", 10, 5)
DOCS = RouteDecision(False, "about the user's card", "claude-haiku-5-5", 10, 5)
WEB_LABEL = {"answerable": True, "needs_web": True, "answer": "9%", "answer_quotes": []}


# --- route.py ---

def test_router_reads_the_decision_and_uses_the_small_model():
    fake = FakeClient(parsed=Route(needs_web=True, reason="a public tax rate"))
    decision = route("What is Singapore's GST rate?", client=fake)
    assert (decision.needs_web, decision.reason) == (True, "a public tax rate")
    assert (fake.sent["model"], decision.version) == ("claude-haiku-5-5", "router-v2")
    assert fake.sent["messages"][0]["content"] == "<question>What is Singapore's GST rate?</question>"


def test_unusable_router_reply_is_route_failed():
    with pytest.raises(RouteFailed):
        route("x", client=FakeClient(parsed=Route(needs_web=True, reason="r"), stop_reason="max_tokens"))


# --- web.py ---

def test_request_is_highlights_objective_and_five_results():
    fake = FakeExa([GST])
    web_search("GST rate?", client=fake)
    assert fake.calls == [("GST rate?", {"contents": {"highlights": True}, "num_results": NUM_RESULTS,
                                         "objective": OBJECTIVE})]


def test_pages_become_numbered_passages_with_their_url():
    [c] = to_chunks([NO_TEXT, GST])  # a page with no highlights has nothing to cite
    assert (c.id, c.doc_id) == ("web#1", "https://www.iras.gov.sg/gst")
    assert c.text == "GST rate | IRAS\nPublished 2026-01-05\nThe GST rate is 9% from 1 Jan 2024."


@pytest.mark.parametrize("error", [ValueError("Request failed with status code 401"),
                                   requests.ConnectionError("down")])
def test_exa_failure_degrades_and_says_why(error):
    found = web_search("GST rate?", client=FakeExa(error=error))
    assert (found.chunks, found.method, found.fallback) == ([], "web", type(error).__name__)


def test_recordings_replay_the_same_pages_without_calling_exa():
    recordings, fake = sqlite3.connect(":memory:"), FakeExa([GST])
    first = web_search("GST rate?", client=fake, recordings=recordings)
    again = web_search("GST rate?", client=fake, recordings=recordings)
    assert len(fake.calls) == 1 and again.chunks == first.chunks
    assert (first.method, again.method) == ("web", "web-replay")


# --- research.py with routing ---

@pytest.fixture
def conn(tmp_path):
    (tmp_path / "card.md").write_text("# Card\n\n## Cashback\n\nCapped at S$25 per month.\n")
    db = sqlite3.connect(":memory:")
    build_index(db, tmp_path, client=FakeVoyage())
    return db


def test_web_question_reads_web_pages_and_keeps_their_urls(conn):
    exa = FakeExa([GST])
    result = research("GST rate?", conn=conn, client=FakeClient(parsed=WEB_ANSWER), voyage=FakeVoyage(),
                      exa=exa, router=lambda q: WEB)
    assert (result.found, result.needs_web, result.search_method) == (True, True, "web")
    assert result.source_urls == {"web#1": "https://www.iras.gov.sg/gst"}
    assert (result.route_input_tokens, result.route_output_tokens) == (10, 5)


def test_docs_question_never_touches_the_web(conn):
    exa = FakeExa([GST])
    research("My cashback cap?", conn=conn, client=FakeClient(parsed=WEB_ANSWER), voyage=FakeVoyage(),
             exa=exa, router=lambda q: DOCS)
    assert exa.calls == []


def test_router_failure_goes_to_the_documents_never_the_web(conn):
    exa = FakeExa([GST])
    claude = FakeClient(parsed=[None, WEB_ANSWER])  # first call (the router) gets no parsed reply
    result = research("GST rate?", conn=conn, client=claude, voyage=FakeVoyage(), exa=exa)
    assert (result.needs_web, exa.calls) == (False, [])
    assert result.route_reason.startswith("router failed (RouteFailed)")


def test_web_down_is_not_found_and_says_why(conn):
    claude = FakeClient(parsed=WEB_ANSWER)
    result = research("GST rate?", conn=conn, client=claude, voyage=FakeVoyage(),
                      exa=FakeExa(error=ValueError("status 500")), router=lambda q: WEB)
    assert (result.found, result.search_fallback, claude.calls) == (False, "ValueError", [])


# --- grading live questions ---

def test_live_answer_from_the_web_with_the_right_number_is_a1(conn):
    result = research("GST rate?", conn=conn, client=FakeClient(parsed=WEB_ANSWER), voyage=FakeVoyage(),
                      exa=FakeExa([GST]), router=lambda q: WEB)
    assert grade(WEB_LABEL, result, {}).cell == "A1"
    assert grade(WEB_LABEL | {"answer": "8%"}, result, {}).cell == "A2"
    assert grade(WEB_LABEL | {"answer": None}, result, {}).cell == "A1"  # a live figure: any cited web answer
