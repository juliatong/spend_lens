"""Draft labels for the first n CORD receipts from CORD's own answer key (gt_parse).

A draft is NOT a label yet: a human checks it against the text and sets "reviewed": true.
Existing files are never overwritten, so your corrections are safe.

    uv run python scripts/draft_cord_labels.py 10
"""

import json
import sys
from pathlib import Path

import re

from spend_lens.checks import NUMBER, parse_money
from spend_lens.cord import load_cord

OUT = Path("evals/labels/cord")

# CORD key -> our field. Payment keys (cashprice, changeprice, creditcardprice) and
# counts (menuqty_cnt, menutype_cnt) are deliberately not mapped: they are not spend.
SUB_TOTAL = {"subtotal_price": "subtotal", "tax_price": "tax", "service_price": "service_charge",
             "discount_price": "discount", "etc": "adjustments"}
TOTAL = {"total_price": "total"}
KNOWN_IGNORED = {"cashprice", "changeprice", "creditcardprice", "menuqty_cnt", "menutype_cnt"}


CURRENCY_MARKERS = re.compile(r"\b(Rp|IDR)\b")


def money(text: str | None) -> str | None:
    """'Rp 0.000' -> '0', '1,591,600' -> '1591600'. Takes the first number in the text."""
    token = NUMBER.search(text) if text else None
    value = parse_money(token.group()) if token else None
    return str(value) if value is not None else None


def count(text: str | None) -> str | None:
    """'1x' -> '1'."""
    token = NUMBER.search(text) if text else None
    return token.group() if token else None


def draft(gt: dict, text: str) -> tuple[dict, list[str]]:
    fields = dict.fromkeys(["merchant", "date", "currency", "total", "subtotal", "tax",
                            "service_charge", "tip", "discount", "adjustments"])
    notes = ["merchant/date/currency: deleted from CORD's public release -> null"]
    if marker := CURRENCY_MARKERS.search(text):
        notes.append(f"CHECK: currency marker {marker.group()!r} printed -> currency may not be null")

    for section, mapping in (("sub_total", SUB_TOTAL), ("total", TOTAL)):
        for key, value in (gt.get(section) or {}).items():
            if key in mapping:
                fields[mapping[key]] = money(value)
            elif key not in KNOWN_IGNORED:
                notes.append(f"CHECK: unmapped CORD key {section}.{key} = {value!r}")

    menu = gt.get("menu") or []
    menu = [menu] if isinstance(menu, dict) else menu
    items = []
    for m in menu:
        name = m.get("nm", "")
        if isinstance(m.get("sub"), dict):
            name += f" ({m['sub'].get('nm', '')})"
        elif isinstance(m.get("sub"), list):
            name += " (" + ", ".join(s.get("nm", "") for s in m["sub"]) + ")"
        if "unitprice" in m:
            notes.append(f"CHECK: {name!r} has unit price {m['unitprice']} and line price {m.get('price')}")
        items.append({"name": name, "quantity": count(m.get("cnt")), "line_total": money(m.get("price"))})
    return {"fields": fields, "line_items": items}, notes


def main(n: int) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for r in load_cord(n):
        path = OUT / f"{r.image_id:04}.json"
        if path.exists():
            print(f"skip {path} (exists)")
            continue
        label, notes = draft(r.gt_parse, r.text)
        doc = {"source": "cord", "source_ref": str(r.image_id), "reviewed": False,
               "notes": notes, "text": r.text.splitlines(), **label}
        path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        print(f"wrote {path}  ({len(label['line_items'])} items, {len(notes) - 1} CHECK notes)")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 10)
