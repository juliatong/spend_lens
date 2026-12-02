"""The doors: POST /ingest and POST /research. Thin on purpose; the work happens in pipeline and research.

/ingest:   201 new, 200 already saved, 422 bad request, 502 the model or its provider failed.
/research: 200 answer or "not found", 422 bad request, 502 Claude or its provider failed.
           Voyage failing is not a 502: search falls back to keyword and the response says so.

Run locally:  uv run uvicorn spend_lens.api:app --reload
"""

from collections.abc import Iterator
from datetime import datetime

import anthropic
from fastapi import Depends, FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from spend_lens import config
from spend_lens.answer import AnswerFailed, Citation
from spend_lens.checks import Source, Status
from spend_lens.extract import ExtractionFailed
from spend_lens.pipeline import ingest
from spend_lens.research import research
from spend_lens.schema import ExtractionResult
from spend_lens.search import TABLES as INDEX_TABLES
from spend_lens.store import connect

app = FastAPI(title="SpendLens")


def get_conn() -> Iterator:
    conn = connect(config.db_path())
    conn.executescript(INDEX_TABLES)  # an index not built yet is empty, not an error: scripts/build_index.py fills it
    try:
        yield conn
    finally:
        conn.close()


def get_client() -> anthropic.Anthropic:
    return anthropic.Anthropic()


def get_voyage() -> None:
    return None  # None: embed() makes the real Voyage client; tests swap in a fake


def get_exa() -> None:
    return None  # None: web_search() makes the real Exa client; tests swap in a fake


def get_router() -> None:
    return None  # None: research() asks Claude where the answer lives; tests pin it


def _model_failed(e: Exception) -> HTTPException:
    """Claude or its provider failed: 502, not 500. Our code is fine, a service we depend on isn't."""
    if isinstance(e, (ExtractionFailed, AnswerFailed)):
        return HTTPException(status_code=502, detail=f"model reply unusable: {e}")
    if isinstance(e, anthropic.AuthenticationError):  # before APIError: it is one, but the fix is ours
        return HTTPException(status_code=502, detail="model provider rejected our API key: check ANTHROPIC_API_KEY")
    request_id = getattr(e, "request_id", None)  # down, overloaded, rate limit, timeout, after the SDK's retries
    return HTTPException(status_code=502, detail=f"model provider failed: {type(e).__name__}"
                         + (f" (request {request_id})" if request_id else ""))


class IngestRequest(BaseModel):
    source: Source
    text: str = Field(min_length=1)
    source_ref: str | None = None
    received_at: datetime | None = None  # when the SMS/email arrived, if the sender knows


class IngestResponse(BaseModel):
    id: int
    created: bool
    status: Status
    review_reasons: list[str]
    extraction: ExtractionResult


@app.post("/ingest", response_model=IngestResponse)
def ingest_endpoint(
    request: IngestRequest,
    response: Response,
    conn=Depends(get_conn),
    client=Depends(get_client),
) -> IngestResponse:
    try:
        record, created = ingest(
            request.text, request.source, conn=conn, client=client, source_ref=request.source_ref,
            received_at=request.received_at,
        )
    except (ExtractionFailed, anthropic.APIError) as e:  # nothing was saved
        raise _model_failed(e) from e

    response.status_code = 201 if created else 200
    assert record.id is not None
    return IngestResponse(
        id=record.id,
        created=created,
        status=record.status,
        review_reasons=record.review_reasons,
        extraction=record.extraction,
    )


class ResearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class ResearchResponse(BaseModel):
    found: bool
    answer: str | None
    citations: list[Citation]
    withheld: bool  # Claude answered but failed its checks twice: shown as "not found"
    failed_checks: list[str]
    needs_web: bool  # where the router sent it: the web (public facts) or the user's documents
    route_reason: str | None
    search_method: str  # meaning, keyword, hybrid, web, web-replay
    search_fallback: str | None  # why the planned search didn't run, e.g. "RateLimitError"
    source_urls: dict[str, str]  # web passage id -> URL, for citations of web pages


@app.post("/research", response_model=ResearchResponse)
def research_endpoint(
    request: ResearchRequest,
    conn=Depends(get_conn),
    client=Depends(get_client),
    voyage=Depends(get_voyage),
    exa=Depends(get_exa),
    router=Depends(get_router),
) -> ResearchResponse:
    try:
        result = research(request.question, conn=conn, client=client, voyage=voyage, exa=exa, router=router)
    except (AnswerFailed, anthropic.APIError) as e:
        raise _model_failed(e) from e
    return ResearchResponse(
        found=result.found,
        answer=result.answer,
        citations=result.citations,
        withheld=result.withheld,
        failed_checks=[c.name for c in result.checks if not c.passed],
        needs_web=result.needs_web,
        route_reason=result.route_reason,
        search_method=result.search_method,
        search_fallback=result.search_fallback,
        source_urls=result.source_urls,
    )
