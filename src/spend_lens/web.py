"""Live web search (week 2, S5): Exa pages become passages Claude reads and cites, like document chunks.

The request follows Exa's build-with-exa skill: the question plus highlights, and nothing else except
objective (this search is one step of a pipeline) and num_results=5 (a product decision: Claude reads
5 passages, as with document search).

Web pages change, so an eval passes `recordings`: the first run saves what it saw, later runs replay it.
Same pages, comparable runs. The live API never records.
"""

import json
import sqlite3
from dataclasses import asdict
from typing import Any

import requests
from exa_py import Exa

from spend_lens import config
from spend_lens.chunking import Chunk
from spend_lens.search import Found

NUM_RESULTS = 5
OBJECTIVE = ("Answer a personal-finance question with a current public figure. Rank official and authoritative "
             "pages first (government, central bank, tax authority) and pull the exact figure and the date it "
             "applies to.")
RECORDINGS_TABLE = "CREATE TABLE IF NOT EXISTS web_recordings (question TEXT PRIMARY KEY, chunks TEXT NOT NULL)"


def to_chunks(results: list[Any]) -> list[Chunk]:
    """One passage per page: title, URL date line, then its highlights. doc_id holds the URL."""
    pages = [r for r in results if r.highlights]
    chunks = []
    for i, page in enumerate(pages, start=1):
        dated = [f"Published {page.published_date[:10]}"] if page.published_date else []
        chunks.append(Chunk(f"web#{i}", page.url, page.title or "", "\n".join([page.title or page.url, *dated,
                                                                              *page.highlights])))
    return chunks


def web_search(question: str, *, client: Any = None, recordings: sqlite3.Connection | None = None) -> Found:
    if recordings is not None:
        recordings.execute(RECORDINGS_TABLE)
        row = recordings.execute("SELECT chunks FROM web_recordings WHERE question = ?", (question,)).fetchone()
        if row:
            return Found([Chunk(**c) for c in json.loads(row[0])], "web-replay")
    try:
        client = client or Exa(api_key=config.exa_api_key())
        result = client.search(question, contents={"highlights": True}, num_results=NUM_RESULTS,
                               objective=OBJECTIVE)
    except (ValueError, requests.RequestException) as e:  # HTTP error, network, timeout, no key: degrade
        return Found([], "web", type(e).__name__)
    chunks = to_chunks(result.results)
    if recordings is not None:
        with recordings:
            recordings.execute("INSERT OR REPLACE INTO web_recordings (question, chunks) VALUES (?, ?)",
                               (question, json.dumps([asdict(c) for c in chunks])))
    return Found(chunks, "web")
