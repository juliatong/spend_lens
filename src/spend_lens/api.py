"""The door: POST /ingest. Thin on purpose; all the work happens in pipeline.ingest.

Status codes: 201 new, 200 already saved, 422 bad request, 502 the model or its provider failed.

Run locally:  uv run uvicorn spend_lens.api:app --reload
"""

from collections.abc import Iterator
from datetime import datetime

import anthropic
from fastapi import Depends, FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from spend_lens import config
from spend_lens.checks import Source, Status
from spend_lens.extract import ExtractionFailed
from spend_lens.pipeline import ingest
from spend_lens.schema import ExtractionResult
from spend_lens.store import connect

app = FastAPI(title="SpendLens")


def get_conn() -> Iterator:
    conn = connect(config.db_path())
    try:
        yield conn
    finally:
        conn.close()


def get_client() -> anthropic.Anthropic:
    return anthropic.Anthropic()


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
    except ExtractionFailed as e:
        raise HTTPException(status_code=502, detail=f"model reply unusable: {e}") from e
    except anthropic.AuthenticationError as e:  # before APIError: it is one, but the fix is ours
        raise HTTPException(status_code=502, detail="model provider rejected our API key: check ANTHROPIC_API_KEY") from e
    except anthropic.APIError as e:
        # The provider failed (down, overloaded, rate limit, timeout) after the SDK's own retries.
        # 502, not 500: our code is fine, a service we depend on isn't. Nothing was saved.
        request_id = getattr(e, "request_id", None)
        raise HTTPException(status_code=502, detail=f"model provider failed: {type(e).__name__}"
                            + (f" (request {request_id})" if request_id else "")) from e

    response.status_code = 201 if created else 200
    assert record.id is not None
    return IngestResponse(
        id=record.id,
        created=created,
        status=record.status,
        review_reasons=record.review_reasons,
        extraction=record.extraction,
    )
