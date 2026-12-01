"""Send dataset receipts through the real /ingest pipeline (real Claude, costs money).

    uv run python scripts/run_dataset.py cord 10              # first 10 CORD receipts
    uv run python scripts/run_dataset.py sroie 8 9 11 13 20   # these SROIE rows

Receipts already in the database are skipped by ingest() (same hash): re-running is free.
"""

import sys

from spend_lens import config
from spend_lens.checks import MONEY_FIELDS
from spend_lens.cord import load_cord
from spend_lens.pipeline import ingest
from spend_lens.schema import ExtractionResult
from spend_lens.sroie import load_sroie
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


def load(dataset: str, args: list[int]) -> list[tuple[str, str, object]]:
    """(source_ref, text, the dataset's own total) for each receipt."""
    if dataset == "cord":
        return [(str(r.image_id), r.text, r.gt_parse.get("total", {}).get("total_price"))
                for r in load_cord(args[0] if args else 1)]
    if dataset == "sroie":
        return [(str(r.index), r.text, r.tagged.get("total")) for r in load_sroie(args)]
    raise SystemExit(f"unknown dataset {dataset!r}: use cord or sroie")


def main(dataset: str, args: list[int]) -> None:
    conn = connect(config.db_path())
    total_cost = 0.0
    for ref, text, key_total in load(dataset, args):
        print(f"\n===== {dataset} {ref} =====")
        print(text)
        print(f"----- {dataset} answer key total:", key_total)

        record, created = ingest(text, dataset, conn=conn, source_ref=ref)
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
    main(sys.argv[1], [int(a) for a in sys.argv[2:]])
