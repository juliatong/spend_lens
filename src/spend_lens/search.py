"""Search over chunks (week 2). Keyword search here (S2); meaning search and the hybrid merge come in S3.

The chunks tables are a derived index: dropped and rebuilt from the documents any time, like recheck in week 1.
Keyword search is SQLite's built-in FTS5 full-text index, ranked by BM25 (rare words count more).
"""

import re
import sqlite3

from spend_lens.chunking import Chunk

TABLES = """
CREATE TABLE IF NOT EXISTS chunks (
    id      TEXT PRIMARY KEY,
    doc_id  TEXT NOT NULL,
    heading TEXT NOT NULL,
    text    TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(id UNINDEXED, text);
"""

WORD = re.compile(r"\w+")


def rebuild(conn: sqlite3.Connection, chunks: list[Chunk]) -> None:
    conn.executescript(TABLES)
    with conn:
        conn.execute("DELETE FROM chunks")
        conn.execute("DELETE FROM chunks_fts")
        conn.executemany(
            "INSERT INTO chunks (id, doc_id, heading, text) VALUES (?, ?, ?, ?)",
            [(c.id, c.doc_id, c.heading, c.text) for c in chunks],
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
