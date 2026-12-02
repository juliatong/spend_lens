"""/research, the pipeline (week 2): route -> search docs or web -> answer -> check -> retry once -> answer or "not found".

Same shape as /ingest: Claude reads, code checks. An answer that fails its checks twice is withheld:
the caller gets "not found", never an unverified answer (decision 2). Withholding is recorded, not silent.
"""

import json
import sqlite3
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import anthropic

from spend_lens import config
from spend_lens.answer import ANSWERERS, PROMPT_VERSION, AnswerFailed, Citation
from spend_lens.checks import CheckResult
from spend_lens.chunking import chunk
from spend_lens.citations import run_citation_checks
from spend_lens.embed import embed
from spend_lens.route import RouteDecision, RouteFailed, route
from spend_lens.search import rebuild, search
from spend_lens.web import web_search

INDEX_STRATEGY = "section_prefix"  # best @1 in S3 (92%), context-complete chunks (decision 1)
RETRY_NOTE = ("Your previous answer did not pass our automatic checks. Re-read the passages and answer again. "
              "Cite only passage ids given above, and copy every quote exactly, character for character.")
MAX_ATTEMPTS = 2


def build_index(conn: sqlite3.Connection, folder: Path, *, client: Any = None,
                cache: sqlite3.Connection | None = None, strategy: str = INDEX_STRATEGY) -> int:
    """Chunk every .md in folder, embed the chunks, replace the index. Returns the chunk count."""
    chunks = [c for path in sorted(folder.glob("*.md")) for c in chunk(path.stem, path.read_text(), strategy)]
    rebuild(conn, chunks, embed([c.text for c in chunks], "document", client=client, cache=cache))
    return len(chunks)


@dataclass(frozen=True)
class ResearchResult:
    question: str
    found: bool
    answer: str | None
    citations: list[Citation]
    checks: list[CheckResult]
    withheld: bool  # Claude answered, but it failed its checks twice: "not found" instead
    passages: list[str]  # the chunk ids search handed to Claude
    search_method: str
    search_fallback: str | None
    answerer: str | None
    model: str | None
    prompt_version: str
    attempts: int
    input_tokens: int
    output_tokens: int
    request_id: str | None
    # routing (S5): defaults let results saved before routing existed still load
    needs_web: bool = False
    route_reason: str | None = None
    route_model: str | None = None
    route_input_tokens: int = 0
    route_output_tokens: int = 0
    source_urls: dict[str, str] = field(default_factory=dict)  # web passage id -> URL
    router_version: str | None = None


def _route(question: str, client: Any, router: Any) -> RouteDecision:
    try:
        return router(question) if router else route(question, client=client)
    except (RouteFailed, anthropic.APIError) as e:  # never guess "web": a personal question there is cell C
        return RouteDecision(False, f"router failed ({type(e).__name__}): searched the documents", None, 0, 0)


def _failures(checks: list[CheckResult]) -> int:
    return sum(not c.passed for c in checks)


def research(question: str, *, conn: sqlite3.Connection, client: Any = None, voyage: Any = None,
             exa: Any = None, answerer: str | None = None, k: int = 5, cache: sqlite3.Connection | None = None,
             recordings: sqlite3.Connection | None = None, router: Any = None) -> ResearchResult:
    """Raises AnswerFailed or anthropic.APIError if Claude's first reply is unusable.

    cache: the vector cache, so an eval run embeds each question once (and never hits Voyage's rate limit,
    which would quietly turn it into a keyword-search eval). recordings: replay saved web results (evals).
    router: question -> RouteDecision; default asks Claude (route.py).
    """
    decision = _route(question, client, router)
    if decision.needs_web:
        found = web_search(question, client=exa, recordings=recordings)
    else:
        found = search(conn, question, k, client=voyage, cache=cache)
    routing = {"needs_web": decision.needs_web, "route_reason": decision.reason, "route_model": decision.model,
               "route_input_tokens": decision.input_tokens, "route_output_tokens": decision.output_tokens,
               "source_urls": {c.id: c.doc_id for c in found.chunks if c.id.startswith("web#")},
               "router_version": decision.version}
    if not found.chunks:  # nothing to read: no point paying Claude
        return ResearchResult(question, False, None, [], [], False, [], found.method, found.fallback,
                              None, None, PROMPT_VERSION, 0, 0, 0, None, **routing)
    answer_with = ANSWERERS[answerer or config.answerer()]

    def attempt(retry_note: str | None = None):
        reply = answer_with(question, found.chunks, client=client, retry_note=retry_note)
        return reply, run_citation_checks(reply, found.chunks)

    reply, checks = attempt()
    attempts, input_tokens, output_tokens = 1, reply.input_tokens, reply.output_tokens
    if _failures(checks) and attempts < MAX_ATTEMPTS:
        attempts += 1
        try:
            second, second_checks = attempt(RETRY_NOTE)
        except (AnswerFailed, anthropic.APIError):
            pass  # keep the first reply; it gets withheld below
        else:
            input_tokens += second.input_tokens  # both calls are paid for
            output_tokens += second.output_tokens
            if _failures(second_checks) < _failures(checks):  # a retry must never make things worse
                reply, checks = second, second_checks
    withheld = _failures(checks) > 0
    return ResearchResult(
        question=question,
        found=reply.found and not withheld,
        answer=None if withheld else reply.answer,
        citations=[] if withheld else reply.citations,
        checks=checks,
        withheld=withheld,
        passages=[c.id for c in found.chunks],
        search_method=found.method,
        search_fallback=found.fallback,
        answerer=reply.answerer,
        model=reply.model,
        prompt_version=reply.prompt_version,
        attempts=attempts,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        request_id=reply.request_id,
        **routing,
    )


# --- saved results: score again any time without paying Claude again (week 1's rule) ---

ANSWERS_TABLE = """
CREATE TABLE IF NOT EXISTS answers (
    question       TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    result         TEXT NOT NULL,  -- ResearchResult as JSON
    PRIMARY KEY (question, prompt_version)
);
"""


def save_result(conn: sqlite3.Connection, result: ResearchResult) -> None:
    data = asdict(result) | {"citations": [c.model_dump() for c in result.citations]}
    conn.execute(ANSWERS_TABLE)
    with conn:
        conn.execute("INSERT OR REPLACE INTO answers (question, prompt_version, result) VALUES (?, ?, ?)",
                     (result.question, result.prompt_version, json.dumps(data)))


def load_result(conn: sqlite3.Connection, question: str, prompt_version: str = PROMPT_VERSION) -> ResearchResult | None:
    conn.execute(ANSWERS_TABLE)
    row = conn.execute("SELECT result FROM answers WHERE question = ? AND prompt_version = ?",
                       (question, prompt_version)).fetchone()
    if row is None:
        return None
    data = json.loads(row[0])
    return ResearchResult(**data | {"citations": [Citation(**c) for c in data["citations"]],
                                    "checks": [CheckResult(**c) for c in data["checks"]]})
