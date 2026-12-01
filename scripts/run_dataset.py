"""Send dataset receipts through the real /ingest pipeline (real Claude, costs money).

    uv run python scripts/run_dataset.py cord 10              # first 10 CORD receipts
    uv run python scripts/run_dataset.py sroie 8 9 11 13 20   # these SROIE rows
    uv run python scripts/run_dataset.py email                # all synthetic emails (or: email 0 4)
    uv run python scripts/run_dataset.py sms                  # all synthetic bank SMS

Receipts already in the database are skipped by ingest() (same hash): re-running is free.
"""

import json
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from spend_lens import config
from spend_lens.checks import MONEY_FIELDS
from spend_lens.cord import load_cord
from spend_lens.pipeline import ingest
from spend_lens.schema import ExtractionResult
from spend_lens.sroie import load_sroie
from spend_lens.store import connect

LABELS = Path(config.labels_dir())  # SPENDLENS_LABELS=evals/heldout for the held-out set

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


Loaded = list[tuple[str, str, object, datetime | None]]  # (source_ref, text for Claude, dataset total, received)


def _cord(args: list[int]) -> Loaded:
    return [(str(r.image_id), r.text, r.gt_parse.get("total", {}).get("total_price"), None)
            for r in load_cord(args[0] if args else 1)]


def _sroie(args: list[int]) -> Loaded:
    return [(str(r.index), r.text, r.tagged.get("total"), None) for r in load_sroie(args)]


def _from_labels(source: str) -> Callable[[list[int]], Loaded]:
    """Synthetic sources keep their text inside the label file. Only the text goes to Claude."""
    def load(args: list[int]) -> Loaded:
        docs = [json.loads(p.read_text()) for p in sorted((LABELS / source).glob("*.json"))]
        return [(d["source_ref"], "\n".join(d["text"]), d["fields"]["total"],
                 datetime.fromisoformat(d["received_at"]) if d.get("received_at") else None)
                for d in docs if not args or int(d["source_ref"]) in args]
    return load


# Strategy registry: one loader per source, same output shape. A new source is one new line.
LOADERS: dict[str, Callable[[list[int]], Loaded]] = {
    "cord": _cord,
    "sroie": _sroie,
    "email": _from_labels("email"),
    "sms": _from_labels("sms"),
}


def load(dataset: str, args: list[int]) -> Loaded:
    if dataset not in LOADERS:
        raise SystemExit(f"unknown dataset {dataset!r}: use one of {', '.join(LOADERS)}")
    return LOADERS[dataset](args)


def main(dataset: str, args: list[int]) -> None:
    conn = connect(config.db_path())
    total_cost = 0.0
    for ref, text, key_total, received_at in load(dataset, args):
        print(f"\n===== {dataset} {ref} =====")
        print(text)
        print(f"----- {dataset} answer key total:", key_total, " received:", received_at)

        record, created = ingest(text, dataset, conn=conn, source_ref=ref, received_at=received_at)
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
