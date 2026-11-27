"""Take one snapshot of every store.

Usage: python -m pipeline.collect
Exit code is 1 when any store was not read completely.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from pipeline import store as database
from pipeline.web import Blocked, fetch, read_catalog

ROOT = Path(__file__).resolve().parents[1]
STORES_PATH = Path(__file__).with_name("stores.json")
DB_PATH = ROOT / "data" / "collector" / "snapshots.db"
LOG_PATH = DB_PATH.with_name("collect.log")


def collect(db, stores, fetch=fetch, log=print):
    """Visit each store. One failing store never stops the others."""
    all_ok = True
    for name in stores:
        observed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            products, complete, currency, note = read_catalog(name, fetch)
            counts = database.record(db, name, observed_at, products, complete, currency, note)
            all_ok &= counts["status"] == "ok"
            log(f"{observed_at} {name} " + " ".join(f"{k}={v}" for k, v in counts.items())
                + (f" ({note})" if note else ""))
        except Exception as error:  # recorded, so a broken source is visible later
            all_ok = False
            status = "blocked" if isinstance(error, Blocked) else "error"
            database.log_failure(db, name, observed_at, status, repr(error)[:300])
            log(f"{observed_at} {name} status={status} {error!r}")
    return all_ok


def main():
    stores = json.loads(STORES_PATH.read_text(encoding="utf-8"))
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = database.connect(DB_PATH)
    with LOG_PATH.open("a", encoding="utf-8") as log_file:

        def log(line):
            log_file.write(line + "\n")
            log_file.flush()
            if sys.stdout:  # absent under pythonw
                print(line, flush=True)

        all_ok = collect(db, stores, log=log)
    db.close()
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
