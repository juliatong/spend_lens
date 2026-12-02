"""Score saved /research answers against the week 2 answer sheets. Free: no API call.

    SPENDLENS_DB=evals/runs/research-v1.db uv run python scripts/score_research.py
"""

import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

from spend_lens import config
from spend_lens.research import load_result
from spend_lens.research_scoring import SILENT, grade

if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("evals/research")
    conn = sqlite3.connect(config.db_path())
    chunk_text = dict(conn.execute("SELECT id, text FROM chunks"))
    labels = [json.loads(p.read_text()) for p in sorted((folder / "questions").glob("*.json"))]
    cells, rows, missing = Counter(), [], []
    retrieved, withheld, retried, fallbacks, cited_all = [], 0, 0, Counter(), 0
    routed_right, routing_misses = 0, []
    for label in labels:
        result = load_result(conn, label["question"])
        if result is None:
            missing.append(label["id"])
            continue
        g = grade(label, result, chunk_text)
        if result.needs_web == label["needs_web"]:
            routed_right += 1
        else:
            routing_misses.append(f"  {label['id']} want {'web' if label['needs_web'] else 'docs'}: {result.route_reason}")
        cells[g.cell] += 1
        if g.retrieved is not None:
            retrieved.append(g.retrieved)
        withheld += result.withheld
        retried += result.attempts > 1
        fallbacks[result.search_fallback] += bool(result.search_fallback)
        cited_all += bool(result.found and result.citations and all(c.passed for c in result.checks))
        if g.cell != "A1":
            rows.append(f"  {label['id']} {g.cell:4} {label['trap']:16} want {label['answer']!r}  got {result.answer!r}"
                        + ("  (withheld: " + ", ".join(c.name for c in result.checks if not c.passed) + ")"
                           if result.withheld else ""))
    answerable = [lb for lb in labels if lb["answerable"]]
    found = sum(1 for lb in labels if (r := load_result(conn, lb["question"])) and r.found)
    print(f"{sum(cells.values())} questions scored ({len(answerable)} answerable)\n")
    print(f"routing: {routed_right} / {sum(cells.values())} sent to the right place (docs vs web)")
    print(f"search recall@5 on document questions (passages given to Claude): {sum(retrieved) / len(retrieved):.0%}")
    print(f"grid: {dict(sorted(cells.items()))}   silent (A2 + C): {sum(cells[c] for c in SILENT)}")
    print(f"answerable right (A1): {sum(1 for lb in answerable if grade(lb, load_result(conn, lb['question']), chunk_text).cell == 'A1') if not missing else '?'} / {len(answerable)}")
    print(f"answers with valid citations: {cited_all} / {found} found")
    print(f"withheld: {withheld}   retried: {retried}   search fallbacks: {sum(fallbacks.values())} {dict(fallbacks) or ''}")
    if routing_misses:
        print("\nrouted wrong:")
        print("\n".join(routing_misses))
    if rows:
        print("\nnot A1:")
        print("\n".join(rows))
    if missing:
        print(f"\nnot answered yet: {', '.join(missing)}")
