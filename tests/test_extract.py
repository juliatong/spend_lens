"""Tests for extract() with a fake client: no network, no API key, no cost."""

from datetime import date
from types import SimpleNamespace

import pytest

from spend_lens.extract import PROMPT_VERSION, ExtractionFailed, build_user_message, extract
from spend_lens.schema import ExtractionResult

MISSING = {"value": None, "evidence": None, "issue": "not_present"}
FIELDS = ["merchant", "date", "currency", "total", "subtotal", "tax",
          "service_charge", "tip", "discount", "adjustments"]
PARSED = ExtractionResult.model_validate({f: MISSING for f in FIELDS} | {"line_items": []})


class FakeClient:
    """Stands in for anthropic.Anthropic(): records the request, returns a canned reply."""

    def __init__(self, stop_reason="end_turn", parsed=PARSED, model="claude-opus-5-5"):
        self.sent = None
        reply = SimpleNamespace(
            stop_reason=stop_reason, parsed_output=parsed, model=model, _request_id="req_test",
            usage=SimpleNamespace(input_tokens=1200, output_tokens=300),
        )

        def parse(**kwargs):
            self.sent = kwargs
            return reply

        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=parse))


def test_returns_result_with_provenance():
    out = extract("TOTAL 10.90", client=FakeClient())
    assert out.result == PARSED
    assert (out.model, out.prompt_version, out.request_id) == ("claude-opus-5-5", PROMPT_VERSION, "req_test")
    assert (out.input_tokens, out.output_tokens) == (1200, 300)


def test_sends_schema_and_wraps_source():
    client = FakeClient()
    extract("TOTAL 10.90", client=client)
    assert client.sent["output_format"] is ExtractionResult
    assert client.sent["messages"][0]["content"] == "<source>\nTOTAL 10.90\n</source>"


def test_fallbacks_only_for_models_that_accept_them():
    opus = FakeClient()
    extract("x", client=opus)
    assert opus.sent["fallbacks"] == "default"

    haiku = FakeClient()
    extract("x", client=haiku, model="claude-haiku-5-5")
    assert "fallbacks" not in haiku.sent and "betas" not in haiku.sent


def test_reports_the_model_that_actually_answered():
    out = extract("x", client=FakeClient(model="claude-opus-5"))  # a fallback ran
    assert out.model == "claude-opus-5"


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal"])
def test_untrustworthy_stop_reason_is_rejected(stop_reason):
    with pytest.raises(ExtractionFailed, match=stop_reason):
        extract("x", client=FakeClient(stop_reason=stop_reason))


def test_unparsed_reply_is_rejected():
    with pytest.raises(ExtractionFailed, match="did not parse"):
        extract("x", client=FakeClient(parsed=None))


def test_retry_note_goes_after_the_source():
    msg = build_user_message("TOTAL 10.90", retry_note="Re-read the totals and quote each line.")
    assert msg.endswith("</source>\n\nRe-read the totals and quote each line.")


def test_received_date_goes_before_the_source():
    msg = build_user_message("on 05/11 13:05", received_on=date(2026, 11, 5))
    assert msg.startswith("<received>2026-11-05</received>\n<source>")


def test_no_received_date_no_tag():
    assert "<received>" not in build_user_message("TOTAL 10.90")
