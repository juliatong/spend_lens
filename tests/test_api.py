"""Tests for POST /ingest with FastAPI's TestClient: fake Claude, in-memory database."""

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient

from fakes import SMS, FakeClient
from spend_lens.api import app, get_client, get_conn
from spend_lens.store import connect


@pytest.fixture
def api():
    """Swap the real dependencies for test ones, the FastAPI way."""
    conn = connect(":memory:")
    fake = FakeClient()
    app.dependency_overrides[get_conn] = lambda: conn
    app.dependency_overrides[get_client] = lambda: fake
    yield TestClient(app), fake
    app.dependency_overrides.clear()


def test_new_receipt_is_201(api):
    client, _ = api
    r = client.post("/ingest", json={"source": "sms", "text": SMS})
    assert r.status_code == 201
    body = r.json()
    assert body["created"] is True and body["status"] == "ok"
    assert body["extraction"]["total"]["value"] == "6.50"


def test_same_receipt_again_is_200_with_same_id(api):
    client, fake = api
    first = client.post("/ingest", json={"source": "sms", "text": SMS}).json()
    r = client.post("/ingest", json={"source": "sms", "text": SMS})
    assert r.status_code == 200
    assert r.json()["id"] == first["id"] and r.json()["created"] is False
    assert len(fake.calls) == 1


@pytest.mark.parametrize("body", [
    {"source": "sms", "text": ""},             # empty text
    {"source": "fax", "text": SMS},            # unknown source
    {"text": SMS},                             # source missing
])
def test_malformed_request_is_422(api, body):
    client, _ = api
    assert client.post("/ingest", json=body).status_code == 422


def test_unusable_model_reply_is_502(api):
    client, _ = api
    app.dependency_overrides[get_client] = lambda: FakeClient(stop_reason="refusal")
    r = client.post("/ingest", json={"source": "sms", "text": SMS})
    assert r.status_code == 502
    assert "refusal" in r.json()["detail"]


def test_received_at_reaches_claude(api):
    client, fake = api
    r = client.post("/ingest", json={"source": "sms", "text": SMS, "received_at": "2026-11-28T09:00:00Z"})
    assert r.status_code == 201
    assert "<received>2026-11-28</received>" in fake.sent["messages"][0]["content"]


def test_bad_received_at_is_422(api):
    client, _ = api
    assert client.post("/ingest", json={"source": "sms", "text": SMS, "received_at": "yesterday"}).status_code == 422


# --- provider failures: 502, not 500, and nothing saved -------------------------

REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


@pytest.mark.parametrize("error", [
    anthropic.APIConnectionError(request=REQUEST),                       # network down
    anthropic.RateLimitError("slow down", response=httpx2.Response(429, request=REQUEST), body=None),
    anthropic.InternalServerError("overloaded", response=httpx2.Response(529, request=REQUEST), body=None),
], ids=["connection", "rate_limit", "overloaded"])
def test_provider_failure_is_502_and_saves_nothing(api, error):
    client, _ = api
    app.dependency_overrides[get_client] = lambda: FakeClient(error=error)
    r = client.post("/ingest", json={"source": "sms", "text": SMS})
    assert r.status_code == 502
    assert type(error).__name__ in r.json()["detail"]
    assert client.post("/ingest", json={"source": "sms", "text": SMS}).status_code == 502  # still not saved


def test_bad_api_key_says_so(api):
    client, _ = api
    expired = anthropic.AuthenticationError("invalid x-api-key", response=httpx2.Response(401, request=REQUEST), body=None)
    app.dependency_overrides[get_client] = lambda: FakeClient(error=expired)
    r = client.post("/ingest", json={"source": "sms", "text": SMS})
    assert r.status_code == 502 and "ANTHROPIC_API_KEY" in r.json()["detail"]
