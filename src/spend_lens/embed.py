"""Text -> vector (week 2, S3): the meaning-search twin of the FTS5 keyword index.

Voyage sits behind this one function, so another provider is a one-file change. input_type matters:
Voyage tunes "document" vectors (chunks) and "query" vectors (questions) to meet each other.
Vectors are cached on disk by (model, input_type, text): a re-run never pays to embed the same text twice.
"""

import hashlib
import sqlite3
from typing import Any, Literal

import numpy as np
import voyageai

from spend_lens import config

EMBED_MODEL = "voyage-4"
BATCH = 128  # texts per request
InputType = Literal["document", "query"]
CACHE_TABLE = "CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, vector BLOB NOT NULL)"


def _key(model: str, input_type: str, text: str) -> str:
    return hashlib.sha256(f"{model}\0{input_type}\0{text}".encode()).hexdigest()


def unit(vector) -> np.ndarray:
    """Scale to length 1, so cosine similarity becomes a plain dot product."""
    v = np.asarray(vector, dtype=np.float32)
    norm = np.linalg.norm(v)
    return v / norm if norm else v


def embed(
    texts: list[str],
    input_type: InputType,
    *,
    client: Any = None,
    model: str = EMBED_MODEL,
    cache: sqlite3.Connection | None = None,
) -> list[np.ndarray]:
    """One unit vector per text, same order. Only texts missing from the cache go to Voyage."""
    keys = [_key(model, input_type, t) for t in texts]
    vectors: dict[str, np.ndarray] = {}
    if cache is not None:
        cache.execute(CACHE_TABLE)
        for key in set(keys):
            row = cache.execute("SELECT vector FROM vectors WHERE key = ?", (key,)).fetchone()
            if row:
                vectors[key] = np.frombuffer(row[0], dtype=np.float32)
    todo = list(dict.fromkeys(t for t, key in zip(texts, keys) if key not in vectors))
    if todo:
        client = client or voyageai.Client(api_key=config.voyage_api_key())
        new = {}
        for start in range(0, len(todo), BATCH):
            batch = todo[start:start + BATCH]
            result = client.embed(batch, model=model, input_type=input_type)
            new |= {_key(model, input_type, t): unit(v) for t, v in zip(batch, result.embeddings)}
        vectors |= new
        if cache is not None:
            with cache:
                cache.executemany("INSERT OR REPLACE INTO vectors (key, vector) VALUES (?, ?)",
                                  [(key, v.tobytes()) for key, v in new.items()])
    return [vectors[key] for key in keys]
