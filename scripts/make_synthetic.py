"""Write the synthetic emails and SMS as draft labels (question + answer sheet in one file).

    uv run python scripts/make_synthetic.py

Free: no Claude call. Never overwrites an existing file, so a reviewed label is safe.
Delete a file to regenerate it; the seed makes it come back identical.
"""

import json
from collections import Counter
from pathlib import Path

from spend_lens.synthetic import SEED, generate

LABELS = Path("evals/labels")

if __name__ == "__main__":
    numbers: Counter[str] = Counter()
    for receipt in generate():
        ref = str(numbers[receipt.source])
        numbers[receipt.source] += 1
        path = LABELS / receipt.source / f"{int(ref):04}.json"
        if path.exists():
            print(f"skip {path} (exists)")
            continue
        doc = {
            "source": receipt.source,
            "source_ref": ref,
            "reviewed": False,
            "notes": [f"SYNTHETIC: src/spend_lens/synthetic.py, seed {SEED}; fictional merchant and bank",
                      *receipt.notes],
            "text": receipt.lines,
            "fields": receipt.fields,
            "line_items": receipt.line_items,
        }
        if receipt.same_purchase:
            doc["same_purchase"] = receipt.same_purchase
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        print(f"wrote {path}")
