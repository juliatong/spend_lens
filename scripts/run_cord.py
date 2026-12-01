"""E5b: send the first n CORD receipts through the real /ingest pipeline (real Claude, costs money).

    uv run python scripts/run_cord.py        # 1 receipt
    uv run python scripts/run_cord.py 5      # 5 receipts

Receipts already in the database are skipped by ingest() (same hash): re-running is free.
"""

import sys

from spend_lens import config
from spend_lens.checks import MONEY_FIELDS
from spend_lens.cord import load_cord
from spend_lens.pipeline import ingest
from spend_lens.schema import ExtractionResult
from spend_lens.store import connect

# USD per million tokens (input, output). From the claude-api skill's pricing table.
PRICES = {"claude-opus-5-5": (4, 20), "claude-sonnet-5-5": (2, 10), "claude-haiku-5-5": (0.10, 0.50)}


def show_fields(result: ExtractionResult) -> None:
    print(f"  {'field':15} {'value':>10}  {'issue':12} evidence")
    for name in ("merchant", "date", "currency", *MONEY_FIELDS):
        f = getattr(result, name)
        print(f"  {name:15} {str(f.value):>10}  {str(f.issue):12} {f.evidence!r}")
    print(f"  line_items: {len(result.line_items)}")
    for item in result.line_items:
        print(f"    {item.quantity!s:>4} x {item.name:30} {item.line_total!s:>10}   ev={item.evidence!r}")


def main(n: int) -> None:
    conn = connect(config.db_path())
    total_cost = 0.0
    for receipt in load_cord(n):
        print(f"\n===== CORD image {receipt.image_id} =====")
        print(receipt.text)
        print("----- CORD answer key total:", receipt.gt_parse.get("total", {}).get("total_price"))

        record, created = ingest(receipt.text, "cord", conn=conn, source_ref=str(receipt.image_id))
        if not created:
            print("----- already saved (id", record.id, "), Claude skipped, $0")
            continue

        print(f"----- Claude's answer (model {record.model})")
        show_fields(record.extraction)
        print("----- checks")
        for c in record.checks:
            mark = "skip" if c.skipped else ("pass" if c.passed else "FAIL")
            print(f"  {mark:4} {c.name} {c.detail}")
        print("----- status:", record.status, record.review_reasons)

        price_in, price_out = PRICES.get(record.model, PRICES["claude-opus-5-5"])
        cost = (record.input_tokens * price_in + record.output_tokens * price_out) / 1_000_000
        total_cost += cost
        print(f"----- tokens in={record.input_tokens} out={record.output_tokens}  cost≈${cost:.4f}"
              f"  request_id={record.request_id}")
    print(f"\nTotal ≈ ${total_cost:.4f}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
