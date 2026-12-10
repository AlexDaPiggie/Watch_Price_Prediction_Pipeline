"""Take one snapshot of every store, convert prices, clean listings, then back up.

Usage: python -m pipeline.collect
Exit code is 1 when anything needs attention; a notification says what.
"""

import json
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from pipeline import alert, backup, fx
from pipeline import store as database
from pipeline.web import Blocked, fetch, read_catalog

ROOT = Path(__file__).resolve().parents[1]
STORES_PATH = Path(__file__).with_name("stores.json")
DB_PATH = backup.DB_PATH
LOG_PATH = DB_PATH.with_name("collect.log")
# a daily run that is later than this means at least one day was missed
MAX_GAP_HOURS = 36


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


def problems_since(db, run_id, now):
    """What the user should know about the runs after `run_id`."""
    problems = [
        f"{store}: {status}"
        for store, status in db.execute(
            "SELECT store, status FROM runs WHERE id > ? AND status != 'ok' ORDER BY id",
            (run_id,),
        )
    ]
    last = db.execute(
        "SELECT MAX(observed_at) FROM runs WHERE id <= ? AND status = 'ok'", (run_id,)
    ).fetchone()[0]
    if last:
        hours = (now - datetime.fromisoformat(last)).total_seconds() / 3600
        if hours > MAX_GAP_HOURS:
            problems.append(f"no successful run for {hours / 24:.1f} days before this one")
    return problems


def update_rates(db_path):
    with closing(database.connect(db_path)) as db:
        return f"rates up to {fx.update(db)}"


def clean_listings(db_path):
    # imported here: these libraries are slow to load and collection does not need them
    from pipeline import enrich

    with closing(database.connect(db_path)) as db:
        return f"{enrich.enrich(db, enrich.load_reference(enrich.REFERENCE_PATH))} listings"


# run after collection, before the backup; each may fail without stopping the others
AFTER_COLLECTION = (("exchange rates", update_rates), ("cleaning", clean_listings))


def run(db_path, stores, backup_folder, fetch=fetch, log=print, notify=alert.notify, steps=()):
    """Collect, post-process, back up, and report problems. Returns an exit code."""
    problems = []
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(database.connect(db_path)) as db:
            before = db.execute("SELECT COALESCE(MAX(id), 0) FROM runs").fetchone()[0]
            started = datetime.now(timezone.utc)
            collect(db, stores, fetch=fetch, log=log)
            problems = problems_since(db, before, started)
        for name, step in steps:
            try:
                log(f"{name}: {step(db_path)}")
            except Exception as error:
                problems.append(f"{name} failed: {error}")
        try:
            log(f"backup {backup.make_backup(db_path, backup_folder)}")
        except Exception as error:
            problems.append(f"backup failed: {error}")
    except Exception as error:  # a crash must be visible, not only an exit code
        problems.append(f"collector crashed: {error!r}")
    for problem in problems:
        log(f"PROBLEM {problem}")
    notify(problems)
    return 1 if problems else 0


def main():
    stores = json.loads(STORES_PATH.read_text(encoding="utf-8"))
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as log_file:

        def log(line):
            log_file.write(line + "\n")
            log_file.flush()
            if sys.stdout:  # absent under pythonw
                print(line, flush=True)

        return run(DB_PATH, stores, backup.backup_dir(), log=log, steps=AFTER_COLLECTION)


if __name__ == "__main__":
    sys.exit(main())
