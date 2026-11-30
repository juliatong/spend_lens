"""Turn a CORD receipt (OCR words with pixel boxes) into plain text lines.

This is step 1's input preparation for CORD only; other sources arrive as text already.

Method: group words by their row_id, order rows top to bottom (y), and words
left to right (x). CORD's public release has no store name or date, so the
text holds only items and totals.
"""

import json
from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class CordReceipt:
    image_id: int
    text: str        # what Claude will read
    gt_parse: dict   # CORD's answer key, the starting point for our labels


def cord_to_text(ground_truth: dict) -> str:
    rows: dict[int, list[dict]] = defaultdict(list)
    for line in ground_truth["valid_line"]:
        for word in line["words"]:
            quad = word["quad"]
            rows[word["row_id"]].append({
                "text": word["text"],
                "x": quad["x1"],
                "y": (quad["y1"] + quad["y3"]) / 2,  # vertical middle of the word
            })

    ordered = sorted(rows.values(), key=lambda words: min(w["y"] for w in words))
    return "\n".join(
        " ".join(w["text"] for w in sorted(words, key=lambda w: w["x"])) for words in ordered
    )


def load_cord(n: int, split: str = "train") -> list[CordReceipt]:
    """Download (first time) and convert the first n receipts of a CORD split."""
    from datasets import load_dataset  # imported here so the rest of the app doesn't need it

    ds = load_dataset("naver-clova-ix/cord-v2", split=f"{split}[:{n}]").select_columns(["ground_truth"])
    receipts = []
    for row in ds:
        gt = json.loads(row["ground_truth"])
        receipts.append(CordReceipt(gt["meta"]["image_id"], cord_to_text(gt), gt["gt_parse"]))
    return receipts
