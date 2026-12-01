"""Draft labels from a dataset's own answer key, converted to our schema.

A draft is NOT a label yet: a human checks it against the text and sets "reviewed": true.
Existing files are never overwritten, so your corrections are safe.

    uv run python scripts/draft_labels.py cord 10              # first 10 CORD receipts
    uv run python scripts/draft_labels.py sroie 8 9 11 13 20   # these SROIE rows
"""

import json
import sys
from pathlib import Path

import re

from spend_lens.checks import NUMBER, parse_money
from spend_lens.cord import load_cord
from spend_lens.sroie import load_sroie

LABELS = Path("evals/labels")

# CORD key -> our field. Payment keys (cashprice, changeprice, creditcardprice) and
# counts (menuqty_cnt, menutype_cnt) are deliberately not mapped: they are not spend.
SUB_TOTAL = {"subtotal_price": "subtotal", "tax_price": "tax", "service_price": "service_charge",
             "discount_price": "discount", "etc": "adjustments"}
TOTAL = {"total_price": "total"}
KNOWN_IGNORED = {"cashprice", "changeprice", "creditcardprice", "menuqty_cnt", "menutype_cnt"}


CURRENCY_MARKERS = re.compile(r"\b(Rp|IDR|RM|MYR)\b")


def money(text: str | None) -> str | None:
    """'Rp 0.000' -> '0', '1,591,600' -> '1591600'. Takes the first number in the text."""
    token = NUMBER.search(text) if text else None
    value = parse_money(token.group()) if token else None
    return str(value) if value is not None else None


def count(text: str | None) -> str | None:
    """'1x' -> '1'."""
    token = NUMBER.search(text) if text else None
    return token.group() if token else None


def draft_cord(gt: dict, text: str) -> tuple[dict, list[str]]:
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


FIELDS = ["merchant", "date", "currency", "total", "subtotal", "tax",
          "service_charge", "tip", "discount", "adjustments"]
DATE = re.compile(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})")


def draft_sroie(tagged: dict, text: str) -> tuple[dict, list[str]]:
    """SROIE tags only company, date, total and line totals: everything else is left for review."""
    fields = dict.fromkeys(FIELDS)
    notes = []
    if company := tagged.get("company"):
        fields["merchant"] = " ".join(company)
    if total := tagged.get("total"):
        fields["total"] = money(total[0])
    if date := tagged.get("date"):
        if m := DATE.search(date[0]):
            first, second, year = (int(g) for g in m.groups())
            if second > 12:  # 12/28/2017: only month-first makes sense
                month, day = first, second
                notes.append(f"CHECK: date {m.group()} is month first")
            else:  # Malaysian convention: day first
                day, month = first, second
                if first <= 12:
                    notes.append(f"CHECK: date {m.group()} read day first; could also be month first")
            fields["date"] = f"{year:04}-{month:02}-{day:02}"
    if marker := CURRENCY_MARKERS.search(text):
        fields["currency"] = "MYR"
        notes.append(f"CHECK: currency from {marker.group()!r}")
    else:
        notes.append("CHECK: no currency marker printed -> currency null")
    notes.append("CHECK: subtotal/tax/service/discount/adjustments not tagged by SROIE: fill from text")
    notes.append("CHECK: line names and quantities not tagged by SROIE: fill from text")
    items = [{"name": None, "quantity": None, "line_total": money(t)} for t in tagged.get("line_total", [])]
    return {"fields": fields, "line_items": items}, notes


def receipts(dataset: str, args: list[int]):
    """(source_ref, text, label, notes) for each receipt."""
    if dataset == "cord":
        for r in load_cord(args[0] if args else 10):
            yield (f"{r.image_id}", r.text, *draft_cord(r.gt_parse, r.text))
    elif dataset == "sroie":
        for r in load_sroie(args):
            yield (f"{r.index}", r.text, *draft_sroie(r.tagged, r.text))
    else:
        raise SystemExit(f"unknown dataset {dataset!r}: use cord or sroie")


def main(dataset: str, args: list[int]) -> None:
    out = LABELS / dataset
    out.mkdir(parents=True, exist_ok=True)
    for ref, text, label, notes in receipts(dataset, args):
        path = out / f"{int(ref):04}.json"
        if path.exists():
            print(f"skip {path} (exists)")
            continue
        doc = {"source": dataset, "source_ref": ref, "reviewed": False,
               "notes": notes, "text": text.splitlines(), **label}
        path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        print(f"wrote {path}  ({len(label['line_items'])} items, {sum(n.startswith('CHECK') for n in notes)} CHECK notes)")


if __name__ == "__main__":
    main(sys.argv[1], [int(a) for a in sys.argv[2:]])
