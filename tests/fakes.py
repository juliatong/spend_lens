"""Shared test doubles: a fake Claude client and ready-made extractions."""

from types import SimpleNamespace

from spend_lens.schema import ExtractionResult

MISSING = {"value": None, "evidence": None, "issue": "not_present"}
FIELDS = ["merchant", "date", "currency", "total", "subtotal", "tax",
          "service_charge", "tip", "discount", "adjustments"]


def found(value, evidence):
    return {"value": value, "evidence": evidence, "issue": None}


def make_extraction(**overrides) -> ExtractionResult:
    data = {f: MISSING for f in FIELDS} | {"line_items": []}
    return ExtractionResult.model_validate(data | overrides)


SMS = "SGD 6.50 debited at TIONG BAHRU BAKERY on 28 Nov 2026"
SMS_EXTRACTION = make_extraction(
    merchant=found("TIONG BAHRU BAKERY", "TIONG BAHRU BAKERY"),
    date=found("2026-11-28", "28 Nov 2026"),
    currency=found("SGD", "SGD"),
    total=found("6.50", "SGD 6.50"),
)


class FakeClient:
    """Stands in for anthropic.Anthropic(): records each request, returns a canned reply."""

    def __init__(self, parsed=SMS_EXTRACTION, stop_reason="end_turn", model="claude-opus-5-5", error=None):
        self.calls = []
        self.sent = None
        reply = SimpleNamespace(
            stop_reason=stop_reason, parsed_output=parsed, model=model, _request_id="req_test",
            usage=SimpleNamespace(input_tokens=1200, output_tokens=300),
        )

        def parse(**kwargs):
            self.sent = kwargs
            self.calls.append(kwargs)
            if error:
                raise error  # e.g. the provider is down
            return reply

        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=parse))
