"""recall@1/@3/@5 of each chunking strategy on the week 2 questions. Free: no API call, index built in memory.

    uv run python scripts/score_retrieval.py                  # evals/research
    uv run python scripts/score_retrieval.py evals/research 5 # folder, k
"""

import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

from spend_lens.chunking import STRATEGIES, chunk
from spend_lens.research_scoring import recall
from spend_lens.search import keyword_search, rebuild


def load(folder: Path):
    docs = {p.stem: p.read_text() for p in sorted((folder / "docs").glob("*.md"))}
    labels = [json.loads(p.read_text()) for p in sorted((folder / "questions").glob("*.json"))]
    return docs, [label for label in labels if label["answerable"] and not label["needs_web"]]


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("evals/research")
    k = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    cutoffs = sorted({1, 3, k})
    docs, labels = load(folder)
    traps = sorted({label["trap"] for label in labels})
    print(f"keyword search on {len(labels)} questions, {len(docs)} documents (by trap: recall@{k})\n")
    print(f"{'strategy':18}{'chunks':>7}" + "".join(f"{'@' + str(c):>6}" for c in cutoffs) + "  "
          + "  ".join(f"{t:>16}" for t in traps))
    misses = {}
    for strategy in STRATEGIES:
        chunks = [c for doc_id, text in docs.items() for c in chunk(doc_id, text, strategy)]
        conn = sqlite3.connect(":memory:")
        rebuild(conn, chunks)
        at, by_trap = defaultdict(list), defaultdict(list)
        for label in labels:
            top = keyword_search(conn, label["question"], max(cutoffs))  # one search; ties are stable
            for c in cutoffs:
                at[c].append(recall(label["answer_quotes"], top[:c]))
            r = at[k][-1]
            by_trap[label["trap"]].append(r)
            if r < 1:
                misses.setdefault(strategy, []).append(f"{label['id']} {label['trap']:16} {r:.1f}  {label['question']}")
        overall = "".join(f"{sum(at[c]) / len(at[c]):>6.0%}" for c in cutoffs)
        cells = "  ".join(f"{sum(by_trap[t]) / len(by_trap[t]):>16.0%}" for t in traps)
        print(f"{strategy:18}{len(chunks):>7}{overall}  {cells}")
    for strategy, lines in misses.items():
        print(f"\nmissed at @{k} by {strategy}:")
        print("\n".join(f"  {line}" for line in lines))
