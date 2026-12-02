"""Ask every week 2 question through the real /research pipeline (real Claude: costs money).

    SPENDLENS_DB=evals/runs/research-v1.db uv run python scripts/run_research.py

Builds the index first if the DB has none. Each result is saved; a question already answered with this
prompt version is skipped ($0), so a re-run only pays for what is new. Score with scripts/score_research.py.
Web results are recorded (evals/runs/web-recordings.db) and replayed by later runs: same pages, fair comparison.
"""

import json
import sqlite3
import sys
from pathlib import Path

import anthropic

from spend_lens import config
from spend_lens.answer import PROMPT_VERSION
from spend_lens.embed import embed
from spend_lens.research import build_index, load_result, research, save_result

PRICES = {"claude-opus-5-5": (4, 20), "claude-sonnet-5-5": (2, 10), "claude-haiku-5-5": (0.10, 0.50)}  # $/MTok

if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("evals/research")
    conn = sqlite3.connect(config.db_path())
    cache = sqlite3.connect("evals/runs/vectors.db")
    recordings = sqlite3.connect("evals/runs/web-recordings.db")
    has_index = conn.execute("SELECT name FROM sqlite_master WHERE name = 'chunks'").fetchone()
    if not has_index or not conn.execute("SELECT 1 FROM chunks WHERE vector IS NOT NULL LIMIT 1").fetchone():
        print(f"indexed {build_index(conn, folder / 'docs', cache=cache)} chunks into {config.db_path()}")
    client = anthropic.Anthropic()
    labels = [json.loads(p.read_text()) for p in sorted((folder / "questions").glob("*.json"))]
    embed([lb["question"] for lb in labels], "query", cache=cache)  # one request up front, not one per question
    total = 0.0
    for label in labels:
        if load_result(conn, label["question"]):
            print(f"{label['id']} already answered ({PROMPT_VERSION}), Claude skipped, $0")
            continue
        result = research(label["question"], conn=conn, client=client, cache=cache, recordings=recordings)
        save_result(conn, result)
        price_in, price_out = PRICES.get(result.model or "", PRICES["claude-opus-5-5"])
        route_in, route_out = PRICES.get(result.route_model or "", (0, 0))
        cost = (result.input_tokens * price_in + result.output_tokens * price_out
                + result.route_input_tokens * route_in + result.route_output_tokens * route_out) / 1_000_000
        total += cost
        state = "WITHHELD" if result.withheld else ("found" if result.found else "not found")
        route = "web " if result.needs_web else "docs"
        print(f"{label['id']} {route} {state:9} attempts={result.attempts} search={result.search_method}"
              f"{' (fallback: ' + result.search_fallback + ')' if result.search_fallback else ''} ${cost:.4f}"
              f"  {result.answer or ''}")
    print(f"\ntotal this run ${total:.2f}")
