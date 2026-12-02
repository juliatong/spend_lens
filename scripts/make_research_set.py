"""Write the week 2 documents and draft question labels (question + answer sheet in one file).

    uv run python scripts/make_research_set.py                          # seed 7 -> evals/research (tuned set)
    uv run python scripts/make_research_set.py 8 evals/research-heldout heldout  # new wordings: measure only
    uv run python scripts/make_research_set.py 9 evals/research-heldout-2 heldout-2  # after prompt v3

Free: no Claude call. Never overwrites an existing file, so a reviewed label is safe.
Delete a file to regenerate it; the seed makes it come back identical.
"""

import json
import sys
from pathlib import Path

from spend_lens.research_set import SEED, generate, generate_heldout, generate_heldout2


def _write(path: Path, text: str) -> None:
    if path.exists():
        print(f"skip {path} (exists)")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    print(f"wrote {path}")


if __name__ == "__main__":
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else SEED
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("evals/research")
    mode = sys.argv[3] if len(sys.argv) > 3 else "tuned"
    heldout = mode.startswith("heldout")
    docs, questions = {"tuned": generate, "heldout": generate_heldout, "heldout-2": generate_heldout2}[mode](seed)
    for doc in docs:
        _write(out / "docs" / f"{doc.doc_id}.md", doc.markdown)
    for i, q in enumerate(questions):
        label = {
            "id": f"{i:04}",
            "reviewed": False,
            "notes": [f"SYNTHETIC: src/spend_lens/research_set.py, seed {seed}; fictional companies"
                      + ("; HELD-OUT: measure only, use once" if heldout else ""), *q.notes],
            "question": q.question,
            "trap": q.trap,
            "answerable": q.answerable,
            "needs_web": q.needs_web,
            "answer": q.answer,
            "answer_quotes": q.answer_quotes,
            "absent": q.absent,
        }
        _write(out / "questions" / f"{i:04}.json", json.dumps(label, indent=2, ensure_ascii=False) + "\n")
