"""Re-judge every saved receipt with the current checks and status rules. Free: no Claude call.

Run after changing a check or a required-field rule:
    uv run python scripts/recheck.py
"""

from spend_lens import config
from spend_lens.pipeline import recheck
from spend_lens.store import connect

if __name__ == "__main__":
    changes = recheck(connect(config.db_path()))
    for c in changes:
        print(f"receipt {c.id}: {c.old_status} -> {c.new_status} {c.new_reasons}")
    print(f"{len(changes)} receipt(s) changed")
