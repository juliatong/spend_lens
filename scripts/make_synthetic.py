"""Write the synthetic emails and SMS as draft labels (question + answer sheet in one file).

    uv run python scripts/make_synthetic.py                    # seed 7 -> evals/labels (tuned set)
    uv run python scripts/make_synthetic.py 8 evals/heldout    # seed 8 -> held-out set: measure only

Free: no Claude call. Never overwrites an existing file, so a reviewed label is safe.
Delete a file to regenerate it; the seed makes it come back identical.
"""

import json
import sys
from collections import Counter
from pathlib import Path

from spend_lens.synthetic import SEED, generate


if __name__ == "__main__":
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else SEED
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("evals/labels")
    numbers: Counter[str] = Counter()
    for receipt in generate(seed):
        ref = str(numbers[receipt.source])
        numbers[receipt.source] += 1
        path = out / receipt.source / f"{int(ref):04}.json"
        if path.exists():
            print(f"skip {path} (exists)")
            continue
        doc = {
            "source": receipt.source,
            "source_ref": ref,
            "reviewed": False,
            "notes": [f"SYNTHETIC: src/spend_lens/synthetic.py, seed {seed}; fictional merchant and bank",
                      *receipt.notes],
            "text": receipt.lines,
            "received_at": receipt.received.isoformat() if receipt.received else None,
            "fields": receipt.fields,
            "line_items": receipt.line_items,
        }
        if receipt.same_purchase:
            doc["same_purchase"] = receipt.same_purchase
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        print(f"wrote {path}")
