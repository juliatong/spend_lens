"""Re-derive every saved receipt (checks, status, currency code, plain amounts) with the current rules. Free: no Claude call.

Run after changing a check or a required-field rule:
    uv run python scripts/recheck.py
"""

from spend_lens import config
from spend_lens.pipeline import recheck
from spend_lens.store import connect

if __name__ == "__main__":
    changes = recheck(connect(config.db_path()))
    for c in changes:
        currency = f"  currency {c.old_currency} -> {c.new_currency}" if c.old_currency != c.new_currency else ""
        amounts = f"  amounts {c.amounts_changed}" if c.amounts_changed else ""
        print(f"receipt {c.id}: {c.old_status} -> {c.new_status} {c.new_reasons}{currency}{amounts}")
    print(f"{len(changes)} receipt(s) changed")
