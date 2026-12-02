"""Search over chunks (week 2): keyword, meaning, and the hybrid of both.

The chunks tables are a derived index: dropped and rebuilt from the documents any time, like recheck in week 1.
    keyword  SQLite's built-in FTS5 full-text index, ranked by BM25 (rare words count more)
    meaning  each chunk's vector (embed.py) vs the question's: highest dot product = closest meaning
    hybrid   both lists merged by Reciprocal Rank Fusion

search() is the entry point. Default meaning: it won on every trap in S3 (hybrid let keyword noise in).
Keyword stays as the fallback: local and always up, so a Voyage outage degrades answers instead of failing them.
"""

import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import numpy as np
import voyageai

from spend_lens import config
from spend_lens.chunking import Chunk
from spend_lens.embed import embed

TABLES = """
CREATE TABLE IF NOT EXISTS chunks (
    id      TEXT PRIMARY KEY,
    doc_id  TEXT NOT NULL,
    heading TEXT NOT NULL,
    text    TEXT NOT NULL,
    vector  BLOB            -- unit vector from embed.py; NULL = keyword search only
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(id UNINDEXED, text);
"""

WORD = re.compile(r"\w+")


def rebuild(conn: sqlite3.Connection, chunks: list[Chunk], vectors: list[np.ndarray] | None = None) -> None:
    """vectors, when given, are one per chunk in the same order."""
    blobs = [v.astype(np.float32).tobytes() for v in vectors] if vectors is not None else [None] * len(chunks)
    conn.executescript(TABLES)
    with conn:
        conn.execute("DELETE FROM chunks")
        conn.execute("DELETE FROM chunks_fts")
        conn.executemany(
            "INSERT INTO chunks (id, doc_id, heading, text, vector) VALUES (?, ?, ?, ?, ?)",
            [(c.id, c.doc_id, c.heading, c.text, blob) for c, blob in zip(chunks, blobs, strict=True)],
        )
        conn.executemany("INSERT INTO chunks_fts (id, text) VALUES (?, ?)", [(c.id, c.text) for c in chunks])


def fts_query(question: str) -> str:
    """'What's the BW-700 fee?' -> '"what" OR "s" OR "the" OR "bw" OR "700" OR "fee"'.

    Plain words only (FTS5 would read ?, -, * as syntax), and OR: with FTS5's default AND,
    a chunk would need every word of the question, so almost nothing would match.
    """
    return " OR ".join(f'"{w}"' for w in dict.fromkeys(WORD.findall(question.casefold())))


def keyword_search(conn: sqlite3.Connection, question: str, k: int = 5) -> list[Chunk]:
    query = fts_query(question)
    if not query:
        return []
    rows = conn.execute(
        "SELECT c.id, c.doc_id, c.heading, c.text FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.id"
        # rank = bm25(): lower is better. Ties are common (shared prefix words), and SQLite breaks
        # them differently per LIMIT: the id makes every run, and every k, give the same order.
        " WHERE chunks_fts MATCH ? ORDER BY rank, c.id LIMIT ?",
        (query, k),
    )
    return [Chunk(*row) for row in rows]


def vector_search(conn: sqlite3.Connection, question_vector: np.ndarray, k: int = 5) -> list[Chunk]:
    """Compare the question to every chunk (a full scan: fine for a few hundred chunks) and keep the k closest."""
    rows = conn.execute("SELECT id, doc_id, heading, text, vector FROM chunks WHERE vector IS NOT NULL").fetchall()
    if not rows:
        return []
    scores = np.stack([np.frombuffer(row[4], dtype=np.float32) for row in rows]) @ question_vector
    order = sorted(range(len(rows)), key=lambda i: (-scores[i], rows[i][0]))  # closest first; ties on id
    return [Chunk(*tuple(rows[i])[:4]) for i in order[:k]]  # tuple(): works with sqlite3.Row too


RRF_K = 60  # the standard constant: rank 1 earns 1/61, rank 20 earns 1/80


def rrf(*rankings: list[Chunk], k: int = 5) -> list[Chunk]:
    """Reciprocal Rank Fusion: each list gives a chunk 1 / (60 + rank), summed across lists.

    Ranks, not scores: BM25 and dot products are on different scales (km vs kg), ranks are not.
    """
    score: dict[str, float] = defaultdict(float)
    by_id = {}
    for ranking in rankings:
        for rank, c in enumerate(ranking, start=1):
            score[c.id] += 1 / (RRF_K + rank)
            by_id[c.id] = c
    return [by_id[i] for i in sorted(score, key=lambda i: (-score[i], i))[:k]]


def hybrid_search(conn: sqlite3.Connection, question: str, question_vector: np.ndarray,
                  k: int = 5, pool: int = 20) -> list[Chunk]:
    """Top `pool` from each method, merged by RRF, best k kept."""
    return rrf(keyword_search(conn, question, pool), vector_search(conn, question_vector, pool), k=k)


SEARCH_METHODS = ("meaning", "keyword", "hybrid")


@dataclass(frozen=True)
class Found:
    chunks: list[Chunk]
    method: str  # the method that actually ran
    fallback: str | None = None  # why the asked-for method did not run, e.g. "RateLimitError"


def search(conn: sqlite3.Connection, question: str, k: int = 5, method: str | None = None, *,
           client: Any = None, cache: sqlite3.Connection | None = None) -> Found:
    method = method or config.search_method()
    if method not in SEARCH_METHODS:
        raise ValueError(f"unknown search method {method!r}; pick one of {SEARCH_METHODS}")
    if method == "keyword":
        return Found(keyword_search(conn, question, k), "keyword")
    if conn.execute("SELECT 1 FROM chunks WHERE vector IS NOT NULL LIMIT 1").fetchone() is None:
        return Found(keyword_search(conn, question, k), "keyword", "index has no vectors")
    try:
        [question_vector] = embed([question], "query", client=client, cache=cache)
    except voyageai.error.VoyageError as e:  # down, rate-limited, bad key: degrade, don't fail
        return Found(keyword_search(conn, question, k), "keyword", type(e).__name__)
    if method == "meaning":
        return Found(vector_search(conn, question_vector, k), "meaning")
    return Found(hybrid_search(conn, question, question_vector, k), "hybrid")
