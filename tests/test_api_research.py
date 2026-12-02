"""Tests for POST /research with FastAPI's TestClient: fake Claude, fake Voyage, in-memory index."""

import anthropic
import httpx2
import pytest
import voyageai
from fastapi.testclient import TestClient
from fakes import FakeClient, FakeVoyage

from spend_lens.answer import AnswerResult, Citation
from spend_lens.api import app, get_client, get_conn, get_router, get_voyage
from spend_lens.research import build_index
from spend_lens.route import RouteDecision
from spend_lens.store import connect

DOC = "# Card\n\n## Cashback\n\nCapped at S$25 per month.\n"
GOOD = AnswerResult(found=True, answer="S$25 a month",
                    citations=[Citation(source="card#0", quote="Capped at S$25 per month.")])
INVENTED = AnswerResult(found=True, answer="S$25", citations=[Citation(source="card#9", quote="Capped at S$25")])
DOCS = RouteDecision(False, "about the user's card", None, 0, 0)


@pytest.fixture
def api(tmp_path):
    (tmp_path / "card.md").write_text(DOC)
    conn = connect(":memory:")
    build_index(conn, tmp_path, client=FakeVoyage())
    state = {"claude": FakeClient(parsed=GOOD), "voyage": FakeVoyage()}
    app.dependency_overrides[get_conn] = lambda: conn
    app.dependency_overrides[get_client] = lambda: state["claude"]
    app.dependency_overrides[get_voyage] = lambda: state["voyage"]
    app.dependency_overrides[get_router] = lambda: (lambda q: DOCS)
    yield TestClient(app), state
    app.dependency_overrides.clear()


def test_answer_with_citation(api):
    client, _ = api
    r = client.post("/research", json={"question": "What's the cashback cap?"})
    assert r.status_code == 200
    assert r.json() == {"found": True, "answer": "S$25 a month",
                        "citations": [{"source": "card#0", "quote": "Capped at S$25 per month."}],
                        "withheld": False, "failed_checks": [], "needs_web": False,
                        "route_reason": "about the user's card", "search_method": "meaning", "search_fallback": None,
                        "source_urls": {}}


def test_unverified_answer_is_withheld_and_says_why(api):
    client, state = api
    state["claude"] = FakeClient(parsed=INVENTED)
    body = client.post("/research", json={"question": "Cap?"}).json()
    assert (body["found"], body["answer"], body["withheld"], body["failed_checks"]) == (
        False, None, True, ["source_was_retrieved"])


def test_voyage_down_is_not_an_error(api):
    client, state = api
    state["voyage"] = FakeVoyage(error=voyageai.error.RateLimitError("3 RPM"))
    body = client.post("/research", json={"question": "What's the cashback cap?"}).json()
    assert (body["found"], body["search_method"], body["search_fallback"]) == (True, "keyword", "RateLimitError")


@pytest.mark.parametrize("body", [{"question": ""}, {}, {"question": "x" * 501}])
def test_bad_question_is_422(api, body):
    client, _ = api
    assert client.post("/research", json=body).status_code == 422


def test_claude_failure_is_502(api):
    client, state = api
    state["claude"] = FakeClient(error=anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x")))
    r = client.post("/research", json={"question": "Cap?"})
    assert r.status_code == 502 and "APIConnectionError" in r.json()["detail"]


def test_index_not_built_is_not_found_not_a_crash():
    conn = connect(":memory:")
    from spend_lens.search import TABLES
    conn.executescript(TABLES)
    app.dependency_overrides[get_conn] = lambda: conn
    app.dependency_overrides[get_client] = lambda: FakeClient(parsed=GOOD)
    app.dependency_overrides[get_voyage] = lambda: FakeVoyage()
    app.dependency_overrides[get_router] = lambda: (lambda q: DOCS)
    try:
        body = TestClient(app).post("/research", json={"question": "Cap?"}).json()
    finally:
        app.dependency_overrides.clear()
    assert (body["found"], body["search_fallback"]) == (False, "index has no vectors")
