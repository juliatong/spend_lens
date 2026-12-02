"""Build the /research index: chunk the docs, embed them with Voyage, store chunks + vectors in the DB.

    uv run python scripts/build_index.py                       # evals/research/docs -> SPENDLENS_DB
    SPENDLENS_DB=evals/runs/research-v1.db uv run python scripts/build_index.py

Replaces the whole index, so run it again whenever the documents change. Vectors come from the
cache (evals/runs/vectors.db) when the text is unchanged: re-running costs nothing.
"""

import sqlite3
import sys
from pathlib import Path

from spend_lens import config
from spend_lens.research import INDEX_STRATEGY, build_index

if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("evals/research/docs")
    cache = sqlite3.connect("evals/runs/vectors.db")
    conn = sqlite3.connect(config.db_path())
    count = build_index(conn, folder, cache=cache)
    print(f"indexed {count} chunks ({INDEX_STRATEGY}) from {folder} into {config.db_path()}")
