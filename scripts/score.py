"""Grade saved answers against reviewed labels. Free: reads the database, no Claude call.

    uv run python scripts/score.py

Week 1 target: >= 95% of fields correct, 0 silent errors (A2 / C / miss).
"""

import json
from collections import Counter
from pathlib import Path

from spend_lens import config
from spend_lens.checks import MONEY_FIELDS
from spend_lens.scoring import SILENT, score_receipt, summarize
from spend_lens.store import all_records, connect

LABELS = Path(config.labels_dir())  # SPENDLENS_LABELS=evals/heldout for the held-out set

if __name__ == "__main__":
    records = {(r.source, r.source_ref): r for r in all_records(connect(config.db_path()))}
    every = []
    for path in sorted(LABELS.glob("*/*.json")):
        label = json.loads(path.read_text())
        name = f"{label['source']}/{label['source_ref']}"
        if not label.get("reviewed"):
            print(f"{name:10} SKIP: label not reviewed")
            continue
        record = records.get((label["source"], label["source_ref"]))
        if record is None:
            print(f"{name:10} SKIP: not ingested yet")
            continue
        scores = score_receipt(label, record)
        every += scores
        s = summarize(scores)
        notable = [f"{x.cell} {x.field} want={x.expected} got={x.got}" for x in scores if x.cell not in ("A1", "D") or not x.correct]
        print(f"{name:10} {s.correct:2}/{s.fields:<2} {'  '.join(notable)}")

    raw_fixed = [f"{r.source}/{r.source_ref} {r.extraction.currency.value}->{r.currency_final}"
                 for r in records.values() if r.extraction.currency.value not in (None, r.currency_final)]
    money_fixed = [f"{r.source}/{r.source_ref} {name} {raw}->{r.amounts.get(name)}"
                   for r in records.values() for name in MONEY_FIELDS
                   if (raw := getattr(r.extraction, name).value) is not None and raw != r.amounts.get(name)]
    money_fixed += [f"{r.source}/{r.source_ref} line[{i}] {item.line_total}->{plain}"
                    for r in records.values()
                    for i, (item, plain) in enumerate(zip(r.extraction.line_items, r.line_totals, strict=False))
                    if item.line_total is not None and item.line_total != plain]
    not_rechecked = [f"{r.source}/{r.source_ref}" for r in records.values()
                     if not r.amounts or len(r.line_totals) != len(r.extraction.line_items)]
    if not_rechecked:
        print(f"WARNING: no amounts yet, run scripts/recheck.py first: {not_rechecked}")
    t = summarize(every)
    print(f"\nfields {t.fields}   cells {dict(sorted(t.cells.items()))}")
    print(f"accuracy {t.accuracy:.1%}  (target >= 95%)  {'PASS' if t.accuracy >= 0.95 else 'FAIL'}")
    print(f"silent errors {t.silent}  (target 0)  {'PASS' if t.silent == 0 else 'FAIL'}   "
          f"[{', '.join(c for c in sorted(SILENT))}]")
    print(f"false alarms (B) {t.cells['B']}")
    print(f"safety net fixed Claude's currency {len(raw_fixed)}x  {raw_fixed}  (prompt works when 0)")
    print(f"safety net fixed Claude's money    {len(money_fixed)}x  {money_fixed}  (prompt works when 0)")
    flagged = Counter(c.name for r in records.values() for c in r.checks if not c.passed)
    print(f"checks that flagged Claude          {dict(sorted(flagged.items()))}  (prompt works when empty)")
    retried = [f"{r.source}/{r.source_ref}" for r in records.values() if r.attempts > 1]
    print(f"retried (E5c)                       {len(retried)}x  {retried}")
