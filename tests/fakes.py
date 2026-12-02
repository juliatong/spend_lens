"""Shared test doubles: fake Claude, Voyage and Exa clients, and ready-made extractions."""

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
    """Stands in for anthropic.Anthropic(): records each request, returns a canned reply.

    parsed may be a list: one answer per call, the last one repeating (to test retries).
    error may be an exception, or a list of them per call (None = answer normally).
    """

    def __init__(self, parsed=SMS_EXTRACTION, stop_reason="end_turn", model="claude-opus-5-5", error=None):
        self.calls = []
        self.sent = None
        answers = parsed if isinstance(parsed, list) else [parsed]
        errors = error if isinstance(error, list) else [error]

        def parse(**kwargs):
            self.sent = kwargs
            self.calls.append(kwargs)
            n = len(self.calls) - 1
            if failure := errors[min(n, len(errors) - 1)]:
                raise failure  # e.g. the provider is down
            return SimpleNamespace(
                stop_reason=stop_reason, parsed_output=answers[min(n, len(answers) - 1)], model=model,
                _request_id=f"req_test{n or ''}", usage=SimpleNamespace(input_tokens=1200, output_tokens=300),
            )

        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=parse))


class FakeVoyage:
    """Stands in for voyageai.Client: fixed vectors, records every call, no network, no cost."""

    def __init__(self, vectors: dict[str, list[float]] | None = None, error: Exception | None = None):
        self.vectors = vectors or {}
        self.error = error
        self.calls: list[tuple[list[str], str]] = []

    def embed(self, texts, model=None, input_type=None):
        self.calls.append((list(texts), input_type))
        if self.error:
            raise self.error
        return SimpleNamespace(embeddings=[self.vectors.get(t, [1.0, 0.0]) for t in texts])  # unknown: one fixed point


def page(url, title, highlights, published=None):
    return SimpleNamespace(url=url, title=title, highlights=highlights, published_date=published)


class FakeExa:
    """Stands in for exa_py.Exa: fixed pages, records every search, no network, no cost."""

    def __init__(self, pages=None, error: Exception | None = None):
        self.pages = pages or []
        self.error = error
        self.calls: list[tuple[str, dict]] = []

    def search(self, query, **kwargs):
        self.calls.append((query, kwargs))
        if self.error:
            raise self.error
        return SimpleNamespace(results=self.pages)
